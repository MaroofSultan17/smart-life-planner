from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from trips.calculations import (
    MAX_BUDGET_MINOR,
    MAX_DAYS,
    MAX_TOTAL_MINOR,
    MAX_TRAVELLERS,
    STAYS,
    TIERS,
    TRANSPORTS,
)
from trips.models import Destination, Trip
from trips.optimizer import verdict


class StrictIntegerField(serializers.IntegerField):
    def to_internal_value(self, data):
        if type(data) is not int:
            raise serializers.ValidationError(
                "Use a JSON integer, without quotes or fractional digits."
            )

        return super().to_internal_value(data)


class TripEstimateRequestDto(serializers.Serializer):
    destination_id = StrictIntegerField(min_value=1, max_value=9223372036854775807)
    departure_city = serializers.CharField(max_length=100)
    tier = serializers.ChoiceField(choices=TIERS)
    transport = serializers.ChoiceField(choices=TRANSPORTS)
    stay = serializers.ChoiceField(choices=STAYS)
    travellers = StrictIntegerField(min_value=1, max_value=MAX_TRAVELLERS)
    days = StrictIntegerField(min_value=1, max_value=MAX_DAYS)
    nights = StrictIntegerField(
        min_value=0,
        max_value=MAX_DAYS - 1,
        required=False,
        help_text="Optional consistency check; must equal days minus one.",
    )
    budget_minor = StrictIntegerField(
        min_value=1,
        max_value=MAX_BUDGET_MINOR,
        help_text="PKR minor units; 5,000,000 represents PKR 50,000.00.",
    )
    currency = serializers.ChoiceField(choices=("PKR",), default="PKR")

    def validate(self, attrs):
        if "nights" in attrs and attrs["nights"] != attrs["days"] - 1:
            raise serializers.ValidationError({"nights": "Nights must equal days minus one."})

        return attrs


class DestinationResponseDto(serializers.ModelSerializer):
    class Meta:
        model = Destination
        fields = ("id", "name", "region", "destination_type")


class CatalogueProfileDto(serializers.Serializer):
    departure_city = serializers.CharField()
    tier = serializers.ChoiceField(choices=TIERS)
    transport = serializers.ChoiceField(choices=TRANSPORTS)
    stay = serializers.ChoiceField(choices=STAYS)
    as_of = serializers.DateField()
    room_capacity = serializers.IntegerField(allow_null=True)


class CatalogueDestinationResponseDto(DestinationResponseDto):
    available_profiles = serializers.SerializerMethodField()

    class Meta(DestinationResponseDto.Meta):
        fields = DestinationResponseDto.Meta.fields + ("available_profiles",)

    @extend_schema_field(CatalogueProfileDto(many=True))
    def get_available_profiles(self, obj):
        return CatalogueProfileDto(
            self.context["profiles_by_destination"].get(obj.pk, []), many=True
        ).data


class TripCostLineDto(serializers.Serializer):
    code = serializers.CharField()
    label = serializers.CharField()
    quantity = serializers.IntegerField(min_value=0)
    unit = serializers.CharField()
    unit_amount_minor = serializers.IntegerField(min_value=0, allow_null=True)
    amount_minor = serializers.IntegerField(min_value=0, max_value=MAX_TOTAL_MINOR)


class ItineraryDayDto(serializers.Serializer):
    day = serializers.IntegerField(min_value=1, max_value=MAX_DAYS)
    title = serializers.CharField()
    overnight = serializers.BooleanField()


class TripEstimateResponseDto(serializers.Serializer):
    destination = DestinationResponseDto()
    departure_city = serializers.CharField()
    tier = serializers.ChoiceField(choices=TIERS)
    transport = serializers.ChoiceField(choices=TRANSPORTS)
    stay = serializers.ChoiceField(choices=STAYS)
    as_of = serializers.DateField()
    catalogue_revision = serializers.DateTimeField()
    currency = serializers.ChoiceField(choices=("PKR",))
    travellers = serializers.IntegerField(min_value=1, max_value=MAX_TRAVELLERS)
    days = serializers.IntegerField(min_value=1, max_value=MAX_DAYS)
    nights = serializers.IntegerField(min_value=0, max_value=MAX_DAYS - 1)
    rooms = serializers.IntegerField(min_value=0, max_value=MAX_TRAVELLERS)
    budget_minor = serializers.IntegerField(min_value=1, max_value=MAX_BUDGET_MINOR)
    lines = TripCostLineDto(many=True)
    subtotal_minor = serializers.IntegerField(min_value=0, max_value=MAX_TOTAL_MINOR)
    emergency_minor = serializers.IntegerField(min_value=0, max_value=MAX_TOTAL_MINOR)
    total_minor = serializers.IntegerField(min_value=0, max_value=MAX_TOTAL_MINOR)
    per_person_minor = serializers.IntegerField(min_value=0, max_value=MAX_TOTAL_MINOR)
    itinerary = ItineraryDayDto(many=True)


class TripAlternativeDto(serializers.Serializer):
    family = serializers.ChoiceField(
        choices=("fewer_travellers", "shorter_trip", "other_destination", "cheaper_choice")
    )
    family_label = serializers.CharField()
    changes = serializers.ListField(child=serializers.CharField())
    remaining_minor = serializers.IntegerField(min_value=0, max_value=MAX_BUDGET_MINOR)
    quote = TripEstimateResponseDto()


class FundingSuggestionDto(serializers.Serializer):
    minimum_budget_minor = serializers.IntegerField(min_value=1, max_value=MAX_TOTAL_MINOR)
    extra_minor = serializers.IntegerField(min_value=1, max_value=MAX_TOTAL_MINOR)


class TripAlternativesResponseDto(serializers.Serializer):
    estimate = TripEstimateResponseDto()
    verdict = serializers.ChoiceField(choices=("within", "exact", "over"))
    difference_minor = serializers.IntegerField(min_value=0, max_value=MAX_TOTAL_MINOR)
    emergency_pushes_over = serializers.BooleanField()
    alternatives = TripAlternativeDto(many=True, help_text="At most three, best match first.")
    funding = FundingSuggestionDto(
        allow_null=True,
        help_text="Only when over budget. Changes the budget; not a fitting option.",
    )
    cheapest = TripEstimateResponseDto(
        allow_null=True,
        help_text="Cheapest among available estimates (1 traveller, 1 day) when nothing fits.",
    )


class TripSaveRequestDto(TripEstimateRequestDto):
    reviewed_revision = serializers.DateTimeField(
        help_text="catalogue_revision from the estimate the user reviewed."
    )
    reviewed_total_minor = StrictIntegerField(
        min_value=0, max_value=MAX_TOTAL_MINOR, help_text="total_minor the user reviewed."
    )
    save_token = serializers.UUIDField(
        help_text="New UUID per reviewed save. Repeating it returns the same save."
    )


class TripUpdateRequestDto(TripSaveRequestDto):
    revision = StrictIntegerField(min_value=1, help_text="The trip revision being edited.")


class TripPatchRequestDto(serializers.Serializer):
    """PATCH may omit trip inputs; omitted inputs keep their saved values."""

    destination_id = StrictIntegerField(min_value=1, required=False)
    departure_city = serializers.CharField(max_length=100, required=False)
    tier = serializers.ChoiceField(choices=TIERS, required=False)
    transport = serializers.ChoiceField(choices=TRANSPORTS, required=False)
    stay = serializers.ChoiceField(choices=STAYS, required=False)
    travellers = StrictIntegerField(min_value=1, max_value=MAX_TRAVELLERS, required=False)
    days = StrictIntegerField(min_value=1, max_value=MAX_DAYS, required=False)
    budget_minor = StrictIntegerField(min_value=1, max_value=MAX_BUDGET_MINOR, required=False)
    reviewed_revision = serializers.DateTimeField()
    reviewed_total_minor = StrictIntegerField(min_value=0, max_value=MAX_TOTAL_MINOR)
    save_token = serializers.UUIDField()
    revision = StrictIntegerField(min_value=1)


class TripResponseDto(serializers.ModelSerializer):
    verdict = serializers.SerializerMethodField()
    estimate = TripEstimateResponseDto(source="estimate_snapshot")

    class Meta:
        model = Trip
        fields = ("id", "revision", "created_at", "saved_at", "verdict", "estimate")

    @extend_schema_field(serializers.ChoiceField(choices=("within", "exact", "over")))
    def get_verdict(self, obj):
        return verdict(obj.estimate_snapshot["total_minor"], obj.budget_minor)
