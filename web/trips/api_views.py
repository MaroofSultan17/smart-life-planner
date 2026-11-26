from config.serializers import ApiErrorResponseDto
from django.db import InterfaceError, OperationalError
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import generics
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from trips.calculations import TripInputError
from trips.models import Destination
from trips.serializers import (
    CatalogueDestinationResponseDto,
    TripEstimateRequestDto,
    TripEstimateResponseDto,
)
from trips.services import CatalogueUnavailable, catalogue_profiles, estimate_trip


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
        try:
            estimate = estimate_trip(**dto.validated_data)
        except TripInputError as exc:
            raise ValidationError(
                {field: [message] for field, message in exc.fields.items()}
            ) from exc
        except CatalogueUnavailable as exc:
            raise CatalogueApiError(str(exc)) from exc

        return Response(TripEstimateResponseDto(estimate).data)
