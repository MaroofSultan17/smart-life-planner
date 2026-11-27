import uuid

from django import forms
from django.forms import formset_factory
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from money.allocation import GROUPS, allocation_preview
from money.forms import AmountField, MoneyForm
from money.models import Budget
from money.rules import MoneyConflict, MoneyInputError
from money.services import budget_summary
from money.views import _text, money_page


class AllocationForm(MoneyForm):
    base_minor = AmountField(label="Amount to plan")
    method = forms.ChoiceField(
        choices=[
            ("direct", "Direct amounts"),
            ("50", "50 / 30 / 20"),
            ("70", "70 / 20 / 10"),
            ("custom", "Custom percentages"),
        ]
    )
    needs = AmountField(required=False, label="Custom needs %")
    wants = AmountField(required=False, label="Custom wants %")
    savings = AmountField(required=False, label="Custom savings %")
    revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    funds_revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)

    def allocation_inputs(self):
        values = dict(self.cleaned_data)
        method = values.pop("method")
        percentages = {group: values.pop(group) or 0 for group in GROUPS}
        if method == "50":
            percentages = dict(zip(GROUPS, (5000, 3000, 2000)))
        elif method == "70":
            percentages = dict(zip(GROUPS, (7000, 2000, 1000)))
        values.update(
            mode="direct" if method == "direct" else "groups",
            percentages={} if method == "direct" else percentages,
        )
        return values


class AllocationCategoryForm(forms.Form):
    category_id = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    planned_minor = AmountField(
        label="New plan",
        widget=forms.TextInput(attrs={"class": "form-control", "inputmode": "decimal"}),
    )
    group = forms.ChoiceField(
        required=False,
        choices=[("", "No group (direct)")] + [(group, group.capitalize()) for group in GROUPS],
        widget=forms.Select(attrs={"class": "form-select"}),
    )


CategoryPlans = formset_factory(
    AllocationCategoryForm, extra=0, max_num=200, validate_max=True, absolute_max=200
)


def _allocation(request, budget_id, *, apply=False):
    budget = get_object_or_404(Budget, owner=request.user, pk=budget_id)
    summary = budget_summary(request.user, budget)
    initial = [
        {"category_id": cat.pk, "planned_minor": _text(cat.planned_minor)}
        for cat in summary["categories"]
    ]
    data = request.POST if request.method == "POST" else None
    form = AllocationForm(
        data,
        currency=budget.currency,
        initial={
            "base_minor": "0.00",
            "method": "direct",
            "revision": budget.revision,
            "funds_revision": summary["funds_revision"],
            "save_token": uuid.uuid4(),
        },
    )
    rows = CategoryPlans(data, initial=initial, prefix="categories")
    result = None
    status = 200
    if data is not None:
        valid = form.is_valid() & rows.is_valid()
        if valid:
            try:
                result = allocation_preview(
                    owner=request.user,
                    budget_id=budget.pk,
                    categories=[row.cleaned_data for row in rows],
                    apply=apply,
                    **form.allocation_inputs(),
                )
                if apply:
                    return redirect("money:budget_detail", budget_id=budget.pk)
            except MoneyInputError as exc:
                form.add_error(None, " ".join(exc.fields.values()))
                status = 422
            except MoneyConflict as exc:
                form.add_error(None, str(exc))
                status = 409
        else:
            status = 422
    names = {cat.pk: cat.name for cat in summary["categories"]}
    labelled_rows = [(row, names.get(row.initial.get("category_id"), "Category")) for row in rows]
    return render(
        request,
        "money/allocation.html",
        {
            "budget": budget,
            "summary": summary,
            "form": form,
            "rows": rows,
            "labelled_rows": labelled_rows,
            "preview": result,
        },
        status=status,
    )


@money_page
@require_http_methods(["GET", "POST"])
def allocation_plan(request, budget_id):
    return _allocation(request, budget_id)


@money_page
@require_POST
def allocation_apply(request, budget_id):
    return _allocation(request, budget_id, apply=True)
