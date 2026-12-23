"""Views for expected-goals maps and shot visualization pages."""

import json

from django.db.models import Count
from django.shortcuts import render

from core.models.match import Match
from core.models.shots import Shot
from core.models.team import Team
from analytics.services.xg.xg import build_xg_table
from core.views.selection import get_competition_season_selection


def xg_map_view(request):
    selection = get_competition_season_selection(request)
    competition = selection["selected_competition"]
    season = selection["selected_season"]

    xg_table = build_xg_table(season) if season else {}

    team_rows = []
    for stats in xg_table.values():
        matches = stats.get("matches", 0) or 0
        if matches <= 0:
            continue
        xgf = float(stats.get("xgf", 0.0) or 0.0)
        xga = float(stats.get("xga", 0.0) or 0.0)
        gf = int(stats.get("gf", 0) or 0)
        ga = int(stats.get("ga", 0) or 0)
        team_rows.append(
            {
                "team": stats["team_name"],
                "logo": stats.get("logo"),
                "matches": matches,
                "xgf": round(xgf, 2),
                "xga": round(xga, 2),
                "xgf_per_match": round(xgf / matches, 2),
                "xga_per_match": round(xga / matches, 2),
                "goals_for": gf,
                "goals_against": ga,
                "xg_diff": round((xgf - xga) / matches, 2),
                "goals_minus_xg": round((gf - xgf) / matches, 2),
            }
        )

    teams = [row["team"] for row in team_rows]
    xgf = [row["xgf_per_match"] for row in team_rows]
    xga = [row["xga_per_match"] for row in team_rows]
    avg_xgf = round(sum(xgf) / len(xgf), 2) if xgf else 0
    avg_xga = round(sum(xga) / len(xga), 2) if xga else 0
    top_attack = max(team_rows, key=lambda r: r["xgf_per_match"], default=None)
    best_defence = min(team_rows, key=lambda r: r["xga_per_match"], default=None)
    sorted_rows = sorted(team_rows, key=lambda r: (r["xg_diff"], r["xgf_per_match"]), reverse=True)

    return render(
        request,
        "futball/stats/xg_map.html",
        {
            "competitions": selection["competitions"],
            "seasons": selection["seasons"],
            "season_json_data": selection["season_json_data"],
            "selected_competition": competition,
            "selected_season": season,
            "teams": teams,
            "xgf": xgf,
            "xga": xga,
            "team_rows": sorted_rows,
            "avg_xgf": avg_xgf,
            "avg_xga": avg_xga,
            "top_attack": top_attack,
            "best_defence": best_defence,
        },
    )


def xg_pitch_map_view(request):
    selection = get_competition_season_selection(request)
    seasons_all = selection["seasons_all"]
    seasons = selection["seasons"]
    team_id = request.GET.get("team")
    selected_competition = selection["selected_competition"]
    season_id = request.GET.get("season")

    if season_id:
        season = seasons.filter(id=season_id).first()
    else:
        season = (
            seasons.annotate(shot_count=Count("match__shots"))
            .order_by("-shot_count", "-id")
            .first()
        )

    matches = season.match_set.all() if season else Match.objects.none()

    shots_qs = Shot.objects.filter(match__in=matches).select_related("team", "player", "match")

    teams_for_season = (
        Team.objects.filter(shots__match__in=matches)
        .distinct()
        .order_by("name")
    )

    teams_by_season = {}
    for s in seasons_all:
        season_teams = (
            Team.objects.filter(shots__match__season=s)
            .distinct()
            .order_by("name")
            .values("id", "name")
        )
        teams_by_season[str(s.id)] = list(season_teams)

    selected_team = None
    if team_id:
        shots_qs = shots_qs.filter(team_id=team_id)
        selected_team = teams_for_season.filter(id=team_id).first()

    shot_rows = []
    total_xg = 0.0
    goals = 0
    on_target = 0
    for shot in shots_qs.order_by("match_id", "minute", "second", "id"):
        x = float(shot.x) if shot.x is not None else None
        y = float(shot.y) if shot.y is not None else None
        if x is None or y is None or not (0 <= x <= 120 and 0 <= y <= 80):
            continue
        xg = round(float(shot.xg or 0.0), 4)
        outcome = shot.outcome or ""
        is_goal = outcome == "goal" or bool(shot.is_goal)
        total_xg += xg
        goals += 1 if is_goal else 0
        on_target += 1 if outcome in {"goal", "saved"} else 0
        shot_rows.append(
            {
                "x": round(x, 2),
                "y": round(y, 2),
                "xg": xg,
                "outcome": outcome,
                "is_goal": is_goal,
                "team": shot.team.name if shot.team_id else "",
                "player": shot.player.name if shot.player_id else "Unknown",
                "minute": shot.minute,
                "second": shot.second,
                "body_part": shot.get_body_part_display() if shot.body_part else "",
                "shot_type": shot.get_shot_type_display() if shot.shot_type else "",
                "is_big_chance": bool(shot.is_big_chance),
            }
        )

    return render(
        request,
        "futball/stats/xg_pitch_map.html",
        {
            "competitions": selection["competitions"],
            "seasons": seasons,
            "teams": teams_for_season,
            "season_json_data": selection["season_json_data"],
            "teams_by_season": json.dumps(teams_by_season),
            "selected_competition": selected_competition,
            "selected_season": season,
            "shots_json": json.dumps(shot_rows),
            "selected_team": selected_team,
            "total_shots": len(shot_rows),
            "total_xg": round(total_xg, 2),
            "total_goals": goals,
            "shots_on_target": on_target,
        },
    )
