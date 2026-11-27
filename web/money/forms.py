from currency import CURRENCY_MINOR_DIGITS, parse_amount
from django import forms

from money.models import BUDGET_TYPES
from money.rules import MAX_AMOUNT_MINOR, SOURCES


class AmountField(forms.CharField):
    def __init__(self, **kwargs):
        kwargs.setdefault("max_length", 16)
        kwargs.setdefault(
            "help_text",
            (
                "Plain amount in the displayed currency, up to 10,000,000.00. Plans do not deduct"
                " cash."
            ),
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
            result = parse_amount(value)
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc
        if not 0 <= result <= MAX_AMOUNT_MINOR:
            raise forms.ValidationError("Use an amount from 0.00 to 10,000,000.00.")
        return result


class MoneyForm(forms.Form):
    save_token = forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self, *args, currency=None, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if currency:
                field.label = (field.label or "").replace(
                    "(PKR)", "" if "currency" in self.fields else f"({currency})"
                )
            if not field.widget.is_hidden:
                field.widget.attrs["class"] = (
                    "form-select" if isinstance(field.widget, forms.Select) else "form-control"
                )

    def clean(self):
        values = super().clean()
        if (
            "currency" in self.fields
            and not values.get("currency")
            and "currency" not in self.errors
        ):
            values["currency"] = self.initial.get("currency", "PKR")
        return values


class OpeningBalanceForm(MoneyForm):
    currency = forms.ChoiceField(
        choices=[(code, code) for code in CURRENCY_MINOR_DIGITS], required=False
    )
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
    currency = forms.ChoiceField(
        choices=[(code, code) for code in CURRENCY_MINOR_DIGITS], required=False
    )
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
    currency = forms.ChoiceField(
        choices=[(code, code) for code in CURRENCY_MINOR_DIGITS], required=False
    )
    month = forms.DateField(
        input_formats=["%Y-%m"], widget=forms.DateInput(attrs={"type": "month"}, format="%Y-%m")
    )
    budget_type = forms.ChoiceField(
        choices=BUDGET_TYPES,
        initial="general",
        help_text="Sets the starting categories. You can add, rename or remove them later.",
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


class ExpenseForm(MoneyForm):
    category_id = forms.ModelChoiceField(label="Category", queryset=None)
    amount_minor = AmountField(
        label="Spent amount (PKR)",
        help_text="Actual purchase amount. Spending may leave a negative balance.",
    )
    spent_on = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    description = forms.CharField(
        max_length=500, required=False, widget=forms.Textarea(attrs={"rows": 3})
    )
    revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)

    def __init__(self, *args, budget, **kwargs):
        kwargs.pop("currency", None)
        super().__init__(*args, currency=budget.currency, **kwargs)
        self.fields["category_id"].queryset = budget.categories.all()
        self.fields["category_id"].label_from_instance = lambda category: category.name


class RefundForm(MoneyForm):
    amount_minor = AmountField(
        label="Refund received (PKR)", help_text="Record only money already returned to you."
    )
    received_date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)


class ExpenseRemovalForm(forms.Form):
    revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)


class RefundPageForm(forms.Form):
    refund_page = forms.IntegerField(min_value=1, max_value=1_000_000, required=False)


class DashboardQueryForm(RefundPageForm):
    budget = forms.IntegerField(min_value=1, max_value=9223372036854775807, required=False)
