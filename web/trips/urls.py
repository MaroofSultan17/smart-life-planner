from django.urls import path

from trips.views import trip_list, trip_new

app_name = "trips"
urlpatterns = [path("", trip_list, name="trip_list"), path("new/", trip_new, name="trip_new")]
