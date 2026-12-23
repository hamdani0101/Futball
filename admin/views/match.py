from django.core.paginator import Paginator
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from admin.views.auth import admin_required

from core.models import Match, Team

from admin.forms import MatchForm

@admin_required
def match_list(request):
    page = request.GET.get("page", 1)
    per_page = 20
    matches = Match.objects.select_related("home_team", "away_team", "season__competition").order_by("-match_date")

    query = (request.GET.get("q") or "").strip()
    team_id = (request.GET.get("team") or "").strip()
    status = (request.GET.get("status") or "").strip()

    if query:
        matches = matches.filter(
            Q(home_team__name__icontains=query)
            | Q(away_team__name__icontains=query)
            | Q(season__competition__name__icontains=query)
            | Q(stadium__name__icontains=query)
        )
    if team_id:
        matches = matches.filter(Q(home_team_id=team_id) | Q(away_team_id=team_id))
    if status:
        matches = matches.filter(status=status)

    paginator = Paginator(matches, per_page)
    page_obj = paginator.get_page(page)

    params = request.GET.copy()
    params.pop("page", None)
    querystring = params.urlencode()

    context = {
        "matches": page_obj,
        "teams": Team.objects.order_by("name"),
        "statuses": Match.Status.choices,
        "selected_query": query,
        "selected_team": team_id,
        "selected_status": status,
        "querystring": querystring,
    }
    return render(request, "admin/match_list.html", context)


@admin_required
def match_create(request):
    form = MatchForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Match created successfully.")
        return redirect("admin-match-list")
    return render(
        request,
        "admin/form.html",
        {"form": form, "title": "Add Match", "submit_label": "Save Match"},
    )


@admin_required
def match_update(request, pk):
    match = get_object_or_404(Match, pk=pk)
    form = MatchForm(request.POST or None, instance=match)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Match updated successfully.")
        return redirect("admin-match-list")
    return render(
        request,
        "admin/form.html",
        {"form": form, "title": "Edit Match", "submit_label": "Update Match"},
    )


@admin_required
def match_delete(request, pk):
    match = get_object_or_404(Match, pk=pk)
    if request.method == "POST":
        match.delete()
        messages.success(request, "Match deleted successfully.")
        return redirect("admin-match-list")
    return render(
        request,
        "admin/confirm_delete.html",
        {"object": match, "title": "Delete Match", "cancel_url": "admin-match-list"},
    )
