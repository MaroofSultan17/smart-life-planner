from django.http import JsonResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_GET, require_safe


@require_safe
def health(request):
    return JsonResponse({"status": "ok"})


@require_GET
def home(request):
    return redirect("trips:trip_list" if request.user.is_authenticated else "accounts:login")
