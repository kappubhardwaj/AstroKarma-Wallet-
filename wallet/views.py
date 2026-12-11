import uuid

from django.db import transaction
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .models import Wallet, WalletAuditLog, WalletTransaction
from .serializers import (
    RechargeCallbackSerializer,
    RechargeInitiateSerializer,
    WalletSerializer,
    WalletTransactionSerializer,
)


class WalletDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        wallet, _ = Wallet.objects.get_or_create(user=request.user)
        return Response(WalletSerializer(wallet).data)


class WalletRechargeView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "recharge"

    def post(self, request):
        serializer = RechargeInitiateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        wallet, _ = Wallet.objects.get_or_create(user=request.user)

        txn = WalletTransaction.objects.create(
            wallet=wallet,
            amount=serializer.validated_data["amount"],
            reference=serializer.validated_data["reference"],
            status=WalletTransaction.Status.PENDING,
        )
        return Response(
            WalletTransactionSerializer(txn).data,
            status=status.HTTP_201_CREATED,
        )


class RechargeCallbackView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RechargeCallbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        reference = serializer.validated_data["reference"]
        callback_status = serializer.validated_data["status"]

        with transaction.atomic():
            try:
                txn = WalletTransaction.objects.select_for_update().get(
                    reference=reference
                )
            except WalletTransaction.DoesNotExist:
                return Response(
                    {"error": "Transaction not found"},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if txn.status != WalletTransaction.Status.PENDING:
                return Response(
                    {
                        "message": "Transaction already processed",
                        "transaction": WalletTransactionSerializer(txn).data,
                    }
                )

            if callback_status == "success":
                txn.status = WalletTransaction.Status.SUCCESS
                txn.save(update_fields=["status", "updated_at"])

                wallet = Wallet.objects.select_for_update().get(
                    id=txn.wallet_id
                )
                balance_before = wallet.balance
                wallet.balance += txn.amount
                wallet.save(update_fields=["balance", "updated_at"])

                WalletAuditLog.objects.create(
                    wallet=wallet,
                    action=WalletAuditLog.Action.CREDIT,
                    amount=txn.amount,
                    balance_before=balance_before,
                    balance_after=wallet.balance,
                    reference=f"recharge:{txn.reference}",
                )
            else:
                txn.status = WalletTransaction.Status.FAILED
                txn.save(update_fields=["status", "updated_at"])

        txn.refresh_from_db()
        return Response(
            {
                "message": "Callback processed",
                "transaction": WalletTransactionSerializer(txn).data,
            }
        )


class WalletTransactionListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        wallet, _ = Wallet.objects.get_or_create(user=request.user)
        txns = wallet.transactions.all()[:50]
        return Response(WalletTransactionSerializer(txns, many=True).data)
