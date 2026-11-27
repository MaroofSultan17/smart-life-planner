from config.serializers import StrictIntegerField
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from money.allocation import allocation_preview
from money.api_views import ERRORS, RULES, MoneyApiMixin
from money.rules import MAX_AMOUNT_MINOR
from money.serializers import SaveRequestDto


class AllocationCategoryDto(serializers.Serializer):
    category_id = StrictIntegerField(min_value=1)
    planned_minor = StrictIntegerField(min_value=0, max_value=MAX_AMOUNT_MINOR)
    group = serializers.ChoiceField(
        choices=["", "needs", "wants", "savings"], required=False, default=""
    )


class AllocationPercentagesDto(serializers.Serializer):
    needs = StrictIntegerField(min_value=0, max_value=10_000)
    wants = StrictIntegerField(min_value=0, max_value=10_000)
    savings = StrictIntegerField(min_value=0, max_value=10_000)


class AllocationRequestDto(SaveRequestDto):
    base_minor = StrictIntegerField(min_value=1, max_value=MAX_AMOUNT_MINOR)
    mode = serializers.ChoiceField(choices=["direct", "groups"])
    percentages = AllocationPercentagesDto(required=False, default=dict)
    categories = AllocationCategoryDto(many=True, allow_empty=False, max_length=200)
    revision = StrictIntegerField(min_value=1)
    funds_revision = StrictIntegerField(min_value=1)


class AllocationGroupDto(serializers.Serializer):
    name = serializers.CharField()
    target_minor = serializers.IntegerField()
    unallocated_minor = serializers.IntegerField()


class AllocationPreviewCategoryDto(AllocationCategoryDto):
    name = serializers.CharField()
    previous_minor = serializers.IntegerField()


class AllocationResponseDto(serializers.Serializer):
    allocated_minor = serializers.IntegerField()
    unallocated_minor = serializers.IntegerField()
    groups = AllocationGroupDto(many=True)
    categories = AllocationPreviewCategoryDto(many=True, required=False)


class AllocationPreviewView(MoneyApiMixin, APIView):
    @extend_schema(
        operation_id="allocation_preview",
        tags=["Allocation"],
        summary="Preview category plan replacements",
        description=RULES
        + (
            "No write. Submit every current category once. mode groups uses integer percentage "
            "basis points (10000=100%). Targets and user-entered plans are recalculated; no equal"
            " splitting. Base must fit positive current and selected-month funds. revision and "
            "funds_revision must match the budget summary. Cancelling makes no change."
        ),
        request=AllocationRequestDto,
        responses={200: AllocationResponseDto, **ERRORS},
    )
    def post(self, request, budget_id):
        dto = AllocationRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        return Response(
            AllocationResponseDto(
                allocation_preview(owner=request.user, budget_id=budget_id, **dto.validated_data)
            ).data
        )


class AllocationApplyView(MoneyApiMixin, APIView):
    @extend_schema(
        operation_id="allocation_apply",
        tags=["Allocation"],
        summary="Apply reviewed category plans",
        description=RULES
        + (
            "Same payload as preview; replaces all category plans atomically and stores "
            "allocation inputs. Creates no income or spending. Changed funds/plans reject the "
            "stale preview with 409. Replay after later changes conflicts."
        ),
        request=AllocationRequestDto,
        responses={200: AllocationResponseDto, **ERRORS},
    )
    def post(self, request, budget_id):
        dto = AllocationRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        return Response(
            AllocationResponseDto(
                allocation_preview(
                    owner=request.user, budget_id=budget_id, apply=True, **dto.validated_data
                )
            ).data
        )
