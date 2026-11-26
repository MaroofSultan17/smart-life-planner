from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_safe


@require_safe
def health(request):
    return JsonResponse({"status": "ok"})


@require_GET
def home(request):
    return redirect("trips:trip_list" if request.user.is_authenticated else "accounts:login")


@login_required
@require_GET
@never_cache
def trip_list(request):
    return render(request, "trips/list.html")
