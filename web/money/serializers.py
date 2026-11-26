from config.serializers import StrictIntegerField
from rest_framework import serializers

from money.models import Budget, Category, Income, OpeningBalance
from money.rules import MAX_AMOUNT_MINOR, SOURCES


class SaveRequestDto(serializers.Serializer):
    save_token = serializers.UUIDField(
        help_text=(
            "New UUID per intentional submission. Replay with the same values returns "
            "the earlier save; changed values conflict."
        )
    )


class OpeningBalanceRequestDto(SaveRequestDto):
    amount_minor = StrictIntegerField(min_value=0, max_value=MAX_AMOUNT_MINOR)
    start_date = serializers.DateField(
        help_text="History cutoff, 1900-01-01 through local current date; immutable after creation."
    )
    revision = StrictIntegerField(
        min_value=0, help_text="0 for initial creation; current funds revision for a correction."
    )


class IncomeRequestDto(SaveRequestDto):
    amount_minor = StrictIntegerField(min_value=1, max_value=MAX_AMOUNT_MINOR)
    received_date = serializers.DateField(
        help_text="Actual receipt date, from your history cutoff through local current date."
    )
    source = serializers.ChoiceField(choices=SOURCES)
    revision = StrictIntegerField(min_value=1, help_text="Current funds revision from GET funds.")


class BudgetRequestDto(SaveRequestDto):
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
        fields = ("id", "currency", "month", "ends_on", "planned_limit_minor", "revision")


class CategoryResponseDto(serializers.ModelSerializer):
    budget_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Category
        fields = ("id", "budget_id", "name", "planned_minor")


class BudgetDetailResponseDto(serializers.Serializer):
    budget = BudgetResponseDto()
    categories = CategoryResponseDto(many=True)
    currency = serializers.CharField()
    history_start = serializers.DateField()
    opening_minor = serializers.IntegerField()
    income_minor = serializers.IntegerField()
    available_minor = serializers.IntegerField()
    planned_minor = serializers.IntegerField()
    unallocated_minor = serializers.IntegerField(allow_null=True)
    over_limit_minor = serializers.IntegerField()
    over_funds_minor = serializers.IntegerField()
