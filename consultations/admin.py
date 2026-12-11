from django.contrib import admin

from .models import BillingRecord, ConsultationSession


class BillingRecordInline(admin.TabularInline):
    model = BillingRecord
    extra = 0
    readonly_fields = ("id", "minute_number", "amount", "billed_at")


@admin.register(ConsultationSession)
class ConsultationSessionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "provider",
        "status",
        "per_minute_cost",
        "actual_duration_minutes",
        "total_billed_amount",
        "created_at",
    )
    list_filter = ("status", "ended_by")
    search_fields = ("user__username", "provider__username")
    readonly_fields = ("id", "created_at", "updated_at")
    inlines = [BillingRecordInline]


@admin.register(BillingRecord)
class BillingRecordAdmin(admin.ModelAdmin):
    list_display = ("session", "minute_number", "amount", "billed_at")
    list_filter = ("session",)
    readonly_fields = ("id", "billed_at")
