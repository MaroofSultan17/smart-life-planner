from datetime import timedelta

from currency import format_money, parse_amount
from django import forms
from django.contrib import admin
from django.db.models import Count, Q
from django.utils import timezone
from unfold.admin import ModelAdmin
from unfold.contrib.filters.admin import (
    BooleanRadioFilter,
    ChoicesDropdownFilter,
    RelatedDropdownFilter,
)
from unfold.decorators import display
from unfold.widgets import UnfoldAdminTextInputWidget

from trips.calculations import MAX_RATE_MINOR
from trips.models import Destination, DestinationRate


class RateAmountField(forms.CharField):
    widget = UnfoldAdminTextInputWidget

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.widget.attrs.update(
            {"prefix": "PKR", "inputmode": "decimal", "placeholder": "0.00", "autocomplete": "off"}
        )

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


STALE_AFTER_DAYS = 90


class PriceAgeFilter(admin.SimpleListFilter):
    title = "price age"
    parameter_name = "stale"

    def lookups(self, request, model_admin):
        return (("1", f"Older than {STALE_AFTER_DAYS} days"), ("0", "Reviewed recently"))

    def queryset(self, request, queryset):
        cutoff = timezone.localdate() - timedelta(days=STALE_AFTER_DAYS)
        if self.value() == "1":
            return queryset.filter(as_of__lt=cutoff)
        if self.value() == "0":
            return queryset.filter(as_of__gte=cutoff)

        return queryset


ACTIVE_LABELS = {"Active": "success", "Hidden": "danger"}


@admin.register(Destination)
class DestinationAdmin(ModelAdmin):
    list_display = ("name", "region", "destination_type", "price_count", "status")
    list_filter = (("active", BooleanRadioFilter),)
    list_filter_submit = True
    search_fields = ("name", "region")
    warn_unsaved_form = True
    fieldsets = (
        (None, {"fields": ("name", "region", "destination_type")}),
        (
            "Visibility",
            {
                "fields": ("active",),
                "description": "Hidden destinations disappear from the planner.",
            },
        ),
    )

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(price_total=Count("rates", filter=Q(rates__active=True)))
        )

    @display(description="Active prices", ordering="price_total")
    def price_count(self, obj):
        return obj.price_total or "None yet"

    @display(description="Status", label=ACTIVE_LABELS)
    def status(self, obj):
        return "Active" if obj.active else "Hidden"

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DestinationRate)
class DestinationRateAdmin(ModelAdmin):
    form = DestinationRateForm
    list_display = (
        "destination",
        "departure_city",
        "choice",
        "transport_price",
        "room_price",
        "as_of",
        "status",
    )
    list_select_related = ("destination",)
    list_filter = (
        ("destination", RelatedDropdownFilter),
        ("tier", ChoicesDropdownFilter),
        ("transport", ChoicesDropdownFilter),
        ("stay", ChoicesDropdownFilter),
        PriceAgeFilter,
        ("active", BooleanRadioFilter),
    )
    list_filter_submit = True
    search_fields = ("destination__name", "departure_city")
    readonly_fields = ("revision",)
    warn_unsaved_form = True
    fieldsets = (
        ("Route", {"fields": ("destination", "departure_city", ("tier", "transport", "stay"))}),
        (
            "Prices (PKR estimates)",
            {
                "fields": (
                    "transport_minor",
                    ("room_minor", "room_capacity"),
                    "food_minor",
                    "activities_minor",
                    "other_minor",
                    "currency",
                ),
                "description": "Leave room price and capacity blank for day-trip-only routes.",
            },
        ),
        ("Review", {"fields": ("as_of", "active", "revision")}),
    )

    @display(description="Tier / transport / stay")
    def choice(self, obj):
        return (
            f"{obj.get_tier_display()} · {obj.get_transport_display()} · {obj.get_stay_display()}"
        )

    @display(description="Transport", ordering="transport_minor")
    def transport_price(self, obj):
        return format_money(obj.transport_minor, obj.currency)

    @display(description="Room / night", ordering="room_minor")
    def room_price(self, obj):
        return (
            "Day trips only"
            if obj.room_minor is None
            else format_money(obj.room_minor, obj.currency)
        )

    @display(description="Status", label=ACTIVE_LABELS)
    def status(self, obj):
        return "Active" if obj.active else "Hidden"

    def has_delete_permission(self, request, obj=None):
        return False
