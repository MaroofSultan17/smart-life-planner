from django.urls import path

from trips.api_views import DestinationListView, TripEstimateView

app_name = "api_v1"
urlpatterns = [
    path("destinations/", DestinationListView.as_view(), name="destination-list"),
    path("trip-estimates/", TripEstimateView.as_view(), name="trip-estimate"),
]
