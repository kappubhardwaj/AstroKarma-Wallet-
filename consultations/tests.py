from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from accounts.models import User
from consultations.models import BillingRecord, ConsultationSession
from consultations.services import bill_active_session
from wallet.models import Wallet, WalletTransaction


class BaseTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.user = User.objects.create_user(
            username="testuser",
            password="testpass123",
            role=User.Role.USER,
        )
        self.user_token = Token.objects.create(user=self.user)
        self.user_wallet = Wallet.objects.get(user=self.user)

        self.provider = User.objects.create_user(
            username="testprovider",
            password="testpass123",
            role=User.Role.PROVIDER,
        )
        self.provider_token = Token.objects.create(user=self.provider)

    def auth_as_user(self):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Token {self.user_token.key}"
        )

    def auth_as_provider(self):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Token {self.provider_token.key}"
        )

    def recharge_wallet(self, amount):
        """Helper: add money to user wallet via the recharge flow."""
        self.auth_as_user()
        ref = f"recharge-{timezone.now().timestamp()}"
        self.client.post(
            reverse("wallet:recharge"),
            {"amount": str(amount), "reference": ref},
        )
        self.client.post(
            reverse("wallet:recharge-callback"),
            {"reference": ref, "status": "success"},
        )
        self.user_wallet.refresh_from_db()

    def create_session_to_in_progress(self, per_minute_cost=Decimal("50.00")):
        """Helper: create a session and move it through to in_progress."""
        self.auth_as_user()
        resp = self.client.post(
            reverse("consultations:session-list-create"),
            {"per_minute_cost": str(per_minute_cost)},
        )
        session_id = resp.data["id"]

        resp = self.client.post(
            reverse("consultations:session-assign", args=[session_id]),
            {"provider_id": str(self.provider.id)},
        )

        self.auth_as_provider()
        self.client.post(
            reverse("consultations:session-accept", args=[session_id])
        )

        self.auth_as_user()
        self.client.post(
            reverse("consultations:session-start", args=[session_id])
        )

        return ConsultationSession.objects.get(id=session_id)


# ---------------------------------------------------------------------------
# Test 1: Insufficient balance
# ---------------------------------------------------------------------------
class TestInsufficientBalance(BaseTestCase):
    """A user with less than 5 minutes' worth of balance cannot start
    a session."""

    def test_cannot_start_session_with_insufficient_balance(self):
        self.recharge_wallet(Decimal("200.00"))

        self.auth_as_user()
        resp = self.client.post(
            reverse("consultations:session-list-create"),
            {"per_minute_cost": "50.00"},
        )
        session_id = resp.data["id"]

        self.client.post(
            reverse("consultations:session-assign", args=[session_id]),
            {"provider_id": str(self.provider.id)},
        )

        self.auth_as_provider()
        self.client.post(
            reverse("consultations:session-accept", args=[session_id])
        )

        self.auth_as_user()
        resp = self.client.post(
            reverse("consultations:session-start", args=[session_id])
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Insufficient balance", resp.data["error"])

        session = ConsultationSession.objects.get(id=session_id)
        self.assertEqual(
            session.status, ConsultationSession.Status.ACCEPTED_BY_PROVIDER
        )

    def test_can_start_session_with_exact_minimum_balance(self):
        self.recharge_wallet(Decimal("250.00"))
        session = self.create_session_to_in_progress()
        self.assertEqual(session.status, ConsultationSession.Status.IN_PROGRESS)

    def test_zero_balance_cannot_start(self):
        self.auth_as_user()
        resp = self.client.post(
            reverse("consultations:session-list-create"),
            {"per_minute_cost": "50.00"},
        )
        session_id = resp.data["id"]

        self.client.post(
            reverse("consultations:session-assign", args=[session_id]),
            {"provider_id": str(self.provider.id)},
        )

        self.auth_as_provider()
        self.client.post(
            reverse("consultations:session-accept", args=[session_id])
        )

        self.auth_as_user()
        resp = self.client.post(
            reverse("consultations:session-start", args=[session_id])
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


# ---------------------------------------------------------------------------
# Test 2: Happy path
# ---------------------------------------------------------------------------
class TestHappyPath(BaseTestCase):
    """Recharge -> Create -> Provider accepts -> Start -> Bill 2 min -> End.
    Verify wallet debit."""

    def test_full_happy_path(self):
        self.recharge_wallet(Decimal("500.00"))
        self.assertEqual(self.user_wallet.balance, Decimal("500.00"))

        session = self.create_session_to_in_progress(
            per_minute_cost=Decimal("50.00")
        )
        self.assertEqual(session.status, ConsultationSession.Status.IN_PROGRESS)

        fake_start = timezone.now() - timedelta(minutes=2, seconds=30)
        ConsultationSession.objects.filter(id=session.id).update(
            started_at=fake_start
        )

        result = bill_active_session(session.id)
        self.assertEqual(result["minutes_billed"], 2)
        self.assertEqual(result["total_charged"], "100.00")
        self.assertFalse(result["ended_by_system"])

        self.user_wallet.refresh_from_db()
        self.assertEqual(self.user_wallet.balance, Decimal("400.00"))

        self.auth_as_user()
        resp = self.client.post(
            reverse("consultations:session-end", args=[session.id])
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        session.refresh_from_db()
        self.assertEqual(session.status, ConsultationSession.Status.COMPLETED)
        self.assertEqual(
            session.ended_by, ConsultationSession.EndedBy.USER
        )
        self.assertEqual(session.billing_records.count(), 2)

    def test_provider_can_end_session(self):
        self.recharge_wallet(Decimal("500.00"))
        session = self.create_session_to_in_progress()

        self.auth_as_provider()
        resp = self.client.post(
            reverse("consultations:session-end", args=[session.id])
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        session.refresh_from_db()
        self.assertEqual(session.status, ConsultationSession.Status.COMPLETED)
        self.assertEqual(
            session.ended_by, ConsultationSession.EndedBy.PROVIDER
        )


# ---------------------------------------------------------------------------
# Test 3: Balance runs out
# ---------------------------------------------------------------------------
class TestBalanceRunsOut(BaseTestCase):
    """During an active session, wallet cannot cover the next minute."""

    def test_session_auto_ends_when_balance_runs_out(self):
        self.recharge_wallet(Decimal("250.00"))

        session = self.create_session_to_in_progress(
            per_minute_cost=Decimal("50.00")
        )

        fake_start = timezone.now() - timedelta(minutes=6)
        ConsultationSession.objects.filter(id=session.id).update(
            started_at=fake_start
        )

        result = bill_active_session(session.id)
        self.assertTrue(result["ended_by_system"])

        session.refresh_from_db()
        self.assertEqual(session.status, ConsultationSession.Status.COMPLETED)
        self.assertEqual(
            session.ended_by, ConsultationSession.EndedBy.SYSTEM
        )
        self.assertEqual(session.end_reason, "Insufficient Balance")

        self.user_wallet.refresh_from_db()
        self.assertGreaterEqual(self.user_wallet.balance, Decimal("0.00"))
        self.assertEqual(session.billing_records.count(), 5)
        self.assertEqual(self.user_wallet.balance, Decimal("0.00"))

    def test_partial_billing_before_balance_runs_out(self):
        """Balance covers some minutes but not all elapsed."""
        self.recharge_wallet(Decimal("320.00"))

        session = self.create_session_to_in_progress(
            per_minute_cost=Decimal("50.00")
        )

        fake_start = timezone.now() - timedelta(minutes=10)
        ConsultationSession.objects.filter(id=session.id).update(
            started_at=fake_start
        )

        result = bill_active_session(session.id)
        self.assertTrue(result["ended_by_system"])

        session.refresh_from_db()
        self.assertEqual(session.billing_records.count(), 6)

        self.user_wallet.refresh_from_db()
        self.assertEqual(self.user_wallet.balance, Decimal("20.00"))
        self.assertGreaterEqual(self.user_wallet.balance, Decimal("0.00"))

    def test_wallet_never_negative_on_exact_depletion(self):
        self.recharge_wallet(Decimal("250.00"))

        session = self.create_session_to_in_progress(
            per_minute_cost=Decimal("50.00")
        )

        fake_start = timezone.now() - timedelta(minutes=5, seconds=30)
        ConsultationSession.objects.filter(id=session.id).update(
            started_at=fake_start
        )

        bill_active_session(session.id)

        self.user_wallet.refresh_from_db()
        self.assertEqual(self.user_wallet.balance, Decimal("0.00"))

        session.refresh_from_db()
        self.assertEqual(session.status, ConsultationSession.Status.COMPLETED)
        self.assertEqual(
            session.ended_by, ConsultationSession.EndedBy.SYSTEM
        )


# ---------------------------------------------------------------------------
# Test 4: Invalid state transition
# ---------------------------------------------------------------------------
class TestInvalidStateTransition(BaseTestCase):
    """Attempt invalid actions. Verify 400 responses."""

    def test_cannot_end_unassigned_session(self):
        self.auth_as_user()
        resp = self.client.post(
            reverse("consultations:session-list-create"),
            {"per_minute_cost": "50.00"},
        )
        session_id = resp.data["id"]

        resp = self.client.post(
            reverse("consultations:session-end", args=[session_id])
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_start_unassigned_session(self):
        self.auth_as_user()
        resp = self.client.post(
            reverse("consultations:session-list-create"),
            {"per_minute_cost": "50.00"},
        )
        session_id = resp.data["id"]

        resp = self.client.post(
            reverse("consultations:session-start", args=[session_id])
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_start_assigned_but_not_accepted_session(self):
        self.recharge_wallet(Decimal("500.00"))

        self.auth_as_user()
        resp = self.client.post(
            reverse("consultations:session-list-create"),
            {"per_minute_cost": "50.00"},
        )
        session_id = resp.data["id"]

        self.client.post(
            reverse("consultations:session-assign", args=[session_id]),
            {"provider_id": str(self.provider.id)},
        )

        resp = self.client.post(
            reverse("consultations:session-start", args=[session_id])
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_end_already_completed_session(self):
        self.recharge_wallet(Decimal("500.00"))
        session = self.create_session_to_in_progress()

        self.auth_as_user()
        self.client.post(
            reverse("consultations:session-end", args=[session.id])
        )

        resp = self.client.post(
            reverse("consultations:session-end", args=[session.id])
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_bill_completed_session(self):
        self.recharge_wallet(Decimal("500.00"))
        session = self.create_session_to_in_progress()

        self.auth_as_user()
        self.client.post(
            reverse("consultations:session-end", args=[session.id])
        )

        resp = self.client.post(
            reverse("consultations:session-bill", args=[session.id])
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_have_two_active_sessions(self):
        self.recharge_wallet(Decimal("1000.00"))
        self.create_session_to_in_progress()

        self.auth_as_user()
        resp = self.client.post(
            reverse("consultations:session-list-create"),
            {"per_minute_cost": "50.00"},
        )
        session2_id = resp.data["id"]

        self.client.post(
            reverse("consultations:session-assign", args=[session2_id]),
            {"provider_id": str(self.provider.id)},
        )

        self.auth_as_provider()
        self.client.post(
            reverse("consultations:session-accept", args=[session2_id])
        )

        self.auth_as_user()
        resp = self.client.post(
            reverse("consultations:session-start", args=[session2_id])
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already have an active session", resp.data["error"])


# ---------------------------------------------------------------------------
# Test 5: Duplicate recharge callback
# ---------------------------------------------------------------------------
class TestDuplicateRechargeCallback(BaseTestCase):
    """Process the same successful recharge callback twice. Wallet credited
    only once."""

    def test_duplicate_callback_credits_once(self):
        self.auth_as_user()
        resp = self.client.post(
            reverse("wallet:recharge"),
            {"amount": "500.00", "reference": "txn-dup-test-001"},
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

        resp1 = self.client.post(
            reverse("wallet:recharge-callback"),
            {"reference": "txn-dup-test-001", "status": "success"},
        )
        self.assertEqual(resp1.status_code, status.HTTP_200_OK)

        self.user_wallet.refresh_from_db()
        self.assertEqual(self.user_wallet.balance, Decimal("500.00"))

        resp2 = self.client.post(
            reverse("wallet:recharge-callback"),
            {"reference": "txn-dup-test-001", "status": "success"},
        )
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertIn("already processed", resp2.data["message"])

        self.user_wallet.refresh_from_db()
        self.assertEqual(self.user_wallet.balance, Decimal("500.00"))

    def test_failed_then_success_callback_not_allowed(self):
        """Once marked failed, a later success callback is ignored."""
        self.auth_as_user()
        self.client.post(
            reverse("wallet:recharge"),
            {"amount": "500.00", "reference": "txn-fail-then-success"},
        )

        self.client.post(
            reverse("wallet:recharge-callback"),
            {"reference": "txn-fail-then-success", "status": "failed"},
        )

        resp = self.client.post(
            reverse("wallet:recharge-callback"),
            {"reference": "txn-fail-then-success", "status": "success"},
        )
        self.assertIn("already processed", resp.data["message"])

        self.user_wallet.refresh_from_db()
        self.assertEqual(self.user_wallet.balance, Decimal("0.00"))

    def test_triple_callback_credits_once(self):
        self.auth_as_user()
        self.client.post(
            reverse("wallet:recharge"),
            {"amount": "100.00", "reference": "txn-triple"},
        )

        for _ in range(3):
            self.client.post(
                reverse("wallet:recharge-callback"),
                {"reference": "txn-triple", "status": "success"},
            )

        self.user_wallet.refresh_from_db()
        self.assertEqual(self.user_wallet.balance, Decimal("100.00"))


# ---------------------------------------------------------------------------
# Test 6: Duplicate billing
# ---------------------------------------------------------------------------
class TestDuplicateBilling(BaseTestCase):
    """Trigger billing more than once for the same billable minute. User is
    not charged twice."""

    def test_duplicate_billing_charges_once(self):
        self.recharge_wallet(Decimal("500.00"))
        session = self.create_session_to_in_progress(
            per_minute_cost=Decimal("50.00")
        )

        fake_start = timezone.now() - timedelta(minutes=3, seconds=30)
        ConsultationSession.objects.filter(id=session.id).update(
            started_at=fake_start
        )

        result1 = bill_active_session(session.id)
        self.assertEqual(result1["minutes_billed"], 3)
        self.assertEqual(result1["total_charged"], "150.00")

        result2 = bill_active_session(session.id)
        self.assertEqual(result2["minutes_billed"], 0)
        self.assertEqual(result2["total_charged"], "0.00")

        self.user_wallet.refresh_from_db()
        self.assertEqual(self.user_wallet.balance, Decimal("350.00"))

        self.assertEqual(
            BillingRecord.objects.filter(session=session).count(), 3
        )

    def test_billing_via_api_idempotent(self):
        self.recharge_wallet(Decimal("500.00"))
        session = self.create_session_to_in_progress(
            per_minute_cost=Decimal("50.00")
        )

        fake_start = timezone.now() - timedelta(minutes=2, seconds=10)
        ConsultationSession.objects.filter(id=session.id).update(
            started_at=fake_start
        )

        self.auth_as_user()
        self.client.post(
            reverse("consultations:session-bill", args=[session.id])
        )
        self.client.post(
            reverse("consultations:session-bill", args=[session.id])
        )
        self.client.post(
            reverse("consultations:session-bill", args=[session.id])
        )

        self.user_wallet.refresh_from_db()
        self.assertEqual(self.user_wallet.balance, Decimal("400.00"))
        self.assertEqual(
            BillingRecord.objects.filter(session=session).count(), 2
        )

    def test_incremental_billing_no_double_charge(self):
        """Bill at minute 2, then again at minute 4. First 2 minutes not
        re-charged."""
        self.recharge_wallet(Decimal("500.00"))
        session = self.create_session_to_in_progress(
            per_minute_cost=Decimal("50.00")
        )

        fake_start = timezone.now() - timedelta(minutes=2, seconds=30)
        ConsultationSession.objects.filter(id=session.id).update(
            started_at=fake_start
        )
        result1 = bill_active_session(session.id)
        self.assertEqual(result1["minutes_billed"], 2)

        ConsultationSession.objects.filter(id=session.id).update(
            started_at=timezone.now() - timedelta(minutes=4, seconds=30)
        )
        result2 = bill_active_session(session.id)
        self.assertEqual(result2["minutes_billed"], 2)

        self.user_wallet.refresh_from_db()
        self.assertEqual(self.user_wallet.balance, Decimal("300.00"))
        self.assertEqual(
            BillingRecord.objects.filter(session=session).count(), 4
        )


# ---------------------------------------------------------------------------
# Extra: Cancellation, Wallet API, Auth
# ---------------------------------------------------------------------------
class TestSessionCancellation(BaseTestCase):
    def test_cancel_unassigned_session(self):
        self.auth_as_user()
        resp = self.client.post(
            reverse("consultations:session-list-create"),
            {"per_minute_cost": "50.00"},
        )
        session_id = resp.data["id"]

        resp = self.client.post(
            reverse("consultations:session-cancel", args=[session_id])
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        session = ConsultationSession.objects.get(id=session_id)
        self.assertEqual(session.status, ConsultationSession.Status.CANCELLED)

    def test_cannot_cancel_in_progress_session(self):
        self.recharge_wallet(Decimal("500.00"))
        session = self.create_session_to_in_progress()

        self.auth_as_user()
        resp = self.client.post(
            reverse("consultations:session-cancel", args=[session.id])
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


class TestWalletAPI(BaseTestCase):
    def test_view_wallet_balance(self):
        self.auth_as_user()
        resp = self.client.get(reverse("wallet:detail"))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["balance"], "0.00")

    def test_recharge_flow(self):
        self.auth_as_user()
        resp = self.client.post(
            reverse("wallet:recharge"),
            {"amount": "1000.00", "reference": "test-ref-001"},
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["status"], "pending")

        resp = self.client.post(
            reverse("wallet:recharge-callback"),
            {"reference": "test-ref-001", "status": "success"},
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        self.user_wallet.refresh_from_db()
        self.assertEqual(self.user_wallet.balance, Decimal("1000.00"))

    def test_callback_for_nonexistent_reference(self):
        resp = self.client.post(
            reverse("wallet:recharge-callback"),
            {"reference": "nonexistent", "status": "success"},
        )
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)


class TestAuthentication(BaseTestCase):
    def test_register_user(self):
        resp = self.client.post(
            reverse("accounts:register"),
            {
                "username": "newuser",
                "password": "securepassword123",
                "role": "USER",
            },
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertIn("token", resp.data)
        self.assertEqual(resp.data["user"]["role"], "USER")

        new_user = User.objects.get(username="newuser")
        self.assertTrue(hasattr(new_user, "wallet"))

    def test_register_provider(self):
        resp = self.client.post(
            reverse("accounts:register"),
            {
                "username": "newprovider",
                "password": "securepassword123",
                "role": "PROVIDER",
            },
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["user"]["role"], "PROVIDER")

    def test_login(self):
        resp = self.client.post(
            reverse("accounts:login"),
            {"username": "testuser", "password": "testpass123"},
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("token", resp.data)

    def test_unauthenticated_access_denied(self):
        resp = self.client.get(reverse("wallet:detail"))
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_jwt_tokens_in_register_response(self):
        resp = self.client.post(
            reverse("accounts:register"),
            {
                "username": "jwtuser",
                "email": "jwt@example.com",
                "password": "jwtpass1234",
                "role": "USER",
            },
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertIn("access", resp.data)
        self.assertIn("refresh", resp.data)
        self.assertIn("token", resp.data)

    def test_jwt_token_authenticates(self):
        resp = self.client.post(
            reverse("accounts:login"),
            {"username": "testuser", "password": "testpass123"},
        )
        access = resp.data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        wallet_resp = self.client.get(reverse("wallet:detail"))
        self.assertEqual(wallet_resp.status_code, status.HTTP_200_OK)


class ConcurrencyStressTest(BaseTestCase):
    """Prove that duplicate billing requests are handled idempotently."""

    def test_concurrent_billing_idempotency(self):
        self.recharge_wallet(Decimal("500.00"))
        session = self._create_in_progress_session()

        session.started_at -= timedelta(minutes=5)
        session.save(update_fields=["started_at"])

        result1 = bill_active_session(session.id)
        result2 = bill_active_session(session.id)

        session.refresh_from_db()
        self.user_wallet.refresh_from_db()

        total_records = BillingRecord.objects.filter(session=session).count()
        self.assertEqual(total_records, 5)
        self.assertEqual(self.user_wallet.balance, Decimal("250.00"))

        self.assertEqual(result2["minutes_billed"], 0)
        self.assertEqual(result2["total_charged"], "0.00")

    def test_duplicate_billing_same_minute(self):
        self.recharge_wallet(Decimal("500.00"))
        session = self._create_in_progress_session()

        session.started_at -= timedelta(minutes=3)
        session.save(update_fields=["started_at"])

        bill_active_session(session.id)
        bill_active_session(session.id)
        bill_active_session(session.id)

        records = BillingRecord.objects.filter(session=session)
        minute_numbers = set(records.values_list("minute_number", flat=True))
        self.assertEqual(minute_numbers, {1, 2, 3})
        self.assertEqual(records.count(), 3)

    def _create_in_progress_session(self):
        session = ConsultationSession.objects.create(
            user=self.user,
            provider=self.provider,
            per_minute_cost=Decimal("50.00"),
            status=ConsultationSession.Status.IN_PROGRESS,
            started_at=timezone.now(),
        )
        return session


class AuditLogTest(BaseTestCase):
    def test_recharge_creates_audit_log(self):
        from wallet.models import WalletAuditLog

        self.recharge_wallet(Decimal("200.00"))
        logs = WalletAuditLog.objects.filter(wallet=self.user_wallet)
        self.assertEqual(logs.count(), 1)
        log = logs.first()
        self.assertEqual(log.action, "credit")
        self.assertEqual(log.amount, Decimal("200.00"))
        self.assertEqual(log.balance_before, Decimal("0.00"))
        self.assertEqual(log.balance_after, Decimal("200.00"))

    def test_billing_creates_debit_audit_logs(self):
        from wallet.models import WalletAuditLog

        self.recharge_wallet(Decimal("500.00"))
        session = ConsultationSession.objects.create(
            user=self.user,
            provider=self.provider,
            per_minute_cost=Decimal("50.00"),
            status=ConsultationSession.Status.IN_PROGRESS,
            started_at=timezone.now() - timedelta(minutes=2),
        )
        bill_active_session(session.id)

        debit_logs = WalletAuditLog.objects.filter(
            wallet=self.user_wallet, action="debit"
        )
        self.assertEqual(debit_logs.count(), 2)
        balances = set(debit_logs.values_list("balance_before", flat=True))
        self.assertIn(Decimal("500.00"), balances)
        self.assertIn(Decimal("450.00"), balances)
