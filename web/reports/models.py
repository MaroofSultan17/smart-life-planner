import uuid

from currency import CURRENCY_MINOR_DIGITS
from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Report(models.Model):
    """An immutable generated report. The snapshot is history, never a live balance."""

    KIND_TRIP = "trip"
    KIND_BUDGET = "budget"
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports"
    )
    kind = models.CharField(
        max_length=16, choices=((KIND_TRIP, "Trip"), (KIND_BUDGET, "Money")), default=KIND_TRIP
    )
    trip = models.ForeignKey(
        "trips.Trip", on_delete=models.PROTECT, related_name="reports", null=True, blank=True
    )
    budget = models.ForeignKey(
        "money.Budget", on_delete=models.PROTECT, related_name="reports", null=True, blank=True
    )
    source_token = models.CharField(max_length=64, blank=True, default="")
    source_revision = models.PositiveIntegerField()
    currency = models.CharField(max_length=3, default="PKR")
    generated_at = models.DateTimeField(default=timezone.now)
    snapshot = models.JSONField()

    class Meta:
        ordering = ("-generated_at", "-pk")
        constraints = [
            models.UniqueConstraint(
                "owner", "trip", "source_revision", name="reports_one_per_trip_revision"
            ),
            models.UniqueConstraint(
                fields=["owner", "budget", "source_token"],
                condition=models.Q(kind="budget"),
                name="reports_one_per_budget_token",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(kind="trip", trip__isnull=False, budget__isnull=True)
                    | models.Q(kind="budget", trip__isnull=True, budget__isnull=False)
                ),
                name="reports_exactly_one_source",
            ),
            models.CheckConstraint(
                condition=models.Q(currency__in=list(CURRENCY_MINOR_DIGITS)),
                name="reports_currency_supported",
            ),
        ]

    @property
    def filename(self):
        if self.kind == self.KIND_BUDGET:
            return f"money-{self.snapshot['month']}-{self.currency}-{self.source_token[:12]}.pdf"
        name = self.snapshot["trip"]["destination"]["name"]
        name = "".join(c if c.isascii() and c.isalnum() else "-" for c in name)
        return f"estimated-trip-plan-{name.lower()}-r{self.source_revision}.pdf"

    def get_download_url(self):
        return reverse("reports:report_download", args=[self.pk])

    def __str__(self):
        if self.kind == self.KIND_BUDGET:
            return f"Money report · {self.snapshot['month']} {self.currency}"
        name = self.snapshot["trip"]["destination"]["name"]
        return f"Estimated trip plan · {name} r{self.source_revision}"
