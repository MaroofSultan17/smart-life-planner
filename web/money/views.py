import logging
import uuid
from datetime import date
from functools import wraps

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
from money.forms import (
    BudgetForm,
    BudgetLimitForm,
    CategoryForm,
    CategoryRemovalForm,
    IncomeForm,
    OpeningBalanceForm,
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


def _form(request, form_class, initial, operation, *, title, back_url):
    form = form_class(
        request.POST if request.method == "POST" else None,
        initial={"save_token": uuid.uuid4(), **initial},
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
        summary = services.funds_summary(request.user, as_of)
    except ValueError, MoneyInputError:
        return render(
            request,
            "money/unavailable.html",
            {"notice": "Choose a valid date within your recorded history."},
            status=422,
        )
    records = Income.objects.filter(funds=summary["opening"], received_date__lte=summary["as_of"])
    page = Paginator(records, 25).get_page(request.GET.get("page"))
    return render(request, "money/funds.html", {**summary, "page": page})


@money_page
@require_http_methods(["GET", "POST"])
def opening_balance_set(request):
    funds = OpeningBalance.objects.filter(owner=request.user, currency="PKR").first()
    initial = {
        "amount_minor": _text(funds.amount_minor) if funds else "0.00",
        "start_date": funds.start_date if funds else timezone.localdate(),
        "revision": funds.revision if funds else 0,
    }
    return _form(
        request,
        OpeningBalanceForm,
        initial,
        lambda **values: services.set_opening_balance(owner=request.user, **values),
        title="Correct opening funds" if funds else "Set opening funds",
        back_url="money:funds_detail",
    )


@money_page
@require_http_methods(["GET", "POST"])
def income_create(request):
    funds = OpeningBalance.objects.filter(owner=request.user, currency="PKR").first()
    if funds is None:
        return redirect("money:opening_balance_set")
    return _form(
        request,
        IncomeForm,
        {"revision": funds.revision, "received_date": timezone.localdate()},
        lambda **values: services.add_income(owner=request.user, **values),
        title="Add received money",
        back_url="money:funds_detail",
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
        {"month": timezone.localdate().replace(day=1)},
        lambda **values: services.create_budget(owner=request.user, **values),
        title="Create monthly budget",
        back_url="money:budget_list",
    )


@money_page
@require_GET
def budget_detail(request, budget_id):
    budget = get_object_or_404(Budget, owner=request.user, pk=budget_id)
    return render(request, "money/budget.html", services.budget_summary(request.user, budget))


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
