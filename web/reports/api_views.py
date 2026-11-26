from config.serializers import ApiErrorResponseDto
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from trips.models import Trip

from reports.models import Report
from reports.serializers import ReportCreateRequestDto, ReportResponseDto
from reports.services import ReportFailed, generate_trip_report
from reports.services import render as render_pdf
from reports.views import pdf_response


class ReportApiError(APIException):
    status_code = 503
    default_detail = "The PDF could not be created. Please try again."
    default_code = "service_unavailable"


@method_decorator(never_cache, name="dispatch")
class ReportListView(generics.ListAPIView):
    serializer_class = ReportResponseDto
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "report_generation"

    def get_throttles(self):
        return [] if self.request.method == "GET" else super().get_throttles()

    def get_queryset(self):
        return Report.objects.filter(owner=self.request.user)

    @extend_schema(
        operation_id="reports_list",
        tags=["Reports"],
        summary="List your generated reports",
        description="Session required. Only your own reports, newest first, 25 per page.",
        responses={200: ReportResponseDto(many=True), 403: ApiErrorResponseDto},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        operation_id="reports_create",
        tags=["Reports"],
        summary="Generate the PDF report for a saved trip",
        description=(
            "Active session and CSRF required. Uses the trip's current saved revision and its "
            "accepted snapshot, never live prices. The first request for a revision renders and "
            "records a report (201); repeats return that same report (200). A later trip save "
            "creates a new revision and a new report; older reports never change. Another user's "
            "trip is 404. A render failure is 503 and records nothing."
        ),
        request=ReportCreateRequestDto,
        responses={
            201: ReportResponseDto,
            200: ReportResponseDto,
            403: ApiErrorResponseDto,
            404: ApiErrorResponseDto,
            422: ApiErrorResponseDto,
            429: OpenApiResponse(ApiErrorResponseDto, description="Rate limited; see Retry-After."),
            503: ApiErrorResponseDto,
        },
    )
    def post(self, request):
        dto = ReportCreateRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        trip = get_object_or_404(Trip, pk=dto.validated_data["trip_id"], owner=request.user)
        try:
            report, _, created = generate_trip_report(owner=request.user, trip=trip)
        except ReportFailed as exc:
            raise ReportApiError() from exc
        code = status.HTTP_201_CREATED if created else status.HTTP_200_OK

        return Response(ReportResponseDto(report).data, status=code)


@method_decorator(never_cache, name="dispatch")
class ReportDownloadView(APIView):
    @extend_schema(
        operation_id="reports_download",
        tags=["Reports"],
        summary="Download an existing report as PDF",
        description="Streams the stored snapshot as application/pdf. Another user's report is 404.",
        responses={
            (200, "application/pdf"): OpenApiTypes.BINARY,
            403: ApiErrorResponseDto,
            404: ApiErrorResponseDto,
            503: ApiErrorResponseDto,
        },
    )
    def get(self, request, report_id):
        report = get_object_or_404(Report, pk=report_id, owner=request.user)
        try:
            return pdf_response(report, render_pdf(report))
        except ReportFailed as exc:
            raise ReportApiError() from exc
