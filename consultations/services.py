from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Max, Sum
from django.utils import timezone

from wallet.models import Wallet, WalletAuditLog

from .models import BillingRecord, ConsultationSession, InvalidStateTransition


@transaction.atomic
def bill_active_session(session_id):
    session = ConsultationSession.objects.select_for_update().get(id=session_id)

    if session.status != ConsultationSession.Status.IN_PROGRESS:
        raise InvalidStateTransition("Can only bill in-progress sessions")

    wallet = Wallet.objects.select_for_update().get(user=session.user)
    now = timezone.now()

    elapsed_seconds = (now - session.started_at).total_seconds()
    total_elapsed_minutes = max(0, int(elapsed_seconds // 60))

    last_billed = (
        session.billing_records.aggregate(m=Max("minute_number"))["m"] or 0
    )

    minutes_billed_now = 0
    total_charged_now = Decimal("0.00")
    ended_by_system = False

    for minute_num in range(last_billed + 1, total_elapsed_minutes + 1):
        if wallet.balance < session.per_minute_cost:
            _end_session_by_system(session, wallet, now)
            ended_by_system = True
            break

        try:
            BillingRecord.objects.create(
                session=session,
                minute_number=minute_num,
                amount=session.per_minute_cost,
            )
        except IntegrityError:
            continue

        balance_before = wallet.balance
        wallet.balance -= session.per_minute_cost
        wallet.save(update_fields=["balance", "updated_at"])
        WalletAuditLog.objects.create(
            wallet=wallet,
            action=WalletAuditLog.Action.DEBIT,
            amount=session.per_minute_cost,
            balance_before=balance_before,
            balance_after=wallet.balance,
            reference=f"session:{session.id}:min{minute_num}",
        )
        minutes_billed_now += 1
        total_charged_now += session.per_minute_cost

    if not ended_by_system and session.status == ConsultationSession.Status.IN_PROGRESS:
        wallet.refresh_from_db()
        if wallet.balance < session.per_minute_cost:
            _end_session_by_system(session, wallet, now)
            ended_by_system = True

    if not ended_by_system:
        session.actual_duration_minutes = last_billed + minutes_billed_now
        session.total_billed_amount = (
            session.billing_records.aggregate(t=Sum("amount"))["t"]
            or Decimal("0.00")
        )
        session.save(
            update_fields=[
                "actual_duration_minutes",
                "total_billed_amount",
                "updated_at",
            ]
        )

    return {
        "minutes_billed": minutes_billed_now,
        "total_charged": str(total_charged_now),
        "ended_by_system": ended_by_system,
        "wallet_balance": str(wallet.balance),
    }


@transaction.atomic
def end_session(session_id, ended_by_role):
    session = ConsultationSession.objects.select_for_update().get(id=session_id)
    wallet = Wallet.objects.select_for_update().get(user=session.user)
    now = timezone.now()

    session.transition_to(ConsultationSession.Status.COMPLETED)

    if session.started_at:
        elapsed_seconds = (now - session.started_at).total_seconds()
        total_elapsed_minutes = max(0, int(elapsed_seconds // 60))

        last_billed = (
            session.billing_records.aggregate(m=Max("minute_number"))["m"] or 0
        )

        for minute_num in range(last_billed + 1, total_elapsed_minutes + 1):
            if wallet.balance < session.per_minute_cost:
                break
            try:
                BillingRecord.objects.create(
                    session=session,
                    minute_number=minute_num,
                    amount=session.per_minute_cost,
                )
            except IntegrityError:
                continue
            balance_before = wallet.balance
            wallet.balance -= session.per_minute_cost
            wallet.save(update_fields=["balance", "updated_at"])
            WalletAuditLog.objects.create(
                wallet=wallet,
                action=WalletAuditLog.Action.DEBIT,
                amount=session.per_minute_cost,
                balance_before=balance_before,
                balance_after=wallet.balance,
                reference=f"session:{session.id}:min{minute_num}",
            )

    total_billed = (
        session.billing_records.aggregate(t=Sum("amount"))["t"]
        or Decimal("0.00")
    )
    total_minutes = (
        session.billing_records.aggregate(m=Max("minute_number"))["m"] or 0
    )

    session.ended_at = now
    session.ended_by = ended_by_role
    session.end_reason = "Session ended normally"
    session.actual_duration_minutes = total_minutes
    session.total_billed_amount = total_billed
    session.save()

    return session


def _end_session_by_system(session, wallet, now):
    total_billed = (
        session.billing_records.aggregate(t=Sum("amount"))["t"]
        or Decimal("0.00")
    )
    total_minutes = (
        session.billing_records.aggregate(m=Max("minute_number"))["m"] or 0
    )
    session.status = ConsultationSession.Status.COMPLETED
    session.ended_at = now
    session.ended_by = ConsultationSession.EndedBy.SYSTEM
    session.end_reason = "Insufficient Balance"
    session.actual_duration_minutes = total_minutes
    session.total_billed_amount = total_billed
    session.save()
