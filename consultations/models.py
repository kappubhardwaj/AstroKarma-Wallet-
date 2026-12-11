import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models


class InvalidStateTransition(Exception):
    pass


class ConsultationSession(models.Model):
    class Status(models.TextChoices):
        UNASSIGNED = "unassigned", "Unassigned"
        ASSIGNED = "assigned", "Assigned"
        ACCEPTED_BY_PROVIDER = "accepted_by_provider", "Accepted by Provider"
        IN_PROGRESS = "in_progress", "In Progress"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class EndedBy(models.TextChoices):
        USER = "user", "User"
        PROVIDER = "provider", "Provider"
        SYSTEM = "system", "System"

    VALID_TRANSITIONS = {
        Status.UNASSIGNED: {Status.ASSIGNED, Status.CANCELLED},
        Status.ASSIGNED: {Status.ACCEPTED_BY_PROVIDER, Status.CANCELLED},
        Status.ACCEPTED_BY_PROVIDER: {Status.IN_PROGRESS, Status.CANCELLED},
        Status.IN_PROGRESS: {Status.COMPLETED},
        Status.COMPLETED: frozenset(),
        Status.CANCELLED: frozenset(),
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sessions_as_user",
    )
    provider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sessions_as_provider",
        null=True,
        blank=True,
    )
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.UNASSIGNED,
        db_index=True,
    )
    per_minute_cost = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("50.00")
    )
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.CharField(
        max_length=20, choices=EndedBy.choices, null=True, blank=True
    )
    end_reason = models.CharField(max_length=255, blank=True, default="")
    actual_duration_minutes = models.PositiveIntegerField(default=0)
    total_billed_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Session({self.id}: {self.status})"

    def can_transition_to(self, new_status):
        return new_status in self.VALID_TRANSITIONS.get(self.status, frozenset())

    def transition_to(self, new_status):
        if not self.can_transition_to(new_status):
            raise InvalidStateTransition(
                f"Cannot transition from '{self.get_status_display()}' "
                f"to '{new_status}'"
            )
        self.status = new_status


class BillingRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        ConsultationSession,
        on_delete=models.CASCADE,
        related_name="billing_records",
    )
    minute_number = models.PositiveIntegerField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    billed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["session", "minute_number"],
                name="unique_billing_per_minute",
            ),
        ]
        ordering = ["minute_number"]

    def __str__(self):
        return (
            f"Bill(Session {self.session_id}, "
            f"Min {self.minute_number}: {self.amount})"
        )
