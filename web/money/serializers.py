from config.serializers import StrictIntegerField
from currency import CURRENCY_MINOR_DIGITS
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from money.models import BUDGET_TYPES, Budget, Category, Expense, Income, OpeningBalance, Refund
from money.rules import MAX_AMOUNT_MINOR, SOURCES


class SaveRequestDto(serializers.Serializer):
    save_token = serializers.UUIDField(
        help_text=(
            "New UUID per intentional submission. Replay with the same values returns "
            "the earlier save; changed values conflict."
        )
    )


class OpeningBalanceRequestDto(SaveRequestDto):
    currency = serializers.ChoiceField(choices=list(CURRENCY_MINOR_DIGITS), required=False)
    amount_minor = StrictIntegerField(min_value=0, max_value=MAX_AMOUNT_MINOR)
    start_date = serializers.DateField(
        help_text="History cutoff, 1900-01-01 through local current date; immutable after creation."
    )
    revision = StrictIntegerField(
        min_value=0, help_text="0 for initial creation; current funds revision for a correction."
    )


class IncomeRequestDto(SaveRequestDto):
    currency = serializers.ChoiceField(choices=list(CURRENCY_MINOR_DIGITS), required=False)
    amount_minor = StrictIntegerField(min_value=1, max_value=MAX_AMOUNT_MINOR)
    received_date = serializers.DateField(
        help_text="Actual receipt date, from your history cutoff through local current date."
    )
    source = serializers.ChoiceField(choices=SOURCES)
    revision = StrictIntegerField(min_value=1, help_text="Current funds revision from GET funds.")


class BudgetRequestDto(SaveRequestDto):
    currency = serializers.ChoiceField(choices=list(CURRENCY_MINOR_DIGITS), required=False)
    budget_type = serializers.ChoiceField(
        choices=BUDGET_TYPES,
        required=False,
        default="general",
        help_text="Starting category list: general, home_kitchen or personal_finance.",
    )
    month = serializers.DateField(
        help_text=(
            "First day of calendar month, 1900–2100; cannot precede opening month. "
            "Future plans allowed."
        )
    )
    planned_limit_minor = StrictIntegerField(
        min_value=0, max_value=MAX_AMOUNT_MINOR, allow_null=True, required=False, default=None
    )


class BudgetUpdateRequestDto(SaveRequestDto):
    planned_limit_minor = StrictIntegerField(
        min_value=0, max_value=MAX_AMOUNT_MINOR, allow_null=True
    )
    revision = StrictIntegerField(min_value=1)


class CategoryRequestDto(SaveRequestDto):
    name = serializers.CharField(max_length=60)
    planned_minor = StrictIntegerField(min_value=0, max_value=MAX_AMOUNT_MINOR)
    revision = StrictIntegerField(min_value=1, help_text="Current parent budget revision.")


class CategoryPatchRequestDto(SaveRequestDto):
    name = serializers.CharField(max_length=60, required=False)
    planned_minor = StrictIntegerField(min_value=0, max_value=MAX_AMOUNT_MINOR, required=False)
    revision = StrictIntegerField(min_value=1)


class CategoryRemovalRequestDto(serializers.Serializer):
    revision = StrictIntegerField(
        min_value=1, help_text="Current parent budget revision. Other cannot be removed."
    )


class AsOfRequestDto(serializers.Serializer):
    currency = serializers.ChoiceField(choices=list(CURRENCY_MINOR_DIGITS), required=False)
    as_of = serializers.DateField(
        required=False,
        help_text=(
            "Through this date (inclusive); default local current date. "
            "No future dates or dates before opening."
        ),
    )


class OpeningBalanceResponseDto(serializers.ModelSerializer):
    class Meta:
        model = OpeningBalance
        fields = ("id", "currency", "amount_minor", "start_date", "revision")


class FundsResponseDto(serializers.Serializer):
    opening = OpeningBalanceResponseDto(allow_null=True)
    as_of = serializers.DateField()
    currency = serializers.CharField()
    opening_minor = serializers.IntegerField(allow_null=True, default=None)
    income_minor = serializers.IntegerField(allow_null=True, default=None)
    spending_minor = serializers.IntegerField(allow_null=True, default=None)
    refunds_minor = serializers.IntegerField(allow_null=True, default=None)
    available_minor = serializers.IntegerField(allow_null=True, default=None)
    revision = serializers.IntegerField(allow_null=True, default=None)


class IncomeResponseDto(serializers.ModelSerializer):
    currency = serializers.CharField(source="funds.currency")
    funds_revision = serializers.IntegerField(source="funds.revision")

    class Meta:
        model = Income
        fields = ("id", "currency", "amount_minor", "received_date", "source", "funds_revision")


class BudgetResponseDto(serializers.ModelSerializer):
    ends_on = serializers.DateField(read_only=True)

    class Meta:
        model = Budget
        fields = (
            "id",
            "currency",
            "budget_type",
            "month",
            "ends_on",
            "planned_limit_minor",
            "revision",
        )


class CategoryResponseDto(serializers.ModelSerializer):
    budget_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Category
        fields = ("id", "budget_id", "name", "planned_minor")


class CategorySummaryDto(CategoryResponseDto):
    spending_minor = serializers.IntegerField(read_only=True)
    refunds_minor = serializers.IntegerField(read_only=True)
    net_minor = serializers.IntegerField(read_only=True)
    remaining_minor = serializers.IntegerField(read_only=True)
    over_plan_minor = serializers.IntegerField(read_only=True)

    class Meta(CategoryResponseDto.Meta):
        fields = CategoryResponseDto.Meta.fields + (
            "spending_minor",
            "refunds_minor",
            "net_minor",
            "remaining_minor",
            "over_plan_minor",
        )


class PriorCategoryRefundDto(serializers.Serializer):
    category_id = serializers.IntegerField()
    name = serializers.CharField()
    source_month = serializers.DateField()
    refunds_minor = serializers.IntegerField()
    net_minor = serializers.IntegerField()


class RefundPageRequestDto(serializers.Serializer):
    refund_page = serializers.IntegerField(
        min_value=1,
        max_value=1_000_000,
        default=1,
        help_text=(
            "Earlier-month refund category groups, 25 per page; "
            "kept separate from current categories."
        ),
    )


class BudgetDetailResponseDto(serializers.Serializer):
    budget = BudgetResponseDto()
    categories = CategorySummaryDto(many=True)
    currency = serializers.CharField()
    history_start = serializers.DateField()
    opening_minor = serializers.IntegerField()
    income_minor = serializers.IntegerField()
    spending_minor = serializers.IntegerField()
    refunds_minor = serializers.IntegerField()
    net_spending_minor = serializers.IntegerField()
    budget_remaining_minor = serializers.IntegerField(allow_null=True)
    funds_revision = serializers.IntegerField()
    prior_category_refunds = PriorCategoryRefundDto(many=True)
    refund_page = serializers.IntegerField()
    refund_pages = serializers.IntegerField()
    prior_refund_category_count = serializers.IntegerField()
    available_minor = serializers.IntegerField()
    planned_minor = serializers.IntegerField()
    unallocated_minor = serializers.IntegerField(allow_null=True)
    over_limit_minor = serializers.IntegerField()
    over_funds_minor = serializers.IntegerField()
    month_funds_minor = serializers.IntegerField(help_text="Opening carry plus income this month.")
    savings_minor = serializers.IntegerField(
        help_text="Recorded money left after net spending; not a transfer. Negative = overspent."
    )
    savings_basis_points = serializers.IntegerField(
        allow_null=True, help_text="savings / month funds, 1234 = 12.34%; null if funds <= 0."
    )
    overspent_minor = serializers.IntegerField()
    unplanned_minor = serializers.IntegerField(help_text="Month funds not in any category plan.")
    overspent_categories = serializers.ListField(child=serializers.CharField())


class ExpenseWriteRequestDto(SaveRequestDto):
    category_id = StrictIntegerField(min_value=1, max_value=9223372036854775807)
    amount_minor = StrictIntegerField(min_value=1, max_value=MAX_AMOUNT_MINOR)
    spent_on = serializers.DateField(
        help_text="Within the source budget month, after history cutoff, not future."
    )
    description = serializers.CharField(
        max_length=500, allow_blank=True, required=False, default=""
    )
    revision = StrictIntegerField(
        min_value=1, help_text="Parent budget revision for creation; expense revision for editing."
    )


class ExpenseCreateRequestDto(ExpenseWriteRequestDto):
    budget_id = StrictIntegerField(min_value=1, max_value=9223372036854775807)


class ExpensePatchRequestDto(SaveRequestDto):
    category_id = StrictIntegerField(min_value=1, max_value=9223372036854775807, required=False)
    amount_minor = StrictIntegerField(min_value=1, max_value=MAX_AMOUNT_MINOR, required=False)
    spent_on = serializers.DateField(required=False)
    description = serializers.CharField(max_length=500, allow_blank=True, required=False)
    revision = StrictIntegerField(min_value=1)


class ExpenseRemovalRequestDto(serializers.Serializer):
    revision = StrictIntegerField(
        min_value=1, help_text="Current expense revision. Refunded purchases cannot be removed."
    )


class ExpenseListQueryDto(serializers.Serializer):
    budget_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807, required=False)


class RefundRequestDto(SaveRequestDto):
    amount_minor = StrictIntegerField(min_value=1, max_value=MAX_AMOUNT_MINOR)
    received_date = serializers.DateField(
        help_text="Actual receipt date, on/after purchase and through local current date."
    )
    revision = StrictIntegerField(min_value=1, help_text="Current source expense revision.")


class ExpenseResponseDto(serializers.ModelSerializer):
    budget_id = serializers.IntegerField(read_only=True)
    category_id = serializers.IntegerField(read_only=True)
    category_name = serializers.CharField(source="category.name")
    currency = serializers.CharField(source="budget.currency")
    refunded_minor = serializers.IntegerField(read_only=True)
    refundable_minor = serializers.SerializerMethodField()

    class Meta:
        model = Expense
        fields = (
            "id",
            "budget_id",
            "category_id",
            "category_name",
            "currency",
            "amount_minor",
            "spent_on",
            "description",
            "revision",
            "refunded_minor",
            "refundable_minor",
            "deleted_at",
        )

    @extend_schema_field(serializers.IntegerField(min_value=0))
    def get_refundable_minor(self, obj):
        return obj.amount_minor - obj.refunded_minor


class RefundResponseDto(serializers.ModelSerializer):
    expense_id = serializers.IntegerField(read_only=True)
    currency = serializers.CharField(source="expense.budget.currency")
    expense_revision = serializers.IntegerField(source="expense.revision")

    class Meta:
        model = Refund
        fields = (
            "id",
            "expense_id",
            "currency",
            "amount_minor",
            "received_date",
            "expense_revision",
        )


class DashboardQueryDto(RefundPageRequestDto):
    budget = serializers.IntegerField(min_value=1, max_value=9223372036854775807, required=False)


class DashboardPeriodDto(serializers.ModelSerializer):
    class Meta:
        model = Budget
        fields = ("id", "month", "currency")


class DashboardChartSeriesDto(serializers.Serializer):
    label = serializers.CharField()
    amounts_minor = serializers.ListField(child=serializers.IntegerField(), max_length=12)
    formatted_amounts = serializers.ListField(child=serializers.CharField(), max_length=12)


class DashboardChartDto(serializers.Serializer):
    currency = serializers.CharField()
    labels = serializers.ListField(child=serializers.CharField(), max_length=12)
    series = DashboardChartSeriesDto(many=True)


class DashboardResponseDto(serializers.Serializer):
    summary = BudgetDetailResponseDto(allow_null=True)
    periods = DashboardPeriodDto(many=True)
    recent_expenses = ExpenseResponseDto(many=True)
    chart = DashboardChartDto(allow_null=True)
    funds_initialized = serializers.BooleanField()
