from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

import requests

from trips.services.checkpoints import haversine_miles


# api.openrouteservice.org was retired (410) in late 2026; HeiGIT moved all services to api.heigit.org.
ORS_BASE_URL = "https://api.heigit.org"
ORS_GEOCODE_URL = f"{ORS_BASE_URL}/pelias/v1/search"
ORS_HGV_DIRECTIONS_URL = f"{ORS_BASE_URL}/openrouteservice/v2/directions/driving-hgv/geojson"

LB_TO_METRIC_TONS = 0.00045359237
EARTH_RADIUS_MILES = 3958.7613
MAX_ROUTES = 3

# Via-point detours are offset this far (miles) from the midpoint of the straight line.
VIA_OFFSET_MIN_MILES = 40.0
VIA_OFFSET_MAX_MILES = 120.0
VIA_OFFSET_FRACTION = 0.12

# Two routes are treated as the same corridor if this share of sampled points of one lies within
# OVERLAP_TOLERANCE_MILES of the other.
OVERLAP_SAMPLES = 25
OVERLAP_TOLERANCE_MILES = 3.0
OVERLAP_THRESHOLD = 0.8


class ORSAPIError(Exception):
    """OpenRouteService request failed (auth, quota, network, or upstream error)."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class LocationNotFoundError(ORSAPIError):
    """The geocoder could not resolve a free-text place name."""


class NoRouteFoundError(ORSAPIError):
    """ORS could not find a truck route between the two points."""


@dataclass(frozen=True)
class GeocodedLocation:
    query: str
    label: str
    lat: float
    lon: float


@dataclass(frozen=True)
class RawRoute:
    route_id: str
    name: str
    coords: list[tuple[float, float]]  # (lat, lon)
    actions: list[dict[str, Any]]  # {"offset": vertex_index, "duration": seconds}
    distance_meters: float
    duration_seconds: float


def _headers(api_key: str) -> dict[str, str]:
    # ORS expects the raw key in the Authorization header (no "Bearer" prefix).
    return {"Authorization": api_key, "Accept": "application/json, application/geo+json"}


def _error_message(resp: requests.Response) -> str:
    try:
        data = resp.json()
    except ValueError:
        return resp.text[:200] or f"HTTP {resp.status_code}"

    err = data.get("error") if isinstance(data, dict) else None
    if isinstance(err, dict):
        return str(err.get("message") or err)
    if err:
        return str(err)
    return f"HTTP {resp.status_code}"


def _require_key(api_key: str) -> None:
    if not api_key:
        raise ORSAPIError("ORS_API_KEY is not configured on the server.", 500)


def geocode_place(query: str, api_key: str, timeout: float = 15.0) -> GeocodedLocation:
    _require_key(api_key)

    try:
        resp = requests.get(
            ORS_GEOCODE_URL,
            params={"text": query, "size": 1},
            headers=_headers(api_key),
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise ORSAPIError(f"Geocoding request failed for '{query}': {exc}") from exc

    if not resp.ok:
        raise ORSAPIError(
            f"Geocoding failed for '{query}': {_error_message(resp)}", resp.status_code
        )

    features = (resp.json() or {}).get("features") or []
    if not features:
        raise LocationNotFoundError(f"Could not geocode location: '{query}'.", 404)

    top = features[0]
    lon, lat = top["geometry"]["coordinates"][:2]
    props = top.get("properties") or {}
    return GeocodedLocation(
        query=query,
        label=props.get("label") or props.get("name") or query,
        lat=float(lat),
        lon=float(lon),
    )


def _post_directions(body: dict[str, Any], api_key: str, timeout: float) -> dict[str, Any]:
    try:
        resp = requests.post(
            ORS_HGV_DIRECTIONS_URL,
            json=body,
            headers={**_headers(api_key), "Content-Type": "application/json"},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise ORSAPIError(f"Truck routing request failed: {exc}") from exc

    if not resp.ok:
        raise ORSAPIError(
            f"Truck routing failed: {_error_message(resp)}", resp.status_code
        )
    return resp.json()


def parse_route_feature(feature: dict[str, Any], index: int) -> RawRoute | None:
    """
    Convert one ORS GeoJSON route feature into a RawRoute.
    ORS coordinates are [lon, lat]; we store (lat, lon) internally.
    Each step's `way_points[1]` is the vertex index where that step ends, and
    `duration` is its travel time, so the cumulative sum is an anchor for ETA interpolation.
    """
    coords_lonlat = (feature.get("geometry") or {}).get("coordinates") or []
    coords = [(float(c[1]), float(c[0])) for c in coords_lonlat]
    if len(coords) < 2:
        return None

    props = feature.get("properties") or {}
    segments = props.get("segments") or []

    actions: list[dict[str, Any]] = []
    for segment in segments:
        for step in segment.get("steps") or []:
            way_points = step.get("way_points") or [0, 0]
            actions.append(
                {
                    "offset": int(way_points[1]),
                    "duration": float(step.get("duration", 0.0)),
                }
            )

    summary = props.get("summary") or {}
    distance = float(summary.get("distance", sum(s.get("distance", 0.0) for s in segments)))
    duration = float(summary.get("duration", sum(s.get("duration", 0.0) for s in segments)))

    return RawRoute(
        route_id=f"route-{index + 1}",
        name=f"Route {index + 1}",
        coords=coords,
        actions=actions,
        distance_meters=distance,
        duration_seconds=duration,
    )


def parse_directions_response(data: dict[str, Any]) -> list[RawRoute]:
    features = data.get("features") or []
    routes: list[RawRoute] = []
    for feature in features:
        if len(routes) >= MAX_ROUTES:
            break
        parsed = parse_route_feature(feature, len(routes))
        if parsed is not None:
            routes.append(parsed)
    if not routes:
        raise NoRouteFoundError(
            "OpenRouteService returned no usable truck routes between origin and destination.",
            404,
        )
    return routes


# ---------------------------------------------------------------------------
# Geometry helpers for via-point detours
# ---------------------------------------------------------------------------

def _destination_point(
    lat: float, lon: float, bearing_deg: float, distance_miles: float
) -> tuple[float, float]:
    d = distance_miles / EARTH_RADIUS_MILES
    theta = math.radians(bearing_deg)
    phi1 = math.radians(lat)
    lam1 = math.radians(lon)

    phi2 = math.asin(
        math.sin(phi1) * math.cos(d) + math.cos(phi1) * math.sin(d) * math.cos(theta)
    )
    lam2 = lam1 + math.atan2(
        math.sin(theta) * math.sin(d) * math.cos(phi1),
        math.cos(d) - math.sin(phi1) * math.sin(phi2),
    )
    return math.degrees(phi2), (math.degrees(lam2) + 540.0) % 360.0 - 180.0


def _initial_bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlam = math.radians(lon2 - lon1)
    x = math.sin(dlam) * math.cos(phi2)
    y = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlam)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def via_candidates(origin: GeocodedLocation, destination: GeocodedLocation) -> list[tuple[float, float]]:
    """
    Two detour waypoints (lat, lon), one on each side of the straight line through the trip's midpoint.
    The offset scales with trip length so short trips get small detours and long trips get wide ones.
    """
    straight = haversine_miles(origin.lat, origin.lon, destination.lat, destination.lon)
    offset = min(VIA_OFFSET_MAX_MILES, max(VIA_OFFSET_MIN_MILES, VIA_OFFSET_FRACTION * straight))
    bearing = _initial_bearing(origin.lat, origin.lon, destination.lat, destination.lon)
    mid = _destination_point(origin.lat, origin.lon, bearing, straight / 2.0)
    left = _destination_point(mid[0], mid[1], (bearing - 90.0) % 360.0, offset)
    right = _destination_point(mid[0], mid[1], (bearing + 90.0) % 360.0, offset)
    return [left, right]


def _overlap_fraction(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float:
    """Share of sampled points of route `a` that lie within tolerance of route `b`."""
    if not a or not b:
        return 0.0
    step = max(1, len(a) // OVERLAP_SAMPLES)
    samples = a[::step]
    near = 0
    for lat, lon in samples:
        if any(
            haversine_miles(lat, lon, blat, blon) <= OVERLAP_TOLERANCE_MILES
            for blat, blon in b
        ):
            near += 1
    return near / len(samples)


def _is_distinct(candidate: RawRoute, existing: list[RawRoute]) -> bool:
    return all(
        _overlap_fraction(candidate.coords, other.coords) < OVERLAP_THRESHOLD
        for other in existing
    )


# ---------------------------------------------------------------------------
# Public routing entry point
# ---------------------------------------------------------------------------

def _request_routes(
    waypoints_lonlat: list[list[float]],
    restrictions: dict[str, Any],
    api_key: str,
    alternatives: bool = False,
    unlimited_snap: bool = False,
    timeout: float = 30.0,
) -> list[RawRoute]:
    body: dict[str, Any] = {
        "coordinates": waypoints_lonlat,
        "instructions": True,
        "units": "m",
        "options": {
            "vehicle_type": "hgv",
            "profile_params": {"restrictions": restrictions},
        },
    }
    if unlimited_snap:
        # Detour waypoints are placed by geometry and often sit in open country. ORS snaps each one to the
        # nearest road, with no distance cap (-1); the default cap is 350 m and would reject them.
        body["radiuses"] = [-1] * len(waypoints_lonlat)
    if alternatives:
        body["alternative_routes"] = {
            "target_count": MAX_ROUTES - 1,
            "share_factor": 0.6,
            "weight_factor": 1.6,
        }
    return parse_directions_response(_post_directions(body, api_key, timeout))


def fetch_truck_routes(
    origin: GeocodedLocation,
    destination: GeocodedLocation,
    load_weight_lb: float,
    api_key: str,
) -> list[RawRoute]:
    """
    Return up to 3 distinct truck (driving-hgv) routes.

    1. Try ORS native alternatives. ORS only supports these for trips up to 100 km (error 2004),
       so a 400 here is expected on long trips and simply moves us to step 2.
    2. Otherwise request the direct truck route.
    3. Fill remaining slots with via-point detours, one on each side of the straight line.
       Detours that overlap an existing corridor are dropped, and detours ORS cannot route are skipped.

    The gross load weight (metric tons) is the HGV weight restriction, so ORS avoids roads whose
    weight limits the truck would exceed.
    """
    _require_key(api_key)

    restrictions = {"weight": round(load_weight_lb * LB_TO_METRIC_TONS, 3)}
    origin_pt = [origin.lon, origin.lat]
    dest_pt = [destination.lon, destination.lat]

    routes: list[RawRoute] = []
    try:
        routes = _request_routes([origin_pt, dest_pt], restrictions, api_key, alternatives=True)
    except ORSAPIError as exc:
        if exc.status_code != 400:
            raise

    if not routes:
        routes = _request_routes([origin_pt, dest_pt], restrictions, api_key)

    for lat, lon in via_candidates(origin, destination):
        if len(routes) >= MAX_ROUTES:
            break
        try:
            candidates = _request_routes(
                [origin_pt, [lon, lat], dest_pt],
                restrictions,
                api_key,
                unlimited_snap=True,
            )
        except ORSAPIError as exc:
            # Quota and auth errors should stop the request; a detour that cannot be routed is skipped.
            if exc.status_code in (403, 429):
                raise
            continue
        for candidate in candidates:
            if len(routes) >= MAX_ROUTES:
                break
            if _is_distinct(candidate, routes):
                routes.append(candidate)

    return [
        replace(route, route_id=f"route-{idx + 1}", name=f"Route {idx + 1}")
        for idx, route in enumerate(routes)
    ]
