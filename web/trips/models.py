from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone

from trips.calculations import (
    MAX_BUDGET_MINOR,
    MAX_DAYS,
    MAX_RATE_MINOR,
    MAX_TRAVELLERS,
    STAYS,
    TIERS,
    TRANSPORTS,
)


class Destination(models.Model):
    name = models.CharField(max_length=100)
    region = models.CharField(max_length=100, blank=True)
    destination_type = models.CharField(max_length=100, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name", "pk")
        constraints = [models.UniqueConstraint(Lower("name"), name="trips_destination_name_ci")]

    def clean(self):
        self.name = self.name.strip()
        if not self.name:
            raise ValidationError({"name": "Enter a destination name."})

    def __str__(self):
        return self.name


class DestinationRate(models.Model):
    destination = models.ForeignKey(Destination, on_delete=models.PROTECT, related_name="rates")
    departure_city = models.CharField(max_length=100)
    tier = models.CharField(max_length=16, choices=TIERS)
    transport = models.CharField(max_length=16, choices=TRANSPORTS)
    stay = models.CharField(max_length=16, choices=STAYS)
    currency = models.CharField(max_length=3, choices=(("PKR", "PKR"),), default="PKR")
    transport_minor = models.PositiveBigIntegerField(validators=[MaxValueValidator(MAX_RATE_MINOR)])
    room_minor = models.PositiveBigIntegerField(
        null=True, blank=True, validators=[MaxValueValidator(MAX_RATE_MINOR)]
    )
    room_capacity = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(MAX_TRAVELLERS)]
    )
    food_minor = models.PositiveBigIntegerField(validators=[MaxValueValidator(MAX_RATE_MINOR)])
    activities_minor = models.PositiveBigIntegerField(
        validators=[MaxValueValidator(MAX_RATE_MINOR)]
    )
    other_minor = models.PositiveBigIntegerField(validators=[MaxValueValidator(MAX_RATE_MINOR)])
    as_of = models.DateField(
        help_text="Date these estimates were reviewed. These are not live supplier quotes."
    )
    revision = models.DateTimeField(auto_now=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ("destination__name", "departure_city", "tier", "transport", "stay", "pk")
        constraints = [
            models.UniqueConstraint(
                "destination",
                Lower("departure_city"),
                "tier",
                "transport",
                "stay",
                name="trips_rate_profile_ci",
            ),
            models.CheckConstraint(
                condition=models.Q(currency="PKR"), name="trips_rate_currency_pkr"
            ),
            models.CheckConstraint(
                condition=models.Q(tier__in=[c[0] for c in TIERS]), name="trips_rate_tier_valid"
            ),
            models.CheckConstraint(
                condition=models.Q(transport__in=[c[0] for c in TRANSPORTS]),
                name="trips_rate_transport_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(stay__in=[c[0] for c in STAYS]), name="trips_rate_stay_valid"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(room_minor__isnull=True, room_capacity__isnull=True)
                    | models.Q(
                        room_minor__isnull=False,
                        room_capacity__isnull=False,
                        room_capacity__gte=1,
                        room_capacity__lte=MAX_TRAVELLERS,
                    )
                ),
                name="trips_rate_room_pair",
            ),
        ] + [
            models.CheckConstraint(
                condition=models.Q(**{f"{field}__lte": MAX_RATE_MINOR}), name=f"trips_{field}_max"
            )
            for field in (
                "transport_minor",
                "room_minor",
                "food_minor",
                "activities_minor",
                "other_minor",
            )
        ]

    def clean(self):
        self.departure_city = self.departure_city.strip()
        if not self.departure_city:
            raise ValidationError(
                {"departure_city": "Enter the departure city covered by these prices."}
            )
        if self.as_of and self.as_of > timezone.localdate():
            raise ValidationError({"as_of": "The review date cannot be in the future."})
        if (self.room_minor is None) != (self.room_capacity is None):
            raise ValidationError(
                "Enter both room cost and capacity, or leave both blank for day trips only."
            )

    def __str__(self):
        return (
            f"{self.destination} from {self.departure_city} · "
            f"{self.get_tier_display()} / {self.get_transport_display()} / "
            f"{self.get_stay_display()}"
        )


class Trip(models.Model):
    """A user's saved, reviewed estimate. The snapshot keeps accepted prices unchanged."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="trips"
    )
    destination_rate = models.ForeignKey(
        DestinationRate, on_delete=models.PROTECT, related_name="trips"
    )
    currency = models.CharField(max_length=3, default="PKR")
    departure_city = models.CharField(max_length=100)
    travellers = models.PositiveSmallIntegerField()
    days = models.PositiveSmallIntegerField()
    nights = models.PositiveSmallIntegerField()
    budget_minor = models.PositiveBigIntegerField()
    revision = models.PositiveIntegerField(default=1)
    accepted_rate_revision = models.DateTimeField()
    estimate_snapshot = models.JSONField()
    create_token = models.UUIDField(editable=False)
    last_save_token = models.UUIDField(editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    saved_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("-saved_at", "-pk")
        constraints = [
            models.UniqueConstraint("owner", "create_token", name="trips_trip_create_replay"),
            models.CheckConstraint(condition=models.Q(currency="PKR"), name="trips_trip_pkr"),
            models.CheckConstraint(
                condition=models.Q(travellers__gte=1, travellers__lte=MAX_TRAVELLERS),
                name="trips_trip_travellers_range",
            ),
            models.CheckConstraint(
                condition=models.Q(days__gte=1, days__lte=MAX_DAYS), name="trips_trip_days_range"
            ),
            models.CheckConstraint(
                condition=models.Q(nights=models.F("days") - 1), name="trips_trip_nights_days"
            ),
            models.CheckConstraint(
                condition=models.Q(budget_minor__gte=1, budget_minor__lte=MAX_BUDGET_MINOR),
                name="trips_trip_budget_range",
            ),
        ]

    def get_absolute_url(self):
        return reverse("trips:trip_detail", args=[self.pk])

    def __str__(self):
        return f"{self.estimate_snapshot['destination']['name']} from {self.departure_city}"
