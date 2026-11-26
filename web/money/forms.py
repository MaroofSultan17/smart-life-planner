from currency import parse_amount
from django import forms

from money.rules import MAX_AMOUNT_MINOR, SOURCES


class AmountField(forms.CharField):
    def __init__(self, **kwargs):
        kwargs.setdefault("max_length", 16)
        kwargs.setdefault(
            "help_text", "Plain PKR amount, up to 10,000,000.00. Plans do not deduct cash."
        )
        kwargs.setdefault(
            "widget", forms.TextInput(attrs={"inputmode": "decimal", "autocomplete": "off"})
        )
        super().__init__(**kwargs)

    def clean(self, value):
        value = super().clean(value)
        if value == "":
            return None
        try:
            result = parse_amount(value, "PKR")
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc
        if not 0 <= result <= MAX_AMOUNT_MINOR:
            raise forms.ValidationError("Use an amount from PKR 0.00 to PKR 10,000,000.00.")
        return result


class MoneyForm(forms.Form):
    save_token = forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if not field.widget.is_hidden:
                field.widget.attrs["class"] = (
                    "form-select" if isinstance(field.widget, forms.Select) else "form-control"
                )


class OpeningBalanceForm(MoneyForm):
    amount_minor = AmountField(
        label="Opening amount (PKR)",
        help_text=(
            "Money already held. Do not include receipts you will also add separately. "
            "Zero is allowed."
        ),
    )
    start_date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text="Your recorded history begins on this date. This date stays fixed after saving.",
    )
    revision = forms.IntegerField(min_value=0, widget=forms.HiddenInput)


class IncomeForm(MoneyForm):
    amount_minor = AmountField(
        label="Received amount (PKR)",
        help_text="Record money actually received, not expected income.",
    )
    received_date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    source = forms.ChoiceField(choices=SOURCES)
    revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)


class BudgetForm(MoneyForm):
    month = forms.DateField(
        input_formats=["%Y-%m"], widget=forms.DateInput(attrs={"type": "month"}, format="%Y-%m")
    )
    planned_limit_minor = AmountField(
        label="Planned spending limit (PKR)",
        required=False,
        help_text="Optional planning limit. This is separate from available cash.",
    )


class BudgetLimitForm(MoneyForm):
    planned_limit_minor = AmountField(label="Planned spending limit (PKR)", required=False)
    revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)


class CategoryForm(MoneyForm):
    name = forms.CharField(max_length=60)
    planned_minor = AmountField(label="Planned amount (PKR)")
    revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)


class CategoryRemovalForm(forms.Form):
    revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
