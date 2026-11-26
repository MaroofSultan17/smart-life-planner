from django.urls import path

from reports.views import report_download, report_list, trip_generate, trip_preview

app_name = "reports"
urlpatterns = [
    path("", report_list, name="report_list"),
    path("trips/<int:trip_id>/", trip_preview, name="trip_preview"),
    path("trips/<int:trip_id>/generate/", trip_generate, name="trip_generate"),
    path("<uuid:report_id>/download/", report_download, name="report_download"),
]
