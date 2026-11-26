from django.urls import path

from trips.views import trip_create, trip_detail, trip_edit, trip_list, trip_new, trip_update

app_name = "trips"
urlpatterns = [
    path("", trip_list, name="trip_list"),
    path("new/", trip_new, name="trip_new"),
    path("save/", trip_create, name="trip_create"),
    path("<int:trip_id>/", trip_detail, name="trip_detail"),
    path("<int:trip_id>/edit/", trip_edit, name="trip_edit"),
    path("<int:trip_id>/save/", trip_update, name="trip_update"),
]
