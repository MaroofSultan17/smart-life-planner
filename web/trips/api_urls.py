from django.urls import path

from trips.api_views import (
    DestinationListView,
    TripAlternativesView,
    TripDetailView,
    TripEstimateView,
    TripListView,
)

app_name = "api_v1"
urlpatterns = [
    path("destinations/", DestinationListView.as_view(), name="destination-list"),
    path("trip-estimates/", TripEstimateView.as_view(), name="trip-estimate"),
    path("trip-alternatives/", TripAlternativesView.as_view(), name="trip-alternatives"),
    path("trips/", TripListView.as_view(), name="trip-list"),
    path("trips/<int:trip_id>/", TripDetailView.as_view(), name="trip-detail"),
]
