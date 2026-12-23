"""Service functions for expected-goals and shot-map calculations."""

from collections import defaultdict

from django.db.models import Count, F, Q, Sum, Value
from django.db.models.functions import Coalesce

from core.models.match import Match

# Build xG table (Indonesian: Bangun tabel xG)
def build_xg_table(season):
    # If no season, return empty table (Indonesian: Jika tidak ada musim, kembalikan tabel kosong)
    if not season:
        return {}

    # Initialize table (Indonesian: Inisialisasi tabel)
    table = defaultdict(lambda: {
        "team_id": None,
        "team_name": "",
        "logo": None,
        "matches": 0,
        "gf": 0,
        "ga": 0,
        "xgf": 0.0,
        "xga": 0.0,
        "shots_for": 0,
        "shots_against": 0,
    })

    # Get finished matches (Indonesian: Dapatkan pertandingan yang selesai)
    matches = (
        Match.objects
        .filter(season=season, status__in=["finished", "FT"])
        .annotate(
            home_goals=Count(
                "shots",
                filter=Q(shots__team=F("home_team")) & (Q(shots__outcome="goal") | Q(shots__is_goal=True)),
                distinct=True,
            ),
            away_goals=Count(
                "shots",
                filter=Q(shots__team=F("away_team")) & (Q(shots__outcome="goal") | Q(shots__is_goal=True)),
                distinct=True,
            ),
            home_shots=Count("shots", filter=Q(shots__team=F("home_team")), distinct=True),
            away_shots=Count("shots", filter=Q(shots__team=F("away_team")), distinct=True),
            home_xg=Coalesce(Sum("shots__xg", filter=Q(shots__team=F("home_team"))), Value(0.0)),
            away_xg=Coalesce(Sum("shots__xg", filter=Q(shots__team=F("away_team"))), Value(0.0)),
        )
        .select_related("home_team", "away_team")
    )

    # Process matches (Indonesian: Proses pertandingan)
    for m in matches:
        home = m.home_team
        away = m.away_team

        hg = m.home_goals or 0
        ag = m.away_goals or 0
        hxg = float(m.home_xg or 0.0)
        axg = float(m.away_xg or 0.0)
        hs = m.home_shots or 0
        as_ = m.away_shots or 0

        for team, gf, ga, xgf, xga, sf, sa in [
            (home, hg, ag, hxg, axg, hs, as_),
            (away, ag, hg, axg, hxg, as_, hs),
        ]:
            t = table[team.id]
            t["team_id"] = team.id
            t["team_name"] = team.name
            t["logo"] = team.logo
            t["matches"] += 1
            t["gf"] += gf
            t["ga"] += ga
            t["xgf"] = round(float(t["xgf"]) + xgf, 4)
            t["xga"] = round(float(t["xga"]) + xga, 4)
            t["shots_for"] += sf
            t["shots_against"] += sa

    # Return table (Indonesian: Kembalikan tabel)
    return table
