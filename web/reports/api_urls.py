from django.urls import path

from reports.api_views import ReportDownloadView, ReportListView

app_name = "api_reports"
urlpatterns = [
    path("reports/", ReportListView.as_view(), name="report-list"),
    path(
        "reports/<uuid:report_id>/download/", ReportDownloadView.as_view(), name="report-download"
    ),
]
