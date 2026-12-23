"""Views for fixture listings and match detail pages."""

from collections import defaultdict

from django.db.models import Q
from django.shortcuts import get_object_or_404, render

from core.models.competition import Competition
from core.models.match import Match
from core.models.player_match import PlayerMatch
from core.models.shots import Shot
from core.models.team import Team


VALID_FIXTURE_TABS = {"all", "live", "postponed", "finished"}

ON_TARGET_OUTCOMES = {Shot.Outcome.GOAL, Shot.Outcome.SAVED}


def _team_stat(match, team):
    return next((stat for stat in match.team_stats.all() if stat.team_id == team.id), None)


def _format_minute(minute, second=0):
    if not minute and second:
        return "0'"
    return f"{minute}'"


def _period_meta(period):
    mapping = {
        1: {"label": "1ST HALF", "phase": "Regular Time"},
        2: {"label": "2ND HALF", "phase": "Regular Time"},
        3: {"label": "ET 1", "phase": "Extra Time"},
        4: {"label": "ET 2", "phase": "Extra Time"},
        5: {"label": "PEN", "phase": "Penalty Shootout"},
    }
    return mapping.get(period or 1, {"label": f"P{period or 1}", "phase": "Match Event"})


def _appearance_note(appearance):
    position = appearance.player.position or "Posisi belum diisi"
    minute_on = appearance.minute_on or 0
    minute_off = appearance.minute_off or 0

    if appearance.is_starter:
        if minute_off >= 120:
            status = "Starter • main sampai extra time selesai"
        elif minute_off >= 90:
            status = "Starter • main penuh"
        elif minute_off > 0:
            status = f"Starter • diganti menit {minute_off}'"
        else:
            status = "Starter"
    else:
        if minute_off >= 120:
            status = f"Masuk menit {minute_on}' • bertahan sampai akhir extra time"
        elif minute_off >= 90:
            status = f"Masuk menit {minute_on}' • menutup laga"
        elif minute_off > minute_on:
            status = f"Masuk menit {minute_on}' • keluar menit {minute_off}'"
        else:
            status = f"Masuk menit {minute_on}'"

    return {
        "player": appearance.player,
        "position_label": position,
        "status_label": status,
    }


def _percentage(part, total):
    if not total:
        return 0
    return round((part / total) * 100, 1)


def _stat_value(row, side):
    value = row.get(side, 0)
    if isinstance(value, float):
        return round(value, 2)
    return value


def _comparison_rows(home_stats, away_stats, home_shots, away_shots, home_lineup, away_lineup):
    rows = [
        {"label": "Goals", "home": (home_stats.goals if home_stats else 0) or 0, "away": (away_stats.goals if away_stats else 0) or 0},
        {"label": "xG", "home": (home_stats.xg if home_stats else 0) or 0, "away": (away_stats.xg if away_stats else 0) or 0},
        {"label": "Shots", "home": home_shots, "away": away_shots},
        {
            "label": "Shots on Target",
            "home": (home_stats.shots_on_target if home_stats else 0) or 0,
            "away": (away_stats.shots_on_target if away_stats else 0) or 0,
        },
        {"label": "Players Used", "home": home_lineup, "away": away_lineup},
    ]
    for row in rows:
        home_value = _stat_value(row, "home")
        away_value = _stat_value(row, "away")
        total = home_value + away_value
        if total:
            row["home_pct"] = round((home_value / total) * 100, 1)
            row["away_pct"] = round((away_value / total) * 100, 1)
        else:
            row["home_pct"] = 50
            row["away_pct"] = 50
    return rows


def _build_team_shot_summary(team, team_stats, team_shots, lineup_count):
    shots_list = list(team_shots)
    shot_count = len(shots_list) or ((team_stats.shots if team_stats else 0) or 0)
    on_target = len([s for s in shots_list if s.outcome in ON_TARGET_OUTCOMES])
    if not on_target:
        on_target = (team_stats.shots_on_target if team_stats else 0) or 0
    xg_total = round(sum(float(s.xg or 0) for s in shots_list), 2) if shots_list else round((team_stats.xg if team_stats else 0) or 0, 2)
    goals = len([s for s in shots_list if s.outcome == Shot.Outcome.GOAL])
    if not goals:
        goals = (team_stats.goals if team_stats else 0) or 0
    big_chances = len([s for s in shots_list if s.is_big_chance])
    under_pressure = len([s for s in shots_list if s.under_pressure])
    avg_distance = round(sum(float(s.shot_distance or 0) for s in shots_list) / len(shots_list), 1) if shots_list else 0
    open_play_shots = len([s for s in shots_list if s.play_pattern == Shot.PlayPattern.OPEN_PLAY])
    set_piece_shots = len([s for s in shots_list if s.play_pattern and s.play_pattern != Shot.PlayPattern.OPEN_PLAY])
    team_shots = shots_list
    top_shooters = []
    shooter_map = defaultdict(lambda: {"shots": 0, "goals": 0, "xg": 0.0})
    for shot in team_shots:
        player_name = shot.player.name if shot.player else "Unknown"
        shooter_map[player_name]["shots"] += 1
        shooter_map[player_name]["goals"] += int(shot.outcome == Shot.Outcome.GOAL)
        shooter_map[player_name]["xg"] += float(shot.xg or 0)
    for player_name, stats in sorted(
        shooter_map.items(),
        key=lambda item: (item[1]["shots"], item[1]["xg"]),
        reverse=True,
    )[:3]:
        top_shooters.append(
            {
                "player": player_name,
                "shots": stats["shots"],
                "goals": stats["goals"],
                "xg": round(stats["xg"], 2),
            }
        )
    shot_log = [
        {
            "minute": _format_minute(shot.minute, shot.second),
            "player": shot.player.name if shot.player else "Unknown",
            "xg": round(float(shot.xg or 0), 2),
            "outcome": shot.get_outcome_display(),
            "is_goal": shot.outcome == Shot.Outcome.GOAL,
        }
        for shot in sorted(team_shots, key=lambda s: (-(float(s.xg or 0)), s.minute or 0, s.second or 0))[:5]
    ]

    return {
        "team": team,
        "goals": goals,
        "xg": xg_total,
        "shots": shot_count,
        "shots_on_target": on_target,
        "lineup_count": lineup_count,
        "big_chances": big_chances,
        "under_pressure": under_pressure,
        "avg_distance": avg_distance,
        "open_play_shots": open_play_shots,
        "set_piece_shots": set_piece_shots,
        "shot_accuracy": _percentage(on_target, shot_count),
        "conversion": _percentage(goals, shot_count),
        "top_shooters": top_shooters,
        "shot_log": shot_log,
        "best_chance": shot_log[0] if shot_log else None,
    }


def _build_match_timeline(home_team, away_team, shots, lineup_rows):
    events = []
    lineups_by_team = defaultdict(list)
    for appearance in lineup_rows:
        lineups_by_team[appearance.team_id].append(appearance)

    for shot in shots:
        if shot.outcome == Shot.Outcome.GOAL or shot.is_big_chance:
            period_meta = _period_meta(shot.period)
            if shot.period == 5 or shot.shot_type == Shot.ShotType.PENALTY:
                badge = "PENALTY SCORED" if shot.outcome == Shot.Outcome.GOAL else "PENALTY MISSED"
            else:
                badge = "GOAL" if shot.outcome == Shot.Outcome.GOAL else "BIG CHANCE"

            if badge == "GOAL":
                title = f"{shot.player.name if shot.player else 'Unknown'} mencetak gol"
            elif badge.startswith("PENALTY"):
                title = f"{shot.player.name if shot.player else 'Unknown'} mengambil penalti"
            else:
                title = f"Peluang besar untuk {shot.player.name if shot.player else 'Unknown'}"

            events.append(
                {
                    "sort_key": (shot.period, shot.minute, shot.second, 0),
                    "minute": _format_minute(shot.minute, shot.second),
                    "team": shot.team,
                    "is_home": shot.team_id == home_team.id,
                    "badge": badge,
                    "period_label": period_meta["label"],
                    "phase": period_meta["phase"],
                    "title": title,
                    "detail": f"{shot.get_outcome_display()} dengan xG {round(shot.xg, 2)}",
                }
            )

    for appearance in lineup_rows:
        if not appearance.is_starter and appearance.minute_on > 0:
            period = 1
            if appearance.minute_on > 120:
                period = 5
            elif appearance.minute_on > 105:
                period = 4
            elif appearance.minute_on > 90:
                period = 3
            elif appearance.minute_on > 45:
                period = 2
            period_meta = _period_meta(period)
            player_off = next(
                (
                    row.player.name
                    for row in lineups_by_team.get(appearance.team_id, [])
                    if row.player_id != appearance.player_id and row.minute_off == appearance.minute_on
                ),
                None,
            )
            if player_off:
                title = f"{appearance.player.name} masuk menggantikan {player_off}"
            else:
                title = f"{appearance.player.name} masuk sebagai pengganti"
            events.append(
                {
                    "sort_key": (period, appearance.minute_on, 0, 1),
                    "minute": _format_minute(appearance.minute_on),
                    "team": appearance.team,
                    "is_home": appearance.team_id == home_team.id,
                    "badge": "SUB",
                    "period_label": period_meta["label"],
                    "phase": period_meta["phase"],
                    "title": title,
                    "detail": (
                        "Pergantian terjadi di extra time"
                        if period in [3, 4]
                        else "Pergantian pemain"
                    ),
                }
            )

    return sorted(events, key=lambda event: event["sort_key"])


def _build_match_item(match):
    """Build the fixture/result payload consumed by listing templates.

    The helper extracts goal totals from prefetched team statistics and exposes
    a ``has_score`` flag so templates know whether to render the scoreline.
    """
    home_goals = 0
    away_goals = 0
    for stat in match.team_stats.all():
        if stat.team_id == match.home_team_id:
            home_goals = stat.goals
        elif stat.team_id == match.away_team_id:
            away_goals = stat.goals

    return {
        "match": match,
        "home_goals": home_goals,
        "away_goals": away_goals,
        "has_score": match.status in ["finished", "live"],
    }


def fixture_and_results(request):
    """Render the fixture and results page with status-based filtering.

    The page combines upcoming fixtures, recently finished matches, and any
    additional statuses such as live or postponed. A ``tab`` query parameter is
    normalized against ``VALID_FIXTURE_TABS`` to control which sections are
    visible. Optional search/filter params (q, team, competition) narrow the
    match list while preserving the selected tab.
    """
    active_tab = request.GET.get("tab", "all").lower()
    if active_tab not in VALID_FIXTURE_TABS:
        active_tab = "all"

    query = (request.GET.get("q") or "").strip()
    team_id = (request.GET.get("team") or "").strip()
    competition_id = (request.GET.get("competition") or "").strip()

    match_qs = (
        Match.objects.select_related("season__competition", "home_team", "away_team")
        .prefetch_related("team_stats")
    )

    if query:
        match_qs = match_qs.filter(
            Q(home_team__name__icontains=query)
            | Q(away_team__name__icontains=query)
            | Q(season__competition__name__icontains=query)
            | Q(stadium__name__icontains=query)
        )
    if team_id:
        match_qs = match_qs.filter(Q(home_team_id=team_id) | Q(away_team_id=team_id))
    if competition_id:
        match_qs = match_qs.filter(season__competition_id=competition_id)

    upcoming_matches = match_qs.filter(status="scheduled").order_by("match_date")
    recent_finished = match_qs.filter(status="finished").order_by("-match_date")[:10]

    upcoming_items = [_build_match_item(match) for match in upcoming_matches]
    recent_results = [_build_match_item(match) for match in recent_finished]

    other_status_matches = match_qs.exclude(status__in=["scheduled", "finished"]).order_by("-match_date")

    grouped_statuses = {}
    for match in other_status_matches:
        grouped_statuses.setdefault(match.status, []).append(_build_match_item(match))

    preferred_order = ["live", "postponed", "paused", "cancelled"]
    ordered_statuses = [
        status for status in preferred_order if status in grouped_statuses
    ] + sorted(
        status for status in grouped_statuses if status not in preferred_order
    )

    status_sections = [
        {
            "status": status,
            "title": status.replace("_", " ").title(),
            "badge": status.upper(),
            "items": grouped_statuses[status],
            "empty_message": f"No {status.replace('_', ' ')} fixtures available.",
        }
        for status in ordered_statuses
    ]
    other_status_count = sum(len(section["items"]) for section in status_sections)

    upcoming_section = {
        "status": "scheduled",
        "title": "Fixture List",
        "badge": "UPCOMING",
        "items": upcoming_items,
        "empty_message": "No scheduled fixtures available.",
    }
    finished_section = {
        "status": "finished",
        "title": "Latest Results",
        "badge": "FINISHED",
        "items": recent_results,
        "empty_message": "No finished results available.",
    }

    all_sections = [upcoming_section, finished_section, *status_sections]

    if active_tab == "all":
        visible_sections = all_sections
    elif active_tab == "finished":
        visible_sections = [finished_section]
    else:
        target_status = active_tab
        matching_section = next(
            (section for section in status_sections if section["status"] == target_status),
            None,
        )
        if matching_section is None:
            matching_section = {
                "status": target_status,
                "title": target_status.replace("_", " ").title(),
                "badge": target_status.upper(),
                "items": [],
                "empty_message": f"No {target_status.replace('_', ' ')} fixtures available.",
            }
        visible_sections = [matching_section]

    def _tab_url(tab_key):
        params = request.GET.copy()
        params["tab"] = tab_key
        return f"{request.path}?{params.urlencode()}"

    filter_tabs = [
        {"key": "all", "label": "All", "url": _tab_url("all")},
        {"key": "live", "label": "Live", "url": _tab_url("live")},
        {"key": "postponed", "label": "Postponed", "url": _tab_url("postponed")},
        {"key": "finished", "label": "Finished", "url": _tab_url("finished")},
    ]

    teams = Team.objects.order_by("name")
    competitions = Competition.objects.order_by("name")

    return render(
        request,
        "futball/match/fixture.html",
        {
            "upcoming_matches": upcoming_items,
            "recent_results": recent_results,
            "status_sections": status_sections,
            "other_status_count": other_status_count,
            "filter_tabs": filter_tabs,
            "active_tab": active_tab,
            "visible_sections": visible_sections,
            "teams": teams,
            "competitions": competitions,
            "selected_query": query,
            "selected_team": team_id,
            "selected_competition": competition_id,
            "result_count": len(upcoming_items) + len(recent_results) + other_status_count,
        },
    )


def _build_substitution_rows(match, lineup_rows):
    rows = []
    by_team = defaultdict(list)
    for appearance in lineup_rows:
        by_team[appearance.team_id].append(appearance)
    for appearance in lineup_rows:
        if appearance.is_starter or not appearance.minute_on:
            continue
        player_off = next((row.player.name for row in by_team.get(appearance.team_id, []) if row.player_id != appearance.player_id and row.minute_off == appearance.minute_on), None)
        rows.append({
            "minute": appearance.minute_on,
            "minute_label": _format_minute(appearance.minute_on),
            "team_id": appearance.team_id,
            "team_name": appearance.team.name,
            "is_home": appearance.team_id == match.home_team_id,
            "player_in": appearance.player.name,
            "player_out": player_off or "Unknown",
        })
    return sorted(rows, key=lambda row: (row["minute"], row["team_name"], row["player_in"]))


def _serialize_match_shots(shots):
    payload = []
    for shot in shots:
        x, y = shot.x, shot.y
        if x is None or y is None:
            continue
        try:
            x, y = float(x), float(y)
        except (TypeError, ValueError):
            continue
        if not (0 <= x <= 120 and 0 <= y <= 80):
            continue
        payload.append({
            "x": round(x, 2), "y": round(y, 2), "xg": round(float(shot.xg or 0.0), 4),
            "outcome": shot.outcome or "", "is_goal": bool(shot.outcome == Shot.Outcome.GOAL or shot.is_goal),
            "team_id": shot.team_id, "team": shot.team.name if shot.team_id else "",
            "player": shot.player.name if shot.player_id else "Unknown", "minute": shot.minute,
            "body_part": shot.get_body_part_display() if shot.body_part else "",
            "is_big_chance": bool(shot.is_big_chance),
        })
    return payload



def match_detail(request, match_id):
    """Render a single match detail page."""
    qs = Match.objects.select_related("season__competition", "home_team", "away_team").prefetch_related("team_stats")
    match = None
    raw = str(match_id).strip()
    if raw.lower() in {"none", "null", ""}:
        from django.http import Http404
        raise Http404("Match not found")
    try:
        ext = int(raw)
    except (ValueError, TypeError):
        from django.http import Http404
        raise Http404("Match not found")
    match = qs.filter(external_id=ext).first()
    if match is None:
        match = get_object_or_404(qs, pk=ext)

    home_stats = _team_stat(match, match.home_team)
    away_stats = _team_stat(match, match.away_team)

    lineup_rows = list(PlayerMatch.objects.filter(match=match).select_related("player", "team").order_by("team__name", "-is_starter", "minute_on", "player__name"))
    home_starters = [row for row in lineup_rows if row.team_id == match.home_team_id and row.is_starter]
    away_starters = [row for row in lineup_rows if row.team_id == match.away_team_id and row.is_starter]
    home_bench = [row for row in lineup_rows if row.team_id == match.home_team_id and not row.is_starter]
    away_bench = [row for row in lineup_rows if row.team_id == match.away_team_id and not row.is_starter]
    home_starter_cards = [_appearance_note(item) for item in home_starters]
    away_starter_cards = [_appearance_note(item) for item in away_starters]
    home_bench_cards = [_appearance_note(item) for item in home_bench]
    away_bench_cards = [_appearance_note(item) for item in away_bench]

    shots = list(Shot.objects.filter(match=match).select_related("player", "assist_player", "team").order_by("period", "minute", "second", "id"))
    home_team_shots = [shot for shot in shots if shot.team_id == match.home_team_id]
    away_team_shots = [shot for shot in shots if shot.team_id == match.away_team_id]
    home_goals = [shot for shot in home_team_shots if shot.outcome == Shot.Outcome.GOAL and shot.period in [1, 2]]
    away_goals = [shot for shot in away_team_shots if shot.outcome == Shot.Outcome.GOAL and shot.period in [1, 2]]

    home_shots = (home_stats.shots if home_stats else 0) or len(home_team_shots)
    away_shots = (away_stats.shots if away_stats else 0) or len(away_team_shots)
    home_sot = (home_stats.shots_on_target if home_stats else 0) or len([s for s in home_team_shots if s.outcome in ON_TARGET_OUTCOMES])
    away_sot = (away_stats.shots_on_target if away_stats else 0) or len([s for s in away_team_shots if s.outcome in ON_TARGET_OUTCOMES])
    home_goal_count = (home_stats.goals if home_stats else 0) or len([s for s in home_team_shots if s.outcome == Shot.Outcome.GOAL])
    away_goal_count = (away_stats.goals if away_stats else 0) or len([s for s in away_team_shots if s.outcome == Shot.Outcome.GOAL])
    home_xg = (home_stats.xg if home_stats else 0) or round(sum(float(s.xg or 0) for s in home_team_shots), 4)
    away_xg = (away_stats.xg if away_stats else 0) or round(sum(float(s.xg or 0) for s in away_team_shots), 4)

    home_lineup_count = len(home_starters) + len(home_bench)
    away_lineup_count = len(away_starters) + len(away_bench)
    comparison_rows = _comparison_rows(home_stats, away_stats, home_shots, away_shots, home_lineup_count, away_lineup_count)
    more_stats = [
        {"label": "Shot Accuracy", "home": f"{_percentage(home_sot, home_shots)}%", "away": f"{_percentage(away_sot, away_shots)}%"},
        {"label": "Goal Conversion", "home": f"{_percentage(home_goal_count, home_shots)}%", "away": f"{_percentage(away_goal_count, away_shots)}%"},
        {"label": "xG per Shot", "home": round(float(home_xg) / home_shots, 2) if home_shots else 0, "away": round(float(away_xg) / away_shots, 2) if away_shots else 0},
        {"label": "Players Used", "home": home_lineup_count, "away": away_lineup_count},
    ]
    timeline_events = _build_match_timeline(match.home_team, match.away_team, shots, lineup_rows)
    substitution_rows = _build_substitution_rows(match, lineup_rows)
    home_summary = _build_team_shot_summary(match.home_team, home_stats, list(home_team_shots), home_lineup_count)
    away_summary = _build_team_shot_summary(match.away_team, away_stats, list(away_team_shots), away_lineup_count)
    home_xg_val = round(float(home_xg or home_summary["xg"] or 0), 2)
    away_xg_val = round(float(away_xg or away_summary["xg"] or 0), 2)
    home_summary["xg"] = home_xg_val
    away_summary["xg"] = away_xg_val
    shot_map_data = {"home_team": {"id": match.home_team_id, "name": match.home_team.name}, "away_team": {"id": match.away_team_id, "name": match.away_team.name}, "shots": _serialize_match_shots(shots)}
    xg_comparison = {
        "home": {"name": match.home_team.name, "xg": home_xg_val, "goals": int(home_goal_count or 0), "shots": int(home_shots or 0), "on_target": int(home_sot or 0)},
        "away": {"name": match.away_team.name, "xg": away_xg_val, "goals": int(away_goal_count or 0), "shots": int(away_shots or 0), "on_target": int(away_sot or 0)},
    }
    headline_metrics = [
        {"label": "Total Shots", "value": home_summary["shots"] + away_summary["shots"]},
        {"label": "Total xG", "value": round(home_summary["xg"] + away_summary["xg"], 2)},
        {"label": "Big Chances", "value": home_summary["big_chances"] + away_summary["big_chances"]},
        {"label": "Timeline Events", "value": len(timeline_events)},
    ]
    match_info_rows = [
        {"label": "Match ID", "value": match.external_id or match.pk},
        {"label": "Status", "value": match.status.replace("_", " ").title()},
        {"label": "Competition", "value": match.season.competition.name},
        {"label": "Season", "value": match.season.name},
        {"label": "Kickoff", "value": match.match_date.strftime("%d %b %Y • %H:%M")},
        {"label": "Lineups", "value": f"{home_lineup_count + away_lineup_count} players logged"},
    ]

    return render(request, "futball/match/match_detail.html", {
        "match": match, "home_stats": home_stats, "away_stats": away_stats,
        "home_starters": home_starters, "away_starters": away_starters, "home_bench": home_bench, "away_bench": away_bench,
        "home_starter_cards": home_starter_cards, "away_starter_cards": away_starter_cards, "home_bench_cards": home_bench_cards, "away_bench_cards": away_bench_cards,
        "home_goals": home_goals, "away_goals": away_goals,
        "home_summary": home_summary, "away_summary": away_summary,
        "comparison_rows": comparison_rows, "more_stats": more_stats,
        "headline_metrics": headline_metrics, "match_info_rows": match_info_rows,
        "timeline_events": timeline_events, "substitution_rows": substitution_rows,
        "shot_map_data": shot_map_data, "xg_comparison": xg_comparison,
    })

