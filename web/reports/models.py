import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Report(models.Model):
    """An immutable generated report. The snapshot is history, never a live balance."""

    KIND_TRIP = "trip"
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports"
    )
    kind = models.CharField(max_length=16, choices=((KIND_TRIP, "Trip"),), default=KIND_TRIP)
    trip = models.ForeignKey("trips.Trip", on_delete=models.PROTECT, related_name="reports")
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
            models.CheckConstraint(condition=models.Q(currency="PKR"), name="reports_report_pkr"),
        ]

    @property
    def filename(self):
        name = self.snapshot["trip"]["destination"]["name"]
        name = "".join(c if c.isascii() and c.isalnum() else "-" for c in name)
        return f"estimated-trip-plan-{name.lower()}-r{self.source_revision}.pdf"

    def get_download_url(self):
        return reverse("reports:report_download", args=[self.pk])

    def __str__(self):
        name = self.snapshot["trip"]["destination"]["name"]
        return f"Estimated trip plan · {name} r{self.source_revision}"
