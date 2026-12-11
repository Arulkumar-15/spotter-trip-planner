from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from trips.services.risk import classify_conditions
from trips.services.weather import fetch_hourly_weather_batch, _parse_utc_hour


def build_corridor_grid(
    route_polylines: list[list[tuple[float, float]]],
    max_points: int = 120,
) -> list[tuple[float, float]]:
    """
    Generate a deduplicated buffered corridor of (lat, lon) points around all routes.
    Capped to `max_points` so Open-Meteo can return 0-48h forecasts in 1-2 batched calls.
    """
    if not route_polylines:
        return []

    # Sample ~20 anchor points along each route, then add +/-0.25 deg lat/lon buffer points.
    raw_points: list[tuple[float, float]] = []
    for coords in route_polylines:
        if not coords:
            continue
        step = max(1, len(coords) // 20)
        sampled = coords[::step]
        if sampled[-1] != coords[-1]:
            sampled.append(coords[-1])
        for lat, lon in sampled:
            raw_points.append((lat, lon))
            raw_points.append((lat + 0.25, lon))
            raw_points.append((lat - 0.25, lon))
            raw_points.append((lat, lon + 0.25))
            raw_points.append((lat, lon - 0.25))

    # Deduplicate onto a ~0.2 deg (~14 mile) grid.
    seen: set[tuple[int, int]] = set()
    deduped: list[tuple[float, float]] = []
    for lat, lon in raw_points:
        key = (int(round(lat / 0.2)), int(round(lon / 0.2)))
        if key not in seen:
            seen.add(key)
            deduped.append((round(lat, 4), round(lon, 4)))

    if len(deduped) <= max_points:
        return deduped

    stride = len(deduped) / max_points
    return [deduped[int(i * stride)] for i in range(max_points)]


def compute_corridor_heatmap(
    route_polylines: list[list[tuple[float, float]]],
    departure_time: datetime,
    load_weight_lb: float,
    hours: int = 48,
) -> dict[str, Any]:
    """
    Fetch 0..`hours` hourly weather for the corridor grid and precompute integer
    risk scores (0..4) per hour so the frontend 0-48h slider re-renders purely from memory.
    """
    dep_utc = departure_time.astimezone(timezone.utc).replace(
        minute=0, second=0, microsecond=0
    )
    grid_points = build_corridor_grid(route_polylines)
    if not grid_points:
        return {"start_time": dep_utc.isoformat(), "hours": hours, "points": []}

    # Determine how many forecast days we need to cover departure + 48h from now.
    now_utc = datetime.now(timezone.utc)
    days_ahead = max(3, int(((dep_utc + timedelta(hours=hours) - now_utc).total_seconds()) // 86400) + 2)
    forecast_days = min(16, max(3, days_ahead))

    hourly_list = fetch_hourly_weather_batch(grid_points, forecast_days=forecast_days)

    target_hours = [dep_utc + timedelta(hours=h) for h in range(hours + 1)]
    heatmap_points: list[dict[str, Any]] = []

    for (lat, lon), hourly in zip(grid_points, hourly_list):
        times = hourly.get("time") or []
        time_to_idx = {_parse_utc_hour(ts): i for i, ts in enumerate(times)}

        wind_gusts_arr = hourly.get("wind_gusts_10m") or []
        rain_arr = hourly.get("rain") or []
        showers_arr = hourly.get("showers") or []
        snow_arr = hourly.get("snowfall") or []

        scores: list[int] = []
        for target_dt in target_hours:
            idx = time_to_idx.get(target_dt)
            if idx is None:
                scores.append(0)
                continue
            gust = float(wind_gusts_arr[idx] or 0.0)
            rain = float(rain_arr[idx] or 0.0) + float(showers_arr[idx] or 0.0)
            snow = float(snow_arr[idx] or 0.0)
            risk = classify_conditions(gust, rain, snow, load_weight_lb)
            scores.append(int(risk.level))

        heatmap_points.append({"lat": lat, "lon": lon, "scores": scores})

    return {
        "start_time": dep_utc.isoformat().replace("+00:00", "Z"),
        "hours": hours,
        "points": heatmap_points,
    }
