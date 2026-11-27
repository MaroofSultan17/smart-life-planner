import logging
import uuid
from datetime import date
from functools import partial, wraps

from currency import CURRENCY_MINOR_DIGITS
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import InterfaceError, OperationalError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from money import services
from money.dashboard import dashboard_summary
from money.forms import (
    BudgetForm,
    BudgetLimitForm,
    CategoryForm,
    CategoryRemovalForm,
    DashboardQueryForm,
    ExpenseForm,
    ExpenseRemovalForm,
    IncomeForm,
    OpeningBalanceForm,
    RefundForm,
    RefundPageForm,
)
from money.models import Budget, Category, Income, OpeningBalance
from money.rules import MoneyConflict, MoneyInputError


def money_page(view):
    @login_required
    @never_cache
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except (OperationalError, InterfaceError) as exc:
            logging.getLogger(__name__).error(
                "Money operation unavailable (%s).", type(exc).__name__
            )
            return render(request, "money/unavailable.html", status=503)

    return wrapped


def _text(value):
    if value is None:
        return ""
    whole, fraction = divmod(value, 100)
    return f"{whole}.{fraction:02d}"


def _form(request, form_class, initial, operation, *, title, back_url, currency="PKR"):
    form = form_class(
        request.POST if request.method == "POST" else None,
        initial={"save_token": uuid.uuid4(), **initial},
        currency=currency,
    )
    code = 200
    if request.method == "POST" and form.is_valid():
        try:
            operation(**form.cleaned_data)
            messages.success(request, "Changes saved.")
            return redirect(back_url)
        except MoneyInputError as exc:
            for field, message in exc.fields.items():
                form.add_error(field if field in form.fields else None, message)
            code = 422
        except MoneyConflict as exc:
            form.add_error(None, str(exc))
            code = 409
        except (OperationalError, InterfaceError) as exc:
            logging.getLogger(__name__).error("Money save unavailable (%s).", type(exc).__name__)
            form.add_error(
                None, "The save could not be confirmed. Reload and review before retrying."
            )
            code = 503
    return render(
        request,
        "money/form.html",
        {"form": form, "title": title, "back_url": back_url},
        status=code,
    )


@money_page
@require_GET
@transaction.atomic
def funds_detail(request):
    as_of = request.GET.get("as_of")
    try:
        as_of = date.fromisoformat(as_of) if as_of else None
        summary = services.funds_summary(request.user, as_of, currency=request.GET.get("currency"))
    except ValueError, MoneyInputError:
        return render(
            request,
            "money/unavailable.html",
            {"notice": "Choose a valid date within your recorded history."},
            status=422,
        )
    records = Income.objects.filter(funds=summary["opening"], received_date__lte=summary["as_of"])
    page = Paginator(records, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "money/funds.html",
        {**summary, "page": page, "currencies": list(CURRENCY_MINOR_DIGITS)},
    )


@money_page
@require_http_methods(["GET", "POST"])
def opening_balance_set(request):
    try:
        currency = services.selected_currency(request.user, request.GET.get("currency"))
    except MoneyInputError:
        return render(
            request,
            "money/unavailable.html",
            {"notice": "Choose a supported currency."},
            status=422,
        )
    funds = OpeningBalance.objects.filter(owner=request.user, currency=currency).first()
    initial = {
        "currency": currency,
        "amount_minor": _text(funds.amount_minor) if funds else "0.00",
        "start_date": funds.start_date if funds else timezone.localdate(),
        "revision": funds.revision if funds else 0,
    }
    return _form(
        request,
        OpeningBalanceForm,
        initial,
        lambda **values: services.set_opening_balance(owner=request.user, **values),
        title=f"Correct opening funds ({currency})" if funds else f"Set opening funds ({currency})",
        back_url=reverse("money:funds_detail") + f"?currency={currency}",
        currency=currency,
    )


@money_page
@require_http_methods(["GET", "POST"])
def income_create(request):
    try:
        currency = services.selected_currency(request.user, request.GET.get("currency"))
    except MoneyInputError:
        return render(
            request,
            "money/unavailable.html",
            {"notice": "Choose a supported currency."},
            status=422,
        )
    funds = OpeningBalance.objects.filter(owner=request.user, currency=currency).first()
    if funds is None:
        return redirect(reverse("money:opening_balance_set") + f"?currency={currency}")
    return _form(
        request,
        IncomeForm,
        {"currency": currency, "revision": funds.revision, "received_date": timezone.localdate()},
        lambda **values: services.add_income(owner=request.user, **values),
        title="Add received money",
        back_url=reverse("money:funds_detail") + f"?currency={currency}",
        currency=currency,
    )


@money_page
@require_GET
def budget_list(request):
    page = Paginator(Budget.objects.filter(owner=request.user), 25).get_page(
        request.GET.get("page")
    )
    return render(request, "money/budgets.html", {"page": page})


@money_page
@require_http_methods(["GET", "POST"])
def budget_create(request):
    return _form(
        request,
        BudgetForm,
        {"currency": request.user.preferred_currency, "month": timezone.localdate().replace(day=1)},
        lambda **values: services.create_budget(owner=request.user, **values),
        title="Create monthly budget",
        back_url="money:budget_list",
        currency=request.user.preferred_currency,
    )


@money_page
@require_GET
def budget_detail(request, budget_id):
    budget = get_object_or_404(Budget, owner=request.user, pk=budget_id)
    query = RefundPageForm(request.GET)
    if not query.is_valid():
        return render(
            request, "money/unavailable.html", {"notice": "Choose a valid refund page."}, status=422
        )
    return render(
        request,
        "money/budget.html",
        services.budget_summary(request.user, budget, query.cleaned_data["refund_page"] or 1),
    )


@money_page
@require_http_methods(["GET", "POST"])
def budget_edit(request, budget_id):
    budget = get_object_or_404(Budget, owner=request.user, pk=budget_id)
    return _form(
        request,
        BudgetLimitForm,
        {"planned_limit_minor": _text(budget.planned_limit_minor), "revision": budget.revision},
        lambda **values: services.update_budget(owner=request.user, budget_id=budget.pk, **values),
        title="Edit planning limit",
        back_url=budget_url(budget.pk),
        currency=budget.currency,
    )


def budget_url(budget_id):
    return reverse("money:budget_detail", args=[budget_id])


@money_page
@require_http_methods(["GET", "POST"])
def budget_categories(request, budget_id, category_id=None):
    budget = get_object_or_404(Budget, owner=request.user, pk=budget_id)
    category = get_object_or_404(Category, budget=budget, pk=category_id) if category_id else None
    initial = {
        "name": category.name if category else "",
        "planned_minor": _text(category.planned_minor) if category else "0.00",
        "revision": budget.revision,
    }
    return _form(
        request,
        CategoryForm,
        initial,
        lambda **values: services.save_category(
            owner=request.user, budget_id=budget.pk, category_id=category_id, **values
        ),
        title="Edit category" if category else "Add category",
        back_url=budget_url(budget.pk),
        currency=budget.currency,
    )


@money_page
@require_http_methods(["GET", "POST"])
def category_delete(request, budget_id, category_id):
    budget = get_object_or_404(Budget, owner=request.user, pk=budget_id)
    category = get_object_or_404(Category, budget=budget, pk=category_id)
    form = CategoryRemovalForm(
        request.POST if request.method == "POST" else None, initial={"revision": budget.revision}
    )
    code = 200
    if request.method == "POST" and form.is_valid():
        try:
            services.remove_category(
                owner=request.user,
                budget_id=budget.pk,
                category_id=category.pk,
                **form.cleaned_data,
            )
            messages.success(request, "Category removed. Available funds are unchanged.")
            return redirect(budget_url(budget.pk))
        except MoneyInputError as exc:
            form.add_error(None, next(iter(exc.fields.values())))
            code = 422
        except MoneyConflict as exc:
            form.add_error(None, str(exc))
            code = 409
        except (OperationalError, InterfaceError) as exc:
            logging.getLogger(__name__).error(
                "Category removal unavailable (%s).", type(exc).__name__
            )
            form.add_error(
                None, "Removal could not be confirmed. Reload and review before retrying."
            )
            code = 503
    return render(
        request,
        "money/category_delete.html",
        {"form": form, "budget": budget, "category": category},
        status=code,
    )


@money_page
@require_GET
def expense_list(request, budget_id):
    budget = get_object_or_404(Budget, owner=request.user, pk=budget_id)
    records = services.expense_records(request.user).filter(budget=budget)
    page = Paginator(records, 25).get_page(request.GET.get("page"))
    return render(request, "money/expenses.html", {"budget": budget, "page": page})


def _expense(request, budget_id, expense_id):
    return get_object_or_404(
        services.expense_records(request.user), budget_id=budget_id, pk=expense_id
    )


def expense_url(expense):
    return reverse("money:expense_detail", args=[expense.budget_id, expense.pk])


@money_page
@require_GET
@transaction.atomic
def expense_detail(request, budget_id, expense_id):
    budget = get_object_or_404(Budget, owner=request.user, pk=budget_id)
    OpeningBalance.objects.select_for_update().get(owner=request.user, currency=budget.currency)
    expense = _expense(request, budget_id, expense_id)
    page = Paginator(expense.refunds.all(), 25).get_page(request.GET.get("page"))
    return render(
        request,
        "money/expense.html",
        {
            "expense": expense,
            "budget": expense.budget,
            "page": page,
            "refundable_minor": expense.amount_minor - expense.refunded_minor,
        },
    )


@money_page
@require_http_methods(["GET", "POST"])
def expense_create(request, budget_id):
    budget = get_object_or_404(Budget, owner=request.user, pk=budget_id)
    return _form(
        request,
        partial(ExpenseForm, budget=budget),
        {"spent_on": min(timezone.localdate(), budget.ends_on), "revision": budget.revision},
        lambda category_id, **values: services.save_expense(
            owner=request.user, budget_id=budget.pk, category_id=category_id.pk, **values
        ),
        title=f"Add expense · {budget.month:%B %Y}",
        back_url=reverse("money:expense_list", args=[budget.pk]),
    )


@money_page
@require_http_methods(["GET", "POST"])
def expense_edit(request, budget_id, expense_id):
    expense = _expense(request, budget_id, expense_id)
    initial = {
        "category_id": expense.category_id,
        "amount_minor": _text(expense.amount_minor),
        "spent_on": expense.spent_on,
        "description": expense.description,
        "revision": expense.revision,
    }
    return _form(
        request,
        partial(ExpenseForm, budget=expense.budget),
        initial,
        lambda category_id, **values: services.save_expense(
            owner=request.user,
            budget_id=budget_id,
            expense_id=expense_id,
            category_id=category_id.pk,
            **values,
        ),
        title="Edit expense",
        back_url=expense_url(expense),
    )


@money_page
@require_http_methods(["GET", "POST"])
def refund_create(request, budget_id, expense_id):
    expense = _expense(request, budget_id, expense_id)
    return _form(
        request,
        RefundForm,
        {
            "amount_minor": _text(expense.amount_minor - expense.refunded_minor),
            "received_date": timezone.localdate(),
            "revision": expense.revision,
        },
        lambda **values: services.add_refund(owner=request.user, expense_id=expense.pk, **values),
        title=f"Record refund · {expense.category.name}",
        back_url=expense_url(expense),
        currency=expense.budget.currency,
    )


@money_page
@require_http_methods(["GET", "POST"])
def expense_delete(request, budget_id, expense_id):
    expense = _expense(request, budget_id, expense_id)
    form = ExpenseRemovalForm(
        request.POST if request.method == "POST" else None, initial={"revision": expense.revision}
    )
    code = 200
    if request.method == "POST" and form.is_valid():
        try:
            services.remove_expense(
                owner=request.user, budget_id=budget_id, expense_id=expense_id, **form.cleaned_data
            )
            messages.success(request, "Expense removed from spending.")
            return redirect("money:expense_list", budget_id=budget_id)
        except MoneyInputError as exc:
            form.add_error(None, next(iter(exc.fields.values())))
            code = 422
        except MoneyConflict as exc:
            form.add_error(None, str(exc))
            code = 409
        except (OperationalError, InterfaceError) as exc:
            logging.getLogger(__name__).error(
                "Expense removal unavailable (%s).", type(exc).__name__
            )
            form.add_error(None, "Removal could not be confirmed. Reload and review.")
            code = 503
    return render(
        request, "money/expense_delete.html", {"expense": expense, "form": form}, status=code
    )


@money_page
@require_GET
def dashboard(request):
    query = DashboardQueryForm(request.GET)
    if not query.is_valid():
        return render(
            request,
            "money/unavailable.html",
            {"notice": "Choose a valid budget period and refund page."},
            status=422,
        )
    data = dashboard_summary(
        request.user,
        budget_id=query.cleaned_data["budget"],
        refund_page=query.cleaned_data["refund_page"] or 1,
    )
    return render(request, "money/dashboard.html", {**data, "today": timezone.localdate()})
