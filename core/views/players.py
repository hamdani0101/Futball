"""Player-related views for the futball app."""

from django.db.models import Q
from django.shortcuts import get_object_or_404, render

from core.models.player import Player
from core.models.player_match import PlayerMatch
from core.models.team import Team
from analytics.services.player_metrics import (
    get_player_match_stats,
    get_player_profile_stats,
)


def player_list(request):
    """Render the player index page with search and filters."""
    players = Player.objects.select_related("team_now").order_by("name")

    query = (request.GET.get("q") or "").strip()
    team_id = (request.GET.get("team") or "").strip()
    position = (request.GET.get("position") or "").strip()

    if query:
        players = players.filter(
            Q(name__icontains=query)
            | Q(team_now__name__icontains=query)
            | Q(country__icontains=query)
        )
    if team_id:
        players = players.filter(team_now_id=team_id)
    if position:
        players = players.filter(position__iexact=position)

    teams = Team.objects.order_by("name")
    positions = (
        Player.objects.exclude(position="")
        .exclude(position__isnull=True)
        .values_list("position", flat=True)
        .distinct()
        .order_by("position")
    )

    return render(
        request,
        "futball/player/player_list.html",
        {
            "players": players,
            "teams": teams,
            "positions": positions,
            "selected_query": query,
            "selected_team": team_id,
            "selected_position": position,
            "result_count": players.count(),
        },
    )


def player_profile(request, player_id):
    """Render a player profile page with summary stats."""
    player = get_object_or_404(
        Player.objects.select_related("team_now"),
        pk=player_id,
    )
    profile_stats = get_player_profile_stats(player)
    recent_matches = get_player_match_stats(player, limit=5)

    return render(
        request,
        "futball/player/player_profile.html",
        {
            "player": player,
            "profile_stats": profile_stats,
            "recent_matches": recent_matches,
        },
    )


def player_stats(request, player_id):
    """Render detailed player match-by-match statistics."""
    player = get_object_or_404(
        Player.objects.select_related("team_now"),
        pk=player_id,
    )
    profile_stats = get_player_profile_stats(player)
    total_matches = PlayerMatch.objects.filter(player=player).count()
    match_stats = get_player_match_stats(player, limit=total_matches)

    return render(
        request,
        "futball/player/player_stats.html",
        {
            "player": player,
            "profile_stats": profile_stats,
            "match_stats": match_stats,
        },
    )
