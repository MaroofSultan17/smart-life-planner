from currency import parse_amount
from django import forms

from trips.calculations import MAX_BUDGET_MINOR, MAX_DAYS, MAX_TRAVELLERS, STAYS, TIERS, TRANSPORTS
from trips.models import Destination


class TripEstimateForm(forms.Form):
    destination = forms.ModelChoiceField(queryset=Destination.objects.none(), empty_label=None)
    departure_city = forms.ChoiceField(label="Departure city")
    travellers = forms.IntegerField(min_value=1, max_value=MAX_TRAVELLERS, initial=1)
    days = forms.IntegerField(
        min_value=1,
        max_value=MAX_DAYS,
        initial=3,
        help_text="Nights are days minus one. A one-day trip has no overnight stay.",
    )
    tier = forms.ChoiceField(choices=TIERS, label="Cost tier")
    transport = forms.ChoiceField(choices=TRANSPORTS)
    stay = forms.ChoiceField(choices=STAYS, label="Stay preference")
    budget = forms.CharField(
        max_length=16,
        label="Trip budget (PKR)",
        help_text="Use a plain amount, such as 50000.00. Maximum PKR 10,000,000.00.",
        widget=forms.TextInput(
            attrs={
                "inputmode": "decimal",
                "autocomplete": "off",
                "pattern": r"[0-9]+(\.[0-9]{1,2})?",
            }
        ),
    )

    def __init__(self, *args, profiles, **kwargs):
        super().__init__(*args, **kwargs)
        ids = {row["destination_id"] for row in profiles}
        self.fields["destination"].queryset = Destination.objects.filter(active=True, pk__in=ids)
        self.fields["departure_city"].choices = [
            (city, city) for city in sorted({row["departure_city"] for row in profiles})
        ]
        if profiles:
            first = profiles[0]
            if first["room_capacity"] is None and "days" not in self.initial:
                self.initial["days"] = 1
            defaults = {
                "destination": first["destination_id"],
                **{key: first[key] for key in ("departure_city", "tier", "transport", "stay")},
            }
            for key, value in defaults.items():
                self.initial.setdefault(key, value)
        for field in self.fields.values():
            field.widget.attrs["class"] = (
                "form-select" if isinstance(field.widget, forms.Select) else "form-control"
            )

    def clean_budget(self):
        try:
            amount_minor = parse_amount(self.cleaned_data["budget"], "PKR")
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc
        if not 1 <= amount_minor <= MAX_BUDGET_MINOR:
            raise forms.ValidationError("Enter a budget from PKR 0.01 to PKR 10,000,000.00.")

        return amount_minor


class TripSaveForm(forms.Form):
    """What the user reviewed. Only used to detect changes; prices are always recalculated."""

    reviewed_revision = forms.CharField(max_length=40)
    reviewed_total_minor = forms.IntegerField(min_value=0)
    save_token = forms.UUIDField()
    trip_revision = forms.IntegerField(min_value=1, required=False)


def budget_text(amount_minor):
    whole, fraction = divmod(amount_minor, 100)

    return f"{whole}.{fraction:02d}"
