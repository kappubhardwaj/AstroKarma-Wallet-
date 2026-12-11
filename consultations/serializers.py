from rest_framework import serializers

from accounts.serializers import UserSerializer

from .models import BillingRecord, ConsultationSession


class BillingRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = BillingRecord
        fields = ("id", "minute_number", "amount", "billed_at")
        read_only_fields = fields


class ConsultationSessionSerializer(serializers.ModelSerializer):
    user_detail = UserSerializer(source="user", read_only=True)
    provider_detail = UserSerializer(source="provider", read_only=True)
    billing_records = BillingRecordSerializer(many=True, read_only=True)

    class Meta:
        model = ConsultationSession
        fields = (
            "id",
            "user",
            "user_detail",
            "provider",
            "provider_detail",
            "status",
            "per_minute_cost",
            "started_at",
            "ended_at",
            "ended_by",
            "end_reason",
            "actual_duration_minutes",
            "total_billed_amount",
            "billing_records",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "user",
            "status",
            "started_at",
            "ended_at",
            "ended_by",
            "end_reason",
            "actual_duration_minutes",
            "total_billed_amount",
            "created_at",
            "updated_at",
        )


class CreateSessionSerializer(serializers.Serializer):
    per_minute_cost = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, min_value=1
    )


class AssignSessionSerializer(serializers.Serializer):
    provider_id = serializers.UUIDField()
