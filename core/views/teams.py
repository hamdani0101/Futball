"""Team-related views for the futball app."""

from django.db.models import Count, Q
from django.shortcuts import render

from core.models.team import Team


def team_list(request):
    """Render the team index page with search and filters."""
    teams = (
        Team.objects.select_related("home_stadium")
        .annotate(player_count=Count("player", distinct=True))
        .order_by("name")
    )

    query = (request.GET.get("q") or "").strip()
    country = (request.GET.get("country") or "").strip()

    if query:
        teams = teams.filter(
            Q(name__icontains=query)
            | Q(country__icontains=query)
            | Q(home_stadium__name__icontains=query)
        )
    if country:
        teams = teams.filter(country__iexact=country)

    countries = (
        Team.objects.exclude(country="")
        .exclude(country__isnull=True)
        .values_list("country", flat=True)
        .distinct()
        .order_by("country")
    )

    return render(
        request,
        "futball/team/team_list.html",
        {
            "teams": teams,
            "countries": countries,
            "selected_query": query,
            "selected_country": country,
            "result_count": teams.count(),
        },
    )
