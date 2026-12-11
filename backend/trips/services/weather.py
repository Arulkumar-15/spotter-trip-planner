from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import requests


OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY_VARS = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall"
BATCH_SIZE = 80


class WeatherAPIError(Exception):
    """Raised when Open-Meteo fails."""


@dataclass(frozen=True)
class WeatherObservation:
    forecast_time: str
    wind_speed_mph: float
    wind_gusts_mph: float
    rain_in: float
    snow_in: float


def fetch_hourly_weather_batch(
    points: list[tuple[float, float]],
    forecast_days: int = 7,
    timeout: float = 20.0,
) -> list[dict[str, Any]]:
    """
    Fetch Open-Meteo hourly forecasts for many (lat, lon) points in minimal batched HTTP calls.
    Returns one hourly dict per input point in matching order.
    """
    if not points:
        return []

    results: list[dict[str, Any]] = []
    for start in range(0, len(points), BATCH_SIZE):
        chunk = points[start : start + BATCH_SIZE]
        lats = ",".join(f"{pt[0]:.4f}" for pt in chunk)
        lons = ",".join(f"{pt[1]:.4f}" for pt in chunk)

        params = {
            "latitude": lats,
            "longitude": lons,
            "hourly": HOURLY_VARS,
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "UTC",
            "forecast_days": forecast_days,
        }

        try:
            resp = requests.get(OPEN_METEO_URL, params=params, timeout=timeout)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise WeatherAPIError(f"Open-Meteo request failed: {exc}") from exc

        payload = resp.json()
        if isinstance(payload, list):
            for item in payload:
                results.append(item.get("hourly") or {})
        elif isinstance(payload, dict):
            results.append(payload.get("hourly") or {})
        else:
            raise WeatherAPIError("Unexpected response format from Open-Meteo.")

    return results


def _parse_utc_hour(ts: str) -> datetime:
    # Open-Meteo returns "YYYY-MM-DDTHH:MM" when timezone=UTC
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def match_forecast_hour(
    hourly: dict[str, Any],
    eta: datetime,
) -> tuple[WeatherObservation | None, bool]:
    """
    Find the forecast hour nearest to `eta`.
    Returns (observation, out_of_forecast_window).
    """
    times: list[str] = hourly.get("time") or []
    if not times:
        return None, True

    eta_utc = eta.astimezone(timezone.utc)
    first_dt = _parse_utc_hour(times[0])
    last_dt = _parse_utc_hour(times[-1])

    # Flag if ETA is more than 1 hour outside the available forecast horizon.
    if eta_utc < first_dt - _ONE_HOUR or eta_utc > last_dt + _ONE_HOUR:
        return None, True

    best_idx = 0
    best_diff = float("inf")
    for idx, ts in enumerate(times):
        dt = _parse_utc_hour(ts)
        diff = abs((dt - eta_utc).total_seconds())
        if diff < best_diff:
            best_diff = diff
            best_idx = idx

    wind_speed = float((hourly.get("wind_speed_10m") or [0.0])[best_idx] or 0.0)
    wind_gusts = float((hourly.get("wind_gusts_10m") or [0.0])[best_idx] or 0.0)
    rain_val = float((hourly.get("rain") or [0.0])[best_idx] or 0.0)
    showers_val = float((hourly.get("showers") or [0.0])[best_idx] or 0.0)
    snow_val = float((hourly.get("snowfall") or [0.0])[best_idx] or 0.0)

    return (
        WeatherObservation(
            forecast_time=times[best_idx] + "Z",
            wind_speed_mph=round(wind_speed, 1),
            wind_gusts_mph=round(wind_gusts, 1),
            rain_in=round(rain_val + showers_val, 3),
            snow_in=round(snow_val, 3),
        ),
        False,
    )


from datetime import timedelta  # noqa: E402

_ONE_HOUR = timedelta(hours=1)
