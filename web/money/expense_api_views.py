from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiExample, extend_schema
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from money import services
from money.api_views import ERRORS, RULES, MoneyApiMixin
from money.models import Budget, Expense, Refund
from money.serializers import (
    ExpenseCreateRequestDto,
    ExpenseListQueryDto,
    ExpensePatchRequestDto,
    ExpenseRemovalRequestDto,
    ExpenseResponseDto,
    ExpenseWriteRequestDto,
    RefundRequestDto,
    RefundResponseDto,
)

EXPENSE_RULES = (
    RULES + "Spending dates must be within the selected budget month, on/after opening cutoff "
    "and through local current date (Asia/Karachi). Negative funds remain visible; no clamping. "
    "Description is optional, at most 500 characters. Budget/owner/currency are immutable. "
)
REFUND_RULES = (
    RULES + "Actual received refunds only, dated on/after purchase and through local current date. "
    "Their cumulative total cannot exceed the purchase. They affect receipt-date funds without "
    "moving the purchase or becoming income. A receipt-month budget need not exist. "
    "Original categories stay distinct across months. Refunds cannot be edited or removed. "
)


def expense_response(owner, expense):
    record = services.expense_records(owner, include_deleted=True).get(pk=expense.pk)
    return ExpenseResponseDto(record).data


class ExpenseListView(MoneyApiMixin, generics.ListAPIView):
    serializer_class = ExpenseResponseDto

    def get_queryset(self):
        query = ExpenseListQueryDto(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        records = services.expense_records(self.request.user)
        if "budget_id" in query.validated_data:
            budget = get_object_or_404(
                Budget, owner=self.request.user, pk=query.validated_data["budget_id"]
            )
            records = records.filter(budget=budget)
        return records

    @extend_schema(
        operation_id="expenses_list",
        tags=["Expenses"],
        summary="List your actual purchases",
        description=EXPENSE_RULES
        + (
            "25 per page, spending date/id descending; removed expenses excluded. "
            "Optional owned budget_id filter."
        ),
        parameters=[ExpenseListQueryDto],
        responses={200: ExpenseResponseDto(many=True), **ERRORS},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        operation_id="expenses_create",
        tags=["Expenses"],
        summary="Record an actual expense",
        description=EXPENSE_RULES
        + (
            "Creation requires the parent budget revision. 201 new; 200 replay. Replaying a "
            "removed expense's token never restores spending; its deleted_at remains set."
        ),
        request=ExpenseCreateRequestDto,
        responses={201: ExpenseResponseDto, 200: ExpenseResponseDto, **ERRORS},
        examples=[
            OpenApiExample(
                "Actual purchase",
                request_only=True,
                value={
                    "budget_id": 1,
                    "category_id": 1,
                    "amount_minor": 250000,
                    "spent_on": "2026-01-10",
                    "description": "Groceries",
                    "revision": 1,
                    "save_token": "8f4e3cde-f10b-45ab-97aa-f73d2be9bd27",
                },
            )
        ],
    )
    def post(self, request):
        dto = ExpenseCreateRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        values = dto.validated_data
        exists = Expense.objects.filter(
            budget__owner=request.user,
            budget_id=values["budget_id"],
            create_token=values["save_token"],
        ).exists()
        expense = services.save_expense(owner=request.user, **values)
        return Response(expense_response(request.user, expense), status=200 if exists else 201)


class ExpenseDetailView(MoneyApiMixin, APIView):
    def get_object(self):
        return get_object_or_404(
            services.expense_records(self.request.user), pk=self.kwargs["expense_id"]
        )

    @extend_schema(
        operation_id="expenses_retrieve",
        tags=["Expenses"],
        summary="Purchase and refundable balance",
        description=EXPENSE_RULES,
        responses={200: ExpenseResponseDto, **ERRORS},
    )
    def get(self, request, expense_id):
        return Response(ExpenseResponseDto(self.get_object()).data)

    def _save(self, request, dto_class):
        expense = self.get_object()
        dto = dto_class(data=request.data)
        dto.is_valid(raise_exception=True)
        values = {
            field: getattr(expense, field)
            for field in ("category_id", "amount_minor", "spent_on", "description")
        }
        values.update(dto.validated_data)
        saved = services.save_expense(
            owner=request.user, budget_id=expense.budget_id, expense_id=expense.pk, **values
        )
        return Response(expense_response(request.user, saved))

    @extend_schema(
        operation_id="expenses_update",
        tags=["Expenses"],
        summary="Replace expense inputs safely",
        description=EXPENSE_RULES
        + (
            "Requires category_id, amount_minor, spent_on, expense revision and save_token. "
            "Omitted description becomes blank. Amount cannot go below received refunds or "
            "purchase date after an existing refund."
        ),
        request=ExpenseWriteRequestDto,
        responses={200: ExpenseResponseDto, **ERRORS},
    )
    def put(self, request, expense_id):
        return self._save(request, ExpenseWriteRequestDto)

    @extend_schema(
        operation_id="expenses_partial_update",
        tags=["Expenses"],
        summary="Correct selected expense inputs",
        description=EXPENSE_RULES
        + (
            "Omitted inputs retain stored values. Expense revision and save_token remain "
            "required; refund constraints apply as with PUT."
        ),
        request=ExpensePatchRequestDto,
        responses={200: ExpenseResponseDto, **ERRORS},
    )
    def patch(self, request, expense_id):
        return self._save(request, ExpensePatchRequestDto)

    @extend_schema(
        operation_id="expenses_destroy",
        tags=["Expenses"],
        summary="Confirm removal of an unrefunded expense",
        description=EXPENSE_RULES
        + (
            "JSON body requires current expense revision. Refunded purchases are protected "
            "(422). Removal excludes spending and recalculates later balances; replay tombstone "
            "remains. Subsequent GET/DELETE is 404. No refund cascade."
        ),
        request=ExpenseRemovalRequestDto,
        responses={204: None, **ERRORS},
    )
    def delete(self, request, expense_id):
        expense = self.get_object()
        dto = ExpenseRemovalRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        services.remove_expense(
            owner=request.user,
            budget_id=expense.budget_id,
            expense_id=expense.pk,
            **dto.validated_data,
        )
        return Response(status=204)


class RefundListView(MoneyApiMixin, generics.ListAPIView):
    serializer_class = RefundResponseDto

    def get_object(self):
        return get_object_or_404(
            services.expense_records(self.request.user), pk=self.kwargs["expense_id"]
        )

    def get_queryset(self):
        return Refund.objects.filter(expense=self.get_object()).select_related("expense__budget")

    @extend_schema(
        operation_id="refunds_list",
        tags=["Expenses"],
        summary="List received refunds for a purchase",
        description=REFUND_RULES
        + (
            "25 per page, receipt date/id descending. expense_revision reflects "
            "the current purchase revision."
        ),
        responses={200: RefundResponseDto(many=True), **ERRORS},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        operation_id="refunds_create",
        tags=["Expenses"],
        summary="Record a partial or full received refund",
        description=REFUND_RULES
        + (
            "Requires current expense revision and save_token. Purchase lock prevents "
            "concurrent over-refunds. 201 new; 200 replay. Expense and funds revisions advance."
        ),
        request=RefundRequestDto,
        responses={201: RefundResponseDto, 200: RefundResponseDto, **ERRORS},
    )
    def post(self, request, expense_id):
        self.get_object()
        dto = RefundRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        exists = Refund.objects.filter(
            expense_id=expense_id, create_token=dto.validated_data["save_token"]
        ).exists()
        refund = services.add_refund(
            owner=request.user, expense_id=expense_id, **dto.validated_data
        )
        return Response(RefundResponseDto(refund).data, status=200 if exists else 201)
