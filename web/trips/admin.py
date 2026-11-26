from currency import parse_amount
from django import forms
from django.contrib import admin

from trips.calculations import MAX_RATE_MINOR
from trips.models import Destination, DestinationRate


class RateAmountField(forms.CharField):
    def clean(self, value):
        text = super().clean(value)
        if not text and not self.required:
            return None
        try:
            amount = parse_amount(text, "PKR")
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc
        if not 0 <= amount <= MAX_RATE_MINOR:
            raise forms.ValidationError("Enter a PKR amount between 0.00 and 10,000,000.00.")

        return amount


class DestinationRateForm(forms.ModelForm):
    transport_minor = RateAmountField(label="Return transport per traveller (PKR)", max_length=16)
    room_minor = RateAmountField(label="Room per night (PKR)", max_length=16, required=False)
    food_minor = RateAmountField(label="Food per traveller/day (PKR)", max_length=16)
    activities_minor = RateAmountField(label="Activities per traveller/trip (PKR)", max_length=16)
    other_minor = RateAmountField(label="Other allowance for whole trip (PKR)", max_length=16)

    class Meta:
        model = DestinationRate
        fields = (
            "destination",
            "departure_city",
            "tier",
            "transport",
            "stay",
            "currency",
            "transport_minor",
            "room_minor",
            "room_capacity",
            "food_minor",
            "activities_minor",
            "other_minor",
            "as_of",
            "active",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            for name in (
                "transport_minor",
                "room_minor",
                "food_minor",
                "activities_minor",
                "other_minor",
            ):
                amount = getattr(self.instance, name)
                self.initial[name] = (
                    f"{amount // 100}.{amount % 100:02d}" if amount is not None else ""
                )


@admin.register(Destination)
class DestinationAdmin(admin.ModelAdmin):
    list_display = ("name", "region", "destination_type", "active")
    list_filter = ("active",)
    search_fields = ("name",)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DestinationRate)
class DestinationRateAdmin(admin.ModelAdmin):
    form = DestinationRateForm
    list_display = ("destination", "departure_city", "tier", "transport", "stay", "as_of", "active")
    list_select_related = ("destination",)
    list_filter = ("active", "tier", "transport", "stay")
    search_fields = ("destination__name", "departure_city")
    readonly_fields = ("revision",)

    def has_delete_permission(self, request, obj=None):
        return False
