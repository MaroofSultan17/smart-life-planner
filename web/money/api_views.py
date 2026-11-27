import logging

from config.serializers import ApiErrorResponseDto
from django.db import InterfaceError, OperationalError
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import generics
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from money import services
from money.dashboard import dashboard_summary
from money.models import Budget, Category, Income, OpeningBalance
from money.rules import MoneyConflict, MoneyInputError
from money.serializers import (
    AsOfRequestDto,
    BudgetDetailResponseDto,
    BudgetRequestDto,
    BudgetResponseDto,
    BudgetUpdateRequestDto,
    CategoryPatchRequestDto,
    CategoryRemovalRequestDto,
    CategoryRequestDto,
    CategoryResponseDto,
    DashboardQueryDto,
    DashboardResponseDto,
    FundsResponseDto,
    IncomeRequestDto,
    IncomeResponseDto,
    OpeningBalanceRequestDto,
    OpeningBalanceResponseDto,
    RefundPageRequestDto,
)

ERRORS = {code: ApiErrorResponseDto for code in (400, 403, 404, 405, 409, 415, 422, 500, 503)}
ERRORS[429] = OpenApiResponse(
    ApiErrorResponseDto, description="Rate limited; Retry-After gives seconds."
)
RULES = (
    "Active same-origin session required; writes need CSRF. Foreign records are 404. "
    "Money is exact integer minor units in the record currency (100 = 1.00); maximum "
    "1,000,000,000. "
    "PKR, USD, EUR, GBP, AED and SAR histories stay separate; no conversion. New funds/budgets "
    "default to the user's preference unless currency is supplied. Existing records retain "
    "currency. "
    "Owner and derived totals supplied by clients are ignored. Writes are atomic. "
    "Supply a new UUID save_token per intentional submission; repeating it with the same "
    "values returns the prior save. Changed values or a stale required revision return 409. "
    "Approximate write throttle 30/min per user. Plans do not deduct available cash. "
    "Staff status alone grants no access to another user's money. "
)


class MoneyConflictApiError(APIException):
    status_code = 409
    default_detail = "The record changed. Reload and review."


class MoneyUnavailableApiError(APIException):
    status_code = 503
    default_detail = "Money records are temporarily unavailable. Please try again."


class MoneyApiMixin:
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "money_writes"

    @method_decorator(never_cache)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def get_throttles(self):
        if self.request.method in {"GET", "HEAD", "OPTIONS"} or not hasattr(
            self, self.request.method.lower()
        ):
            return []
        return super().get_throttles()

    def handle_exception(self, exc):
        if isinstance(exc, MoneyInputError):
            exc = ValidationError(exc.fields)
        elif isinstance(exc, MoneyConflict):
            exc = MoneyConflictApiError(str(exc))
        elif isinstance(exc, (OperationalError, InterfaceError)):
            logging.getLogger(__name__).error("Money API unavailable (%s).", type(exc).__name__)
            exc = MoneyUnavailableApiError()
        return super().handle_exception(exc)


class DashboardView(MoneyApiMixin, APIView):
    @extend_schema(
        operation_id="dashboard_retrieve",
        tags=["Dashboard"],
        summary="Your selected month's money overview",
        description=(
            "Active session required; GET only, no writes or cache. Optional owned budget ID; "
            "foreign/missing ID is 404. Default current saved month, then latest past, then newest "
            "future month. Canonical Budget summary plus latest 10 expenses by spending date/id. "
            "Picker includes latest 24 months plus an older selected one. Chart contains at most "
            "12 nonzero categories from visible tables, ranked by planned/net magnitude; exact "
            "minor units and formatted values share the source. Earlier refund groups paginate "
            "via refund_page. No budgets returns null summary/chart, never fabricated totals. "
            "Read failure is 503; optional trends/allocation actions are not delivered."
        ),
        parameters=[DashboardQueryDto],
        responses={200: DashboardResponseDto, **ERRORS},
    )
    def get(self, request):
        query = DashboardQueryDto(data=request.query_params)
        query.is_valid(raise_exception=True)
        values = dict(query.validated_data)
        budget_id = values.pop("budget", None)
        return Response(
            DashboardResponseDto(
                dashboard_summary(request.user, budget_id=budget_id, **values)
            ).data
        )


class FundsView(MoneyApiMixin, APIView):
    @extend_schema(
        operation_id="funds_retrieve",
        tags=["Funds"],
        summary="Your recorded funds and balance",
        description=RULES
        + (
            "Returns null opening/totals until initialized, never invented zeros on read failure. "
            "As-of dates are inclusive in Asia/Karachi."
        ),
        parameters=[AsOfRequestDto],
        responses={200: FundsResponseDto, **ERRORS},
    )
    def get(self, request):
        query = AsOfRequestDto(data=request.query_params)
        query.is_valid(raise_exception=True)
        return Response(
            FundsResponseDto(services.funds_summary(request.user, **query.validated_data)).data
        )


class OpeningBalanceView(MoneyApiMixin, APIView):
    @extend_schema(
        operation_id="funds_opening_update",
        tags=["Funds"],
        summary="Set or correct your opening amount",
        description=RULES
        + (
            "Singleton per owner/currency. Zero is valid. Initial revision is 0; corrections "
            "require the current funds revision and cannot change start_date. Other fields "
            "are not writable. Returns 201 on initialization, 200 for correction/replay."
        ),
        request=OpeningBalanceRequestDto,
        responses={201: OpeningBalanceResponseDto, 200: OpeningBalanceResponseDto, **ERRORS},
        examples=[
            OpenApiExample(
                "Initial zero balance",
                value={
                    "amount_minor": 0,
                    "start_date": "2026-01-01",
                    "revision": 0,
                    "save_token": "88cb1717-a737-44ae-aaec-0ea68726cd81",
                },
                request_only=True,
            )
        ],
    )
    def put(self, request):
        dto = OpeningBalanceRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        currency = services.selected_currency(request.user, dto.validated_data.get("currency"))
        exists = OpeningBalance.objects.filter(owner=request.user, currency=currency).exists()
        funds = services.set_opening_balance(owner=request.user, **dto.validated_data)
        return Response(OpeningBalanceResponseDto(funds).data, status=200 if exists else 201)


class IncomeListView(MoneyApiMixin, generics.ListAPIView):
    serializer_class = IncomeResponseDto

    def get_queryset(self):
        return Income.objects.filter(funds__owner=self.request.user).select_related("funds")

    @extend_schema(
        operation_id="income_list",
        tags=["Funds"],
        summary="List actual received money",
        description=RULES
        + (
            "25 per page, receipt date/id descending. Salary is manual, not inferred. "
            "No income update or deletion endpoint."
        ),
        responses={200: IncomeResponseDto(many=True), **ERRORS},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        operation_id="income_create",
        tags=["Funds"],
        summary="Record actual received money",
        description=RULES
        + (
            "Opening funds must exist. Amount is positive; received_date must fall between "
            "the history cutoff and local current date. Source is salary/freelance/other. "
            "Funds-history total is capped at 100,000,000,000,000 minor units. Receipt advances "
            "the funds revision. 201 new; 200 replay."
        ),
        request=IncomeRequestDto,
        responses={201: IncomeResponseDto, 200: IncomeResponseDto, **ERRORS},
    )
    def post(self, request):
        dto = IncomeRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        exists = Income.objects.filter(
            funds__owner=request.user, create_token=dto.validated_data["save_token"]
        ).exists()
        income = services.add_income(owner=request.user, **dto.validated_data)
        return Response(IncomeResponseDto(income).data, status=200 if exists else 201)


class BudgetListView(MoneyApiMixin, generics.ListAPIView):
    serializer_class = BudgetResponseDto

    def get_queryset(self):
        return Budget.objects.filter(owner=self.request.user)

    @extend_schema(
        operation_id="budgets_list",
        tags=["Budgets"],
        summary="List your calendar-month plans",
        description=RULES + "25 per page, month/id descending.",
        responses={200: BudgetResponseDto(many=True), **ERRORS},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        operation_id="budgets_create",
        tags=["Budgets"],
        summary="Create a month and copy default categories",
        description=RULES
        + (
            "One month per owner/currency; first day required. Cannot precede opening month; "
            "future planning is allowed through 2100. Optional nonnegative planning limit, "
            "null means none. Copies active defaults atomically and includes Other. "
            "201 new; 200 replay."
        ),
        request=BudgetRequestDto,
        responses={201: BudgetResponseDto, 200: BudgetResponseDto, **ERRORS},
    )
    def post(self, request):
        dto = BudgetRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        exists = Budget.objects.filter(
            owner=request.user, create_token=dto.validated_data["save_token"]
        ).exists()
        budget = services.create_budget(owner=request.user, **dto.validated_data)
        return Response(BudgetResponseDto(budget).data, status=200 if exists else 201)


class BudgetDetailView(MoneyApiMixin, APIView):
    def get_object(self):
        return get_object_or_404(Budget, owner=self.request.user, pk=self.kwargs["budget_id"])

    @extend_schema(
        operation_id="budgets_retrieve",
        parameters=[RefundPageRequestDto],
        tags=["Budgets"],
        summary="Month, carry-forward and category plans",
        description=RULES
        + (
            "Opening derives from earlier funds, income, spending and refunds, without synthetic "
            "carry income. Shows net category actuals and exact planning warnings. Earlier-month "
            "refund categories stay separate, 25 groups/page via refund_page. funds_revision "
            "covers historical changes; the first month identifies its history cutoff."
        ),
        responses={200: BudgetDetailResponseDto, **ERRORS},
    )
    def get(self, request, budget_id):
        query = RefundPageRequestDto(data=request.query_params)
        query.is_valid(raise_exception=True)
        return Response(
            BudgetDetailResponseDto(
                services.budget_summary(request.user, self.get_object(), **query.validated_data)
            ).data
        )

    @extend_schema(
        operation_id="budgets_update",
        tags=["Budgets"],
        summary="Replace the optional monthly planning limit",
        description=RULES
        + (
            "Full writable representation is planned_limit_minor (including null), revision "
            "and save_token. Month/currency/owner are immutable; no budget deletion endpoint."
        ),
        request=BudgetUpdateRequestDto,
        responses={200: BudgetResponseDto, **ERRORS},
    )
    def put(self, request, budget_id):
        self.get_object()
        dto = BudgetUpdateRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        return Response(
            BudgetResponseDto(
                services.update_budget(
                    owner=request.user, budget_id=budget_id, **dto.validated_data
                )
            ).data
        )


class CategoryListView(MoneyApiMixin, generics.ListAPIView):
    serializer_class = CategoryResponseDto

    def get_queryset(self):
        budget = get_object_or_404(Budget, owner=self.request.user, pk=self.kwargs["budget_id"])
        return budget.categories.all()

    @extend_schema(
        operation_id="categories_list",
        tags=["Budgets"],
        summary="List a month's categories",
        description=RULES + "25 per page, name/id ascending; at most 200 categories per budget.",
        responses={200: CategoryResponseDto(many=True), **ERRORS},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        operation_id="categories_create",
        tags=["Budgets"],
        summary="Add a category with your chosen plan",
        description=RULES
        + (
            "Name uses NFKC, collapsed whitespace and casefold uniqueness; 1–60 characters "
            "including a letter/digit. Nonnegative plan. Requires parent budget revision. "
            "201 new; 200 replay."
        ),
        request=CategoryRequestDto,
        responses={201: CategoryResponseDto, 200: CategoryResponseDto, **ERRORS},
    )
    def post(self, request, budget_id):
        self.get_queryset()
        dto = CategoryRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        exists = Category.objects.filter(
            budget_id=budget_id, create_token=dto.validated_data["save_token"]
        ).exists()
        category = services.save_category(
            owner=request.user, budget_id=budget_id, **dto.validated_data
        )
        return Response(CategoryResponseDto(category).data, status=200 if exists else 201)


class CategoryDetailView(MoneyApiMixin, APIView):
    def get_object(self):
        return get_object_or_404(
            Category,
            budget__owner=self.request.user,
            budget_id=self.kwargs["budget_id"],
            pk=self.kwargs["category_id"],
        )

    @extend_schema(
        operation_id="categories_retrieve",
        tags=["Budgets"],
        summary="Read one category",
        description=RULES,
        responses={200: CategoryResponseDto, **ERRORS},
    )
    def get(self, request, budget_id, category_id):
        return Response(CategoryResponseDto(self.get_object()).data)

    def _save(self, request, budget_id, category_id, dto_class):
        category = self.get_object()
        dto = dto_class(data=request.data)
        dto.is_valid(raise_exception=True)
        values = {
            "name": category.name,
            "planned_minor": category.planned_minor,
            **dto.validated_data,
        }
        return Response(
            CategoryResponseDto(
                services.save_category(
                    owner=request.user, budget_id=budget_id, category_id=category_id, **values
                )
            ).data
        )

    @extend_schema(
        operation_id="categories_update",
        tags=["Budgets"],
        summary="Replace category name and plan",
        description=RULES
        + (
            "Name, planned_minor, parent revision and save_token are required. "
            "Other cannot be renamed."
        ),
        request=CategoryRequestDto,
        responses={200: CategoryResponseDto, **ERRORS},
    )
    def put(self, request, budget_id, category_id):
        return self._save(request, budget_id, category_id, CategoryRequestDto)

    @extend_schema(
        operation_id="categories_partial_update",
        tags=["Budgets"],
        summary="Change category name or plan",
        description=RULES
        + (
            "Omitted name/plan keep their saved values. Parent revision and save_token "
            "remain required. Other cannot be renamed."
        ),
        request=CategoryPatchRequestDto,
        responses={200: CategoryResponseDto, **ERRORS},
    )
    def patch(self, request, budget_id, category_id):
        return self._save(request, budget_id, category_id, CategoryPatchRequestDto)

    @extend_schema(
        operation_id="categories_destroy",
        tags=["Budgets"],
        summary="Confirm category removal",
        description=RULES
        + (
            "Supply current parent revision in JSON body. Other is protected. Releases the "
            "plan without changing cash. No token required; replay after removal is 404. "
            "Moves purchases and linked refund attribution to Other atomically. No GET deletion."
        ),
        request=CategoryRemovalRequestDto,
        responses={204: None, **ERRORS},
    )
    def delete(self, request, budget_id, category_id):
        self.get_object()
        dto = CategoryRemovalRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        services.remove_category(
            owner=request.user, budget_id=budget_id, category_id=category_id, **dto.validated_data
        )
        return Response(status=204)
