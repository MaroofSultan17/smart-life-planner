from config.serializers import ApiErrorResponseDto
from django.db import InterfaceError, OperationalError
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from trips.calculations import TripInputError
from trips.models import Destination, Trip
from trips.optimizer import find_alternatives
from trips.serializers import (
    CatalogueDestinationResponseDto,
    TripAlternativesResponseDto,
    TripEstimateRequestDto,
    TripEstimateResponseDto,
    TripPatchRequestDto,
    TripResponseDto,
    TripSaveRequestDto,
    TripUpdateRequestDto,
)
from trips.services import (
    CatalogueUnavailable,
    ReplayConflict,
    StaleTrip,
    catalogue_profiles,
    estimate_trip,
    save_trip,
)


class ConflictApiError(APIException):
    status_code = 409
    default_detail = "The request conflicts with the current state."
    default_code = "conflict"


class CatalogueApiError(APIException):
    status_code = 503
    default_detail = "Destination prices are temporarily unavailable. Please try again."
    default_code = "service_unavailable"


@method_decorator(never_cache, name="dispatch")
class DestinationListView(generics.ListAPIView):
    serializer_class = CatalogueDestinationResponseDto
    queryset = Destination.objects.filter(active=True)

    @extend_schema(
        operation_id="destinations_list",
        tags=["Trips"],
        summary="List active destinations",
        description=(
            "Session required. Paginated 25 per page, ordered by name then id. "
            "Region/type may be blank until configured. A listed destination may "
            "have no priced departure profiles yet."
        ),
        responses={
            200: CatalogueDestinationResponseDto(many=True),
            403: ApiErrorResponseDto,
            404: ApiErrorResponseDto,
            503: ApiErrorResponseDto,
        },
    )
    def get(self, request, *args, **kwargs):
        try:
            self.profiles_by_destination = {}
            for profile in catalogue_profiles():
                self.profiles_by_destination.setdefault(profile["destination_id"], []).append(
                    profile
                )
            return super().get(request, *args, **kwargs)
        except (CatalogueUnavailable, OperationalError, InterfaceError) as exc:
            raise CatalogueApiError() from exc

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["profiles_by_destination"] = getattr(self, "profiles_by_destination", {})

        return context


@method_decorator(never_cache, name="dispatch")
class TripEstimateView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "trip_estimates"

    @extend_schema(
        operation_id="trip_estimates_calculate",
        tags=["Trips"],
        summary="Calculate an unsaved PKR trip estimate",
        description=(
            "Active session and CSRF required. Use catalogue "
            "destination/departure/preferences. Nights are days minus one. All "
            "prices come from the server catalogue; extra owner/price/total fields "
            "are ignored. Includes 10% emergency rounded up to one minor unit. Per- "
            "person amount is rounded up for display and is not a payment split. No "
            "trip is saved and no funds are deducted. 30 requests/minute per user "
            "is an approximate application throttle, not a paid quota. Unsupported "
            "coverage is 422; missing required costs or database availability is "
            "503. No replay token is needed for this read-only calculation."
        ),
        request=TripEstimateRequestDto,
        responses={
            200: TripEstimateResponseDto,
            400: ApiErrorResponseDto,
            403: ApiErrorResponseDto,
            405: ApiErrorResponseDto,
            415: ApiErrorResponseDto,
            422: ApiErrorResponseDto,
            429: OpenApiResponse(
                ApiErrorResponseDto, description="Rate limited; Retry-After header gives seconds."
            ),
            503: ApiErrorResponseDto,
            500: ApiErrorResponseDto,
        },
        examples=[
            OpenApiExample(
                "Configured catalogue route",
                request_only=True,
                description=(
                    "Illustrative request; replace destination and city/preferences "
                    "with a configured profile. These are not supplier prices."
                ),
                value={
                    "destination_id": 1,
                    "departure_city": "Catalogue departure city",
                    "tier": "standard",
                    "transport": "bus",
                    "stay": "hotel",
                    "travellers": 2,
                    "days": 3,
                    "budget_minor": 5000000,
                    "currency": "PKR",
                },
            ),
            OpenApiExample(
                "Invalid nights",
                response_only=True,
                status_codes=["422"],
                value={
                    "error": {
                        "code": "validation_error",
                        "message": "Check the submitted values.",
                        "fields": {"nights": ["Nights must equal days minus one."]},
                    }
                },
            ),
        ],
    )
    def post(self, request):
        dto = TripEstimateRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)

        return Response(TripEstimateResponseDto(_estimate(dto.validated_data)).data)


def _estimate(values):
    try:
        return estimate_trip(**values)
    except TripInputError as exc:
        raise ValidationError({field: [message] for field, message in exc.fields.items()}) from exc
    except CatalogueUnavailable as exc:
        raise CatalogueApiError(str(exc)) from exc


ERRORS = {
    403: ApiErrorResponseDto,
    404: ApiErrorResponseDto,
    405: ApiErrorResponseDto,
    409: ApiErrorResponseDto,
    415: ApiErrorResponseDto,
    422: ApiErrorResponseDto,
    429: OpenApiResponse(ApiErrorResponseDto, description="Rate limited; see Retry-After."),
    503: ApiErrorResponseDto,
}
SAVE_RULES = (
    "Active session and CSRF required. First POST trip-estimates and show the result; send its "
    "catalogue_revision as reviewed_revision and total_minor as reviewed_total_minor. The server "
    "recalculates from the catalogue: if either differs, 409 asks you to review the new estimate. "
    "Repeating a save_token returns the same save; reusing it with other inputs is 409. "
    "Nothing is booked and no funds are deducted. "
)


def _save(request, values, trip=None):
    reviewed = {
        key: values.pop(key)
        for key in ("reviewed_revision", "reviewed_total_minor", "save_token", "revision")
        if key in values
    }
    quote = _estimate(values)
    if (
        quote["catalogue_revision"] != reviewed["reviewed_revision"]
        or quote["total_minor"] != reviewed["reviewed_total_minor"]
    ):
        raise ConflictApiError(
            "The estimate changed since it was reviewed. Recalculate, review and save again."
        )
    try:
        return save_trip(
            owner=request.user,
            quote=quote,
            save_token=reviewed["save_token"],
            trip=trip,
            expected_revision=reviewed.get("revision"),
        )
    except StaleTrip as exc:
        raise ConflictApiError(
            "This trip has a newer revision. Fetch it and review again."
        ) from exc
    except ReplayConflict as exc:
        raise ConflictApiError("This save_token was already used with different inputs.") from exc


@method_decorator(never_cache, name="dispatch")
class TripAlternativesView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "trip_estimates"

    @extend_schema(
        operation_id="trip_alternatives_calculate",
        tags=["Trips"],
        summary="Budget verdict and up to three fitting alternatives",
        description=(
            "Same request as trip-estimates; nothing is saved. Verdict compares the full total "
            "(including emergency) with the budget. Alternatives come from bounded families: "
            "fewer travellers and shorter trips (only when over budget), other destinations with "
            "the same choices, and cheaper choices for the same destination, all from the same "
            "departure city. Each is recalculated and fits the original budget. Order: same "
            "destination type, most travellers, most days, most money left, then stable ids. "
            "The funding suggestion is separate and changes the budget. 503 means the search "
            "failed, unlike an empty list."
        ),
        request=TripEstimateRequestDto,
        responses={200: TripAlternativesResponseDto, **ERRORS},
    )
    def post(self, request):
        dto = TripEstimateRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        quote = _estimate(dto.validated_data)
        try:
            search = find_alternatives(quote)
        except CatalogueUnavailable as exc:
            raise CatalogueApiError(str(exc)) from exc

        return Response(TripAlternativesResponseDto({"estimate": quote, **search}).data)


class SaveThrottleMixin:
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "trip_saves"

    def get_throttles(self):
        return [] if self.request.method == "GET" else super().get_throttles()


@method_decorator(never_cache, name="dispatch")
class TripListView(SaveThrottleMixin, generics.ListAPIView):
    serializer_class = TripResponseDto

    def get_queryset(self):
        return Trip.objects.filter(owner=self.request.user)

    @extend_schema(
        operation_id="trips_list",
        tags=["Trips"],
        summary="List your saved trips",
        description="Session required. Only your own trips, newest save first, 25 per page.",
        responses={200: TripResponseDto(many=True), 403: ApiErrorResponseDto},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        operation_id="trips_create",
        tags=["Trips"],
        summary="Save a reviewed trip estimate",
        description=SAVE_RULES + "201 for a new trip; 200 when the save_token was replayed.",
        request=TripSaveRequestDto,
        responses={201: TripResponseDto, 200: TripResponseDto, **ERRORS},
    )
    def post(self, request):
        dto = TripSaveRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        values = dict(dto.validated_data)
        replay = Trip.objects.filter(owner=request.user, create_token=values["save_token"]).exists()
        trip = _save(request, values)
        code = status.HTTP_200_OK if replay else status.HTTP_201_CREATED

        return Response(TripResponseDto(trip).data, status=code)


@method_decorator(never_cache, name="dispatch")
class TripDetailView(SaveThrottleMixin, APIView):
    def get_object(self):
        return get_object_or_404(
            Trip.objects.select_related("destination_rate"),
            pk=self.kwargs["trip_id"],
            owner=self.request.user,
        )

    @extend_schema(
        operation_id="trips_retrieve",
        tags=["Trips"],
        summary="Read one of your saved trips",
        description="Another user's trip is 404. The estimate is the accepted snapshot.",
        responses={200: TripResponseDto, 403: ApiErrorResponseDto, 404: ApiErrorResponseDto},
    )
    def get(self, request, trip_id):
        return Response(TripResponseDto(self.get_object()).data)

    @extend_schema(
        operation_id="trips_update",
        tags=["Trips"],
        summary="Replace a saved trip with a reviewed estimate",
        description=SAVE_RULES + "All trip inputs are required, plus the current revision.",
        request=TripUpdateRequestDto,
        responses={200: TripResponseDto, **ERRORS},
    )
    def put(self, request, trip_id):
        trip = self.get_object()
        dto = TripUpdateRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)

        return Response(TripResponseDto(_save(request, dict(dto.validated_data), trip)).data)

    @extend_schema(
        operation_id="trips_partial_update",
        tags=["Trips"],
        summary="Change some trip inputs and save the reviewed estimate",
        description=SAVE_RULES + "Omitted trip inputs keep their saved values.",
        request=TripPatchRequestDto,
        responses={200: TripResponseDto, **ERRORS},
    )
    def patch(self, request, trip_id):
        trip = self.get_object()
        dto = TripPatchRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        rate = trip.destination_rate
        values = {
            "destination_id": rate.destination_id,
            "departure_city": trip.departure_city,
            "tier": rate.tier,
            "transport": rate.transport,
            "stay": rate.stay,
            "travellers": trip.travellers,
            "days": trip.days,
            "budget_minor": trip.budget_minor,
            **dto.validated_data,
        }

        return Response(TripResponseDto(_save(request, values, trip)).data)
