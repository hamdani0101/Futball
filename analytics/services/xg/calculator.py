"""Expected-goals calculation from shot location and context.

Formula/model notes:
- The xG model itself is unchanged (logistic model over distance/angle/context).
- This module adds input validation/clamping and safer handling for missing
  or out-of-range coordinates so calculations remain consistent.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

from django.db.models import Sum


STATSBOMB_PITCH_LENGTH = 120.0
STATSBOMB_PITCH_WIDTH = 80.0
GOAL_CENTER_Y = STATSBOMB_PITCH_WIDTH / 2
GOAL_WIDTH = 8.0
PENALTY_XG = 0.76
BIG_CHANCE_XG_THRESHOLD = 0.30


def _clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


def _safe_coordinate(value, default: float, *, minimum: float, maximum: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = default
    if not math.isfinite(number):
        number = default
    return _clamp(number, minimum, maximum)


@dataclass(frozen=True)
class ShotFeatures:
    """Inputs used by the lightweight xG model."""

    x: float
    y: float
    body_part: str = ""
    shot_type: str = ""
    play_pattern: str = ""
    assist_type: str = ""
    under_pressure: bool = False


class XGCalculator:
    """Logistic-regression xG calculator with a swappable service interface."""

    def calculate_xg(self, shot) -> float:
        """Calculate xG from a shot-like object or ShotFeatures payload."""
        features = self._coerce_features(shot)
        return self._score(features)

    def _coerce_features(self, shot) -> ShotFeatures:
        if isinstance(shot, ShotFeatures):
            return ShotFeatures(
                x=_safe_coordinate(shot.x, 0.0, minimum=0.0, maximum=STATSBOMB_PITCH_LENGTH),
                y=_safe_coordinate(shot.y, GOAL_CENTER_Y, minimum=0.0, maximum=STATSBOMB_PITCH_WIDTH),
                body_part=shot.body_part or "",
                shot_type=shot.shot_type or "",
                play_pattern=shot.play_pattern or "",
                assist_type=shot.assist_type or "",
                under_pressure=bool(shot.under_pressure),
            )

        return ShotFeatures(
            x=_safe_coordinate(getattr(shot, "x", 0.0), 0.0, minimum=0.0, maximum=STATSBOMB_PITCH_LENGTH),
            y=_safe_coordinate(getattr(shot, "y", GOAL_CENTER_Y), GOAL_CENTER_Y, minimum=0.0, maximum=STATSBOMB_PITCH_WIDTH),
            body_part=getattr(shot, "body_part", "") or "",
            shot_type=getattr(shot, "shot_type", "") or "",
            play_pattern=getattr(shot, "play_pattern", "") or "",
            assist_type=getattr(shot, "assist_type", "") or "",
            under_pressure=bool(getattr(shot, "under_pressure", False)),
        )

    def _score(self, features: ShotFeatures) -> float:
        if _normalize(features.shot_type) == "penalty":
            return PENALTY_XG

        distance = calculate_shot_distance(features.x, features.y)
        angle = calculate_shot_angle(features.x, features.y)

        logit = -1.35
        logit += -0.09 * distance
        logit += 1.25 * angle

        body_part = _normalize(features.body_part)
        if body_part == "head":
            logit -= 0.35
        elif body_part and body_part not in {"right_foot", "left_foot"}:
            logit -= 0.2

        shot_type = _normalize(features.shot_type)
        if shot_type == "free_kick":
            logit -= 0.55

        play_pattern = _normalize(features.play_pattern)
        if play_pattern == "corner":
            logit -= 0.25

        assist_type = _normalize(features.assist_type)
        if assist_type == "through_ball":
            logit += 0.18
        elif assist_type == "cross":
            logit -= 0.12
        elif assist_type == "cutback":
            logit += 0.12

        if features.under_pressure:
            logit -= 0.25

        probability = 1 / (1 + math.exp(-logit))
        return round(max(0.01, min(0.99, probability)), 4)


def calculate_shot_distance(x: float, y: float) -> float:
    """Return distance from the shot location to the centre of the goal."""
    safe_x = _safe_coordinate(x, 0.0, minimum=0.0, maximum=STATSBOMB_PITCH_LENGTH)
    safe_y = _safe_coordinate(y, GOAL_CENTER_Y, minimum=0.0, maximum=STATSBOMB_PITCH_WIDTH)
    return math.hypot(STATSBOMB_PITCH_LENGTH - safe_x, GOAL_CENTER_Y - safe_y)


def calculate_shot_angle(x: float, y: float) -> float:
    """Return the visible goal angle in radians from a StatsBomb shot location."""
    safe_x = _safe_coordinate(x, 0.0, minimum=0.0, maximum=STATSBOMB_PITCH_LENGTH)
    safe_y = _safe_coordinate(y, GOAL_CENTER_Y, minimum=0.0, maximum=STATSBOMB_PITCH_WIDTH)
    dx = max(STATSBOMB_PITCH_LENGTH - safe_x, 0.1)
    dy = abs(GOAL_CENTER_Y - safe_y)
    half_goal = GOAL_WIDTH / 2
    denominator = dx**2 + dy**2 - half_goal**2

    if denominator <= 0:
        return math.pi

    angle = math.atan((GOAL_WIDTH * dx) / denominator)
    return max(0.0, min(math.pi, angle))


def calculate_xg(features: ShotFeatures) -> float:
    """Estimate xG as a probability between 0 and 1."""
    return XGCalculator().calculate_xg(features)


def calculate_xg_from_shot(shot) -> float:
    """Estimate xG for a Shot model instance without saving it."""
    return calculate_xg(
        ShotFeatures(
            x=shot.x,
            y=shot.y,
            body_part=shot.body_part,
            shot_type=shot.shot_type,
            play_pattern=shot.play_pattern,
            assist_type=getattr(shot, "assist_type", ""),
            under_pressure=shot.under_pressure,
        )
    )


def update_shot_metrics(shot, *, save: bool = True):
    """Populate xG, distance, angle, and big-chance flags for a Shot instance."""
    shot.x = _safe_coordinate(getattr(shot, "x", 0.0), 0.0, minimum=0.0, maximum=STATSBOMB_PITCH_LENGTH)
    shot.y = _safe_coordinate(getattr(shot, "y", GOAL_CENTER_Y), GOAL_CENTER_Y, minimum=0.0, maximum=STATSBOMB_PITCH_WIDTH)
    shot.shot_distance = round(calculate_shot_distance(shot.x, shot.y), 2)
    shot.shot_angle = round(calculate_shot_angle(shot.x, shot.y), 4)
    shot.xg = calculate_xg_from_shot(shot)
    shot.is_big_chance = shot.xg >= BIG_CHANCE_XG_THRESHOLD

    if save:
        shot.save(
            update_fields=[
                "x",
                "y",
                "xg",
                "shot_distance",
                "shot_angle",
                "is_big_chance",
                "updated_at",
            ]
        )

    return shot


def recalculate_shots_xg(shots: Iterable, *, save: bool = True) -> int:
    """Recalculate xG metrics for each shot and return the number processed."""
    count = 0
    for shot in shots:
        update_shot_metrics(shot, save=save)
        count += 1
    return count


def calculate_match_xg(match):
    """Return per-team xG totals for a Match instance.

    Includes both match teams even when they have no shots.
    """
    totals = {match.home_team_id: 0.0, match.away_team_id: 0.0}
    rows = match.shots.values("team_id").annotate(total_xg=Sum("xg"))
    for row in rows:
        totals[row["team_id"]] = round(float(row["total_xg"] or 0.0), 4)
    return totals


def features_from_statsbomb_event(raw_event) -> ShotFeatures:
    """Build ShotFeatures from a StatsBomb event payload.

    Only fields explicitly present in the payload are mapped; unknown assist
    context is left empty rather than guessed.
    """
    location = raw_event.get("location") or [0, GOAL_CENTER_Y]
    shot = raw_event.get("shot") or {}

    return ShotFeatures(
        x=_safe_coordinate(_list_get(location, 0), 0.0, minimum=0.0, maximum=STATSBOMB_PITCH_LENGTH),
        y=_safe_coordinate(_list_get(location, 1), GOAL_CENTER_Y, minimum=0.0, maximum=STATSBOMB_PITCH_WIDTH),
        body_part=((shot.get("body_part") or {}).get("name") or ""),
        shot_type=((shot.get("type") or {}).get("name") or ""),
        play_pattern=((raw_event.get("play_pattern") or {}).get("name") or ""),
        assist_type="",
        under_pressure=bool(raw_event.get("under_pressure", False)),
    )


def _normalize(value: str) -> str:
    return (value or "").strip().lower().replace(" ", "_").replace("-", "_")


def _list_get(values, index):
    try:
        return values[index]
    except (IndexError, TypeError):
        return None


def _safe_float(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
