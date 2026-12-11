from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from django.conf import settings
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from trips.serializers import PlanTripRequestSerializer
from trips.services.checkpoints import sample_checkpoints
from trips.services.heatmap import compute_corridor_heatmap
from trips.services.ors_client import (
    LocationNotFoundError,
    NoRouteFoundError,
    ORSAPIError,
    fetch_truck_routes,
    geocode_place,
)
from trips.services.risk import (
    RISK_LABELS,
    RiskLevel,
    classify_conditions,
    recommend_routes,
    summarize_route_risk,
)
from trips.services.weather import (
    WeatherAPIError,
    fetch_hourly_weather_batch,
    match_forecast_hour,
)

METERS_TO_MILES = 0.0006213712


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class HealthCheckView(APIView):
    def get(self, request: Request) -> Response:
        return Response({"status": "ok"})


class PlanTripView(APIView):
    def post(self, request: Request) -> Response:
        serializer = PlanTripRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Invalid request parameters.", "details": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = serializer.validated_data
        origin_query: str = data["origin"]
        destination_query: str = data["destination"]
        departure_time: datetime = data["departure_time"]
        if departure_time.tzinfo is None:
            departure_time = departure_time.replace(tzinfo=timezone.utc)
        load_weight_lb: float = float(data["load_weight_lb"])
        interval_miles: int = int(data["checkpoint_interval_miles"])
        api_key: str = settings.ORS_API_KEY

        try:
            origin_loc = geocode_place(origin_query, api_key)
            dest_loc = geocode_place(destination_query, api_key)
            raw_routes = fetch_truck_routes(
                origin=origin_loc,
                destination=dest_loc,
                load_weight_lb=load_weight_lb,
                api_key=api_key,
            )
        except (LocationNotFoundError, NoRouteFoundError) as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except ORSAPIError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        # Sample checkpoints for each route
        route_samples = [
            sample_checkpoints(
                coords=r.coords,
                actions=r.actions,
                total_duration_seconds=r.duration_seconds,
                departure_time=departure_time,
                interval_miles=interval_miles,
            )
            for r in raw_routes
        ]

        # Flatten all checkpoint coordinates for a single batched Open-Meteo call
        all_cp_coords = [
            (cp.lat, cp.lon) for samples in route_samples for cp in samples
        ]
        max_eta = max(
            (cp.eta for samples in route_samples for cp in samples),
            default=departure_time,
        )
        now_utc = datetime.now(timezone.utc)
        days_needed = int(((max_eta - now_utc).total_seconds()) // 86400) + 2
        forecast_days = min(16, max(3, days_needed))

        try:
            all_hourly = fetch_hourly_weather_batch(
                all_cp_coords, forecast_days=forecast_days
            )
            heatmap = compute_corridor_heatmap(
                route_polylines=[r.coords for r in raw_routes],
                departure_time=departure_time,
                load_weight_lb=load_weight_lb,
                hours=48,
            )
        except WeatherAPIError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

        # Assemble enriched route payloads
        routes_payload: list[dict[str, Any]] = []
        cursor = 0
        for raw_route, samples in zip(raw_routes, route_samples):
            enriched_cps: list[dict[str, Any]] = []
            for cp in samples:
                hourly = all_hourly[cursor]
                cursor += 1
                obs, out_of_window = match_forecast_hour(hourly, cp.eta)

                if obs is None:
                    risk_level = RiskLevel.LOW
                    risk_label = RISK_LABELS[risk_level]
                    load_note = None
                    weather_dict = {
                        "forecast_time": None,
                        "wind_speed_mph": 0.0,
                        "wind_gusts_mph": 0.0,
                        "rain_in": 0.0,
                        "snow_in": 0.0,
                    }
                else:
                    cond = classify_conditions(
                        wind_mph=obs.wind_gusts_mph,
                        rain_in=obs.rain_in,
                        snow_in=obs.snow_in,
                        load_weight_lb=load_weight_lb,
                    )
                    risk_level = cond.level
                    risk_label = cond.label
                    load_note = cond.load_rule_triggered
                    weather_dict = {
                        "forecast_time": obs.forecast_time,
                        "wind_speed_mph": obs.wind_speed_mph,
                        "wind_gusts_mph": obs.wind_gusts_mph,
                        "rain_in": obs.rain_in,
                        "snow_in": obs.snow_in,
                    }

                enriched_cps.append(
                    {
                        "index": cp.index,
                        "lat": cp.lat,
                        "lon": cp.lon,
                        "mile_marker": cp.mile_marker,
                        "segment_miles": cp.segment_miles,
                        "eta": _iso_utc(cp.eta),
                        "weather": weather_dict,
                        "risk_score": int(risk_level),
                        "risk_level": risk_label,
                        "load_rule_triggered": load_note,
                        "out_of_forecast_window": out_of_window,
                    }
                )

            summary = summarize_route_risk(enriched_cps)
            routes_payload.append(
                {
                    "id": raw_route.route_id,
                    "name": raw_route.name,
                    "distance_miles": round(raw_route.distance_meters * METERS_TO_MILES, 1),
                    "duration_seconds": int(round(raw_route.duration_seconds)),
                    # GeoJSON-ready [lon, lat] coordinates for MapLibre GL
                    "geometry": [[round(lon, 5), round(lat, 5)] for lat, lon in raw_route.coords],
                    "checkpoints": enriched_cps,
                    "summary": summary,
                }
            )

        rec_id, rec_reason = recommend_routes(routes_payload)
        for route in routes_payload:
            route["is_recommended"] = route["id"] == rec_id

        return Response(
            {
                "origin": {
                    "query": origin_loc.query,
                    "label": origin_loc.label,
                    "lat": origin_loc.lat,
                    "lon": origin_loc.lon,
                },
                "destination": {
                    "query": dest_loc.query,
                    "label": dest_loc.label,
                    "lat": dest_loc.lat,
                    "lon": dest_loc.lon,
                },
                "departure_time": _iso_utc(departure_time),
                "load_weight_lb": load_weight_lb,
                "checkpoint_interval_miles": interval_miles,
                "recommended_route_id": rec_id,
                "recommendation_reason": rec_reason,
                "routes": routes_payload,
                "heatmap": heatmap,
            }
        )
