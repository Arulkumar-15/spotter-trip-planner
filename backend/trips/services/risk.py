from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Any


class RiskLevel(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4


RISK_LABELS: dict[RiskLevel, str] = {
    RiskLevel.LOW: "Low",
    RiskLevel.MODERATE: "Moderate",
    RiskLevel.HIGH: "High",
    RiskLevel.SEVERE: "Severe",
    RiskLevel.NO_TRAVEL: "No Travel",
}


@dataclass(frozen=True)
class ConditionRisk:
    level: RiskLevel
    label: str
    wind_level: RiskLevel
    rain_level: RiskLevel
    snow_level: RiskLevel
    load_rule_triggered: str | None = None


def classify_wind(wind_mph: float, load_weight_lb: float) -> tuple[RiskLevel, str | None]:
    """
    Classify wind risk (mph) with truck load-weight overrides:
    - >= 55 mph: No Travel (any load)
    - 45-54 mph and > 30,000 lb: No Travel
    - 35-44 mph and > 40,000 lb: Severe
    Base wind thresholds (without load override), matching Spotter brief:
    - < 25 mph: Low
    - 25-34 mph: Moderate
    - 35-44 mph: High
    - 45-54 mph: Severe
    - >= 55 mph: No Travel
    """
    if wind_mph >= 55.0:
        return RiskLevel.NO_TRAVEL, "Wind >= 55 mph: No Travel for any load"

    if wind_mph >= 45.0 and load_weight_lb > 30000.0:
        return (
            RiskLevel.NO_TRAVEL,
            "Wind 45-54 mph with load > 30,000 lb: escalated to No Travel",
        )

    if wind_mph >= 35.0 and wind_mph < 45.0 and load_weight_lb > 40000.0:
        return (
            RiskLevel.SEVERE,
            "Wind 35-44 mph with load > 40,000 lb: escalated to Severe",
        )

    if wind_mph >= 45.0:
        return RiskLevel.SEVERE, None
    if wind_mph >= 35.0:
        return RiskLevel.HIGH, None
    if wind_mph >= 25.0:
        return RiskLevel.MODERATE, None
    return RiskLevel.LOW, None


def classify_rain(rain_in_per_hr: float) -> RiskLevel:
    """Classify hourly rain (rain + showers, inches/hr) per Spotter brief."""
    if rain_in_per_hr >= 1.0:
        return RiskLevel.NO_TRAVEL
    if rain_in_per_hr >= 0.5:
        return RiskLevel.SEVERE
    if rain_in_per_hr >= 0.25:
        return RiskLevel.HIGH
    if rain_in_per_hr >= 0.1:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify_snow(snow_in_per_hr: float) -> RiskLevel:
    """Classify hourly snowfall (inches/hr) per Spotter brief."""
    if snow_in_per_hr > 3.0:
        return RiskLevel.NO_TRAVEL
    if snow_in_per_hr >= 2.0:
        return RiskLevel.SEVERE
    if snow_in_per_hr >= 1.0:
        return RiskLevel.HIGH
    if snow_in_per_hr >= 0.5:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify_conditions(
    wind_mph: float,
    rain_in: float,
    snow_in: float,
    load_weight_lb: float,
) -> ConditionRisk:
    wind_level, load_note = classify_wind(wind_mph, load_weight_lb)
    rain_level = classify_rain(rain_in)
    snow_level = classify_snow(snow_in)
    overall = max(wind_level, rain_level, snow_level)

    return ConditionRisk(
        level=overall,
        label=RISK_LABELS[overall],
        wind_level=wind_level,
        rain_level=rain_level,
        snow_level=snow_level,
        load_rule_triggered=load_note,
    )


def summarize_route_risk(checkpoints: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Attribute each checkpoint's `segment_miles` to its risk level and compute
    distance-weighted average risk score (Low=0 .. No Travel=4).
    """
    miles_by_level = {label: 0.0 for label in RISK_LABELS.values()}
    total_weighted_score = 0.0
    total_miles = 0.0
    out_of_forecast_count = 0

    for cp in checkpoints:
        seg_miles = float(cp.get("segment_miles", 0.0))
        level_int = int(cp.get("risk_score", 0))
        level_label = RISK_LABELS.get(RiskLevel(level_int), "Low")
        miles_by_level[level_label] += seg_miles
        total_weighted_score += seg_miles * level_int
        total_miles += seg_miles
        if cp.get("out_of_forecast_window"):
            out_of_forecast_count += 1

    rounded_miles = {k: round(v, 1) for k, v in miles_by_level.items()}
    if total_miles > 0:
        avg_risk = round(total_weighted_score / total_miles, 2)
    elif checkpoints:
        avg_risk = round(
            sum(int(cp.get("risk_score", 0)) for cp in checkpoints) / len(checkpoints),
            2,
        )
    else:
        avg_risk = 0.0

    return {
        "miles_by_level": rounded_miles,
        "avg_risk_score": avg_risk,
        "has_no_travel": rounded_miles["No Travel"] > 0,
        "out_of_forecast_checkpoints": out_of_forecast_count,
    }


def route_sort_key(route: dict[str, Any]) -> tuple[float, float, float, float, float]:
    """
    Recommendation sort order:
    1. Fewest No Travel miles
    2. Fewest Severe miles
    3. Fewest High miles
    4. Lowest average risk score
    5. Shortest duration (seconds)
    """
    summary = route["summary"]
    miles = summary["miles_by_level"]
    return (
        float(miles.get("No Travel", 0.0)),
        float(miles.get("Severe", 0.0)),
        float(miles.get("High", 0.0)),
        float(summary.get("avg_risk_score", 0.0)),
        float(route.get("duration_seconds", 0.0)),
    )


def recommend_routes(routes: list[dict[str, Any]]) -> tuple[str, str]:
    """
    Determine the recommended route ID and a human-readable explanation
    comparing it against the runner-up route.
    """
    if not routes:
        return "", "No routes available."

    ranked = sorted(routes, key=route_sort_key)
    winner = ranked[0]

    if len(ranked) == 1:
        return winner["id"], f"{winner['name']} is the only available truck route."

    runner_up = ranked[1]
    w_key = route_sort_key(winner)
    r_key = route_sort_key(runner_up)

    if w_key[0] < r_key[0]:
        reason = (
            f"Chosen because it has {w_key[0]:.1f} No Travel miles "
            f"vs {r_key[0]:.1f} on {runner_up['name']}."
        )
    elif w_key[1] < r_key[1]:
        reason = (
            f"Chosen because it has {w_key[1]:.1f} Severe miles "
            f"vs {r_key[1]:.1f} on {runner_up['name']}."
        )
    elif w_key[2] < r_key[2]:
        reason = (
            f"Chosen because it has {w_key[2]:.1f} High-risk miles "
            f"vs {r_key[2]:.1f} on {runner_up['name']}."
        )
    elif w_key[3] < r_key[3]:
        reason = (
            f"Chosen because it has a lower average risk score ({w_key[3]:.2f} "
            f"vs {r_key[3]:.2f} on {runner_up['name']})."
        )
    else:
        w_min = int(round(w_key[4] / 60.0))
        r_min = int(round(r_key[4] / 60.0))
        reason = (
            f"Chosen because it is faster ({w_min} min vs {r_min} min on "
            f"{runner_up['name']}) with equal weather risk."
        )

    return winner["id"], reason
