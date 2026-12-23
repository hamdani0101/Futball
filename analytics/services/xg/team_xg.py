"""Team xG aggregation for a single match."""

from django.db.models import Count, Q, Sum, Value
from django.db.models.functions import Coalesce

from core.models.match import Match
from core.models.team import Team


def calculate_team_xg_per_match(match_id):
    """Return team xG, shot count, and goals for the given match identifier.

    Returns both teams in home/away order. Missing/invalid match IDs return
    an empty list instead of raising.
    """
    try:
        match = Match.objects.select_related("home_team", "away_team").get(match_id=match_id)
    except Match.DoesNotExist:
        return []

    team_ids = [match.home_team_id, match.away_team_id]

    teams = (
        Team.objects.filter(id__in=team_ids)
        .annotate(
            xg=Coalesce(Sum("shots__xg", filter=Q(shots__match=match)), Value(0.0)),
            shots=Count("shots", filter=Q(shots__match=match), distinct=True),
            goals=Count(
                "shots",
                filter=Q(shots__match=match) & (Q(shots__is_goal=True) | Q(shots__outcome="goal")),
                distinct=True,
            ),
        )
        .values("id", "name", "xg", "shots", "goals")
    )

    team_map = {team["id"]: team for team in teams}
    defaults = {
        match.home_team_id: {"id": match.home_team_id, "name": match.home_team.name, "xg": 0.0, "shots": 0, "goals": 0},
        match.away_team_id: {"id": match.away_team_id, "name": match.away_team.name, "xg": 0.0, "shots": 0, "goals": 0},
    }

    results = []
    for team_id in team_ids:
        team = team_map.get(team_id, defaults[team_id])
        results.append(
            {
                "team_id": team["id"],
                "team_name": team["name"],
                "xg": round(float(team["xg"] or 0.0), 4),
                "shots": int(team["shots"] or 0),
                "goals": int(team["goals"] or 0),
            }
        )

    return results
