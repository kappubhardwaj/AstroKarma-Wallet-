from django.contrib import admin

from .models import Wallet, WalletAuditLog, WalletTransaction


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = ("user", "balance", "created_at", "updated_at")
    search_fields = ("user__username", "user__email")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(WalletTransaction)
class WalletTransactionAdmin(admin.ModelAdmin):
    list_display = ("reference", "wallet", "amount", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("reference", "wallet__user__username")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(WalletAuditLog)
class WalletAuditLogAdmin(admin.ModelAdmin):
    list_display = ("wallet", "action", "amount", "balance_before", "balance_after", "timestamp")
    list_filter = ("action",)
    search_fields = ("reference", "wallet__user__username")
    readonly_fields = ("id", "wallet", "action", "amount", "balance_before", "balance_after", "reference", "timestamp")
