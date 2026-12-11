import uuid
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import User
from wallet.models import Wallet, WalletTransaction


class Command(BaseCommand):
    help = "Seed demo users, wallets, and sample recharge transactions"

    def add_arguments(self, parser):
        parser.add_argument(
            "--no-input",
            action="store_true",
            help="Skip confirmation prompt",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if User.objects.filter(username="demo_user").exists():
            self.stdout.write(self.style.WARNING("Demo data already exists — skipping."))
            return

        user = User.objects.create_user(
            username="demo_user",
            email="demo_user@example.com",
            password="demo1234pass",
            role=User.Role.USER,
        )
        provider = User.objects.create_user(
            username="demo_provider",
            email="demo_provider@example.com",
            password="demo1234pass",
            role=User.Role.PROVIDER,
        )

        wallet = Wallet.objects.get(user=user)
        ref = f"seed-{uuid.uuid4().hex[:8]}"
        WalletTransaction.objects.create(
            wallet=wallet,
            amount=Decimal("1000.00"),
            reference=ref,
            status=WalletTransaction.Status.SUCCESS,
        )
        wallet.balance = Decimal("1000.00")
        wallet.save(update_fields=["balance"])

        self.stdout.write(self.style.SUCCESS(
            f"Created demo_user (balance: 1000) and demo_provider.\n"
            f"Login: demo_user / demo1234pass  |  demo_provider / demo1234pass"
        ))
