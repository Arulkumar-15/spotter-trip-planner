import pytest
import requests

from trips.services import ors_client
from trips.services.checkpoints import haversine_miles
from trips.services.ors_client import (
    LB_TO_METRIC_TONS,
    GeocodedLocation,
    LocationNotFoundError,
    NoRouteFoundError,
    ORSAPIError,
    fetch_truck_routes,
    geocode_place,
    parse_directions_response,
    via_candidates,
)


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text or ""

    @property
    def ok(self):
        return self.status_code < 400

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def _feature(coords_lonlat, steps=(), distance=1000.0, duration=600.0):
    return {
        "geometry": {"type": "LineString", "coordinates": coords_lonlat},
        "properties": {
            "summary": {"distance": distance, "duration": duration},
            "segments": [{"steps": list(steps)}],
        },
    }


def _origin_dest():
    origin = GeocodedLocation(query="A", label="A", lat=41.88, lon=-87.63)
    dest = GeocodedLocation(query="B", label="B", lat=39.74, lon=-104.99)
    return origin, dest


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def test_parse_feature_converts_lonlat_to_latlon_and_builds_anchors():
    feature = _feature(
        coords_lonlat=[[-90.0, 40.0], [-90.0, 40.5], [-90.0, 41.0]],
        steps=[
            {"way_points": [0, 1], "duration": 1200.0},
            {"way_points": [1, 2], "duration": 2400.0},
        ],
        distance=110000.0,
        duration=3600.0,
    )

    routes = parse_directions_response({"features": [feature]})

    assert len(routes) == 1
    route = routes[0]
    assert route.route_id == "route-1"
    assert route.coords[0] == (40.0, -90.0)  # (lat, lon)
    assert route.coords[-1] == (41.0, -90.0)
    assert route.duration_seconds == 3600.0
    assert route.distance_meters == 110000.0
    assert route.actions == [
        {"offset": 1, "duration": 1200.0},
        {"offset": 2, "duration": 2400.0},
    ]


def test_parse_directions_returns_up_to_three_routes_and_skips_degenerate():
    good = _feature([[-90, 40], [-90, 41]])
    degenerate = _feature([[-90, 40]])
    data = {"features": [good, degenerate, good, good, good]}

    routes = parse_directions_response(data)

    assert [r.route_id for r in routes] == ["route-1", "route-2", "route-3"]


def test_parse_directions_raises_when_no_usable_routes():
    with pytest.raises(NoRouteFoundError):
        parse_directions_response({"features": []})


# ---------------------------------------------------------------------------
# Geocoding
# ---------------------------------------------------------------------------

def test_geocode_place_parses_first_feature(monkeypatch):
    payload = {
        "features": [
            {
                "geometry": {"coordinates": [-87.6298, 41.8781]},
                "properties": {"label": "Chicago, Illinois, USA"},
            }
        ]
    }
    monkeypatch.setattr(
        ors_client.requests, "get", lambda *a, **k: FakeResponse(200, payload)
    )

    loc = geocode_place("Chicago, IL", api_key="key")

    assert loc.label == "Chicago, Illinois, USA"
    assert loc.lat == pytest.approx(41.8781)
    assert loc.lon == pytest.approx(-87.6298)


def test_geocode_place_not_found_raises(monkeypatch):
    monkeypatch.setattr(
        ors_client.requests, "get", lambda *a, **k: FakeResponse(200, {"features": []})
    )
    with pytest.raises(LocationNotFoundError):
        geocode_place("Nowhere Land", api_key="key")


def test_missing_key_raises_before_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network should not be called")

    monkeypatch.setattr(ors_client.requests, "get", boom)
    with pytest.raises(ORSAPIError):
        geocode_place("Chicago", api_key="")


def test_geocode_http_error_surfaces_message(monkeypatch):
    payload = {"error": {"code": 403, "message": "Access disallowed"}}
    monkeypatch.setattr(
        ors_client.requests, "get", lambda *a, **k: FakeResponse(403, payload)
    )
    with pytest.raises(ORSAPIError) as excinfo:
        geocode_place("Chicago", api_key="bad")
    assert "Access disallowed" in str(excinfo.value)
    assert excinfo.value.status_code == 403


# ---------------------------------------------------------------------------
# Via-point geometry
# ---------------------------------------------------------------------------

def test_via_candidates_are_on_opposite_sides_and_offset_from_straight_line():
    origin, dest = _origin_dest()
    left, right = via_candidates(origin, dest)

    straight = haversine_miles(origin.lat, origin.lon, dest.lat, dest.lon)
    # Each detour sits well off the straight line, and the two sides differ in latitude.
    assert haversine_miles(*left, origin.lat, origin.lon) > straight * 0.3
    assert haversine_miles(*right, origin.lat, origin.lon) > straight * 0.3
    assert left[0] != pytest.approx(right[0], abs=0.5)


# ---------------------------------------------------------------------------
# Truck routing
# ---------------------------------------------------------------------------

def test_truck_request_sends_hgv_profile_and_weight_in_tons(monkeypatch):
    sent = []
    payload = {
        "features": [_feature([[-87.63, 41.88], [-104.99, 39.74]], distance=1500000.0)]
    }

    def fake_post(url, json=None, headers=None, timeout=None):
        sent.append({"url": url, "json": json, "headers": headers})
        return FakeResponse(200, payload)

    monkeypatch.setattr(ors_client.requests, "post", fake_post)

    origin, dest = _origin_dest()
    fetch_truck_routes(origin, dest, load_weight_lb=42000, api_key="key")

    first = sent[0]
    assert "driving-hgv" in first["url"]
    assert first["json"]["options"]["vehicle_type"] == "hgv"
    assert first["json"]["options"]["profile_params"]["restrictions"]["weight"] == pytest.approx(
        42000 * LB_TO_METRIC_TONS, abs=0.001
    )
    assert first["json"]["coordinates"] == [[-87.63, 41.88], [-104.99, 39.74]]
    assert first["headers"]["Authorization"] == "key"


def test_long_trip_uses_direct_route_plus_via_detours_for_three_routes(monkeypatch):
    origin, dest = _origin_dest()
    direct = [[-87.63, 41.88], [-104.99, 39.74]]
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append(json)
        coords = json["coordinates"]
        if "alternative_routes" in json:
            return FakeResponse(400, {"error": {"code": 2004, "message": "too long"}})
        if len(coords) == 2:
            return FakeResponse(200, {"features": [_feature(direct)]})
        # Via request: route bends through the waypoint, so it is a distinct corridor.
        via = coords[1]
        return FakeResponse(200, {"features": [_feature([direct[0], via, direct[1]])]})

    monkeypatch.setattr(ors_client.requests, "post", fake_post)

    routes = fetch_truck_routes(origin, dest, load_weight_lb=42000, api_key="key")

    assert [r.route_id for r in routes] == ["route-1", "route-2", "route-3"]
    assert [r.name for r in routes] == ["Route 1", "Route 2", "Route 3"]
    # alt attempt, direct, two via detours
    assert len(calls) == 4


def test_overlapping_detour_is_dropped(monkeypatch):
    origin, dest = _origin_dest()
    direct = [[-87.63, 41.88], [-100.0, 40.8], [-104.99, 39.74]]

    def fake_post(url, json=None, headers=None, timeout=None):
        if "alternative_routes" in json:
            return FakeResponse(400, {"error": {"code": 2004}})
        if len(json["coordinates"]) == 2:
            return FakeResponse(200, {"features": [_feature(direct)]})
        # Detour that retraces the direct route exactly: should be discarded.
        return FakeResponse(200, {"features": [_feature(direct)]})

    monkeypatch.setattr(ors_client.requests, "post", fake_post)

    routes = fetch_truck_routes(origin, dest, load_weight_lb=42000, api_key="key")

    assert len(routes) == 1


def test_unroutable_detour_is_skipped(monkeypatch):
    origin, dest = _origin_dest()
    direct = [[-87.63, 41.88], [-104.99, 39.74]]
    detour = [[-87.63, 41.88], [-95.0, 45.0], [-104.99, 39.74]]

    def fake_post(url, json=None, headers=None, timeout=None):
        if "alternative_routes" in json:
            return FakeResponse(400, {"error": {"code": 2004}})
        if len(json["coordinates"]) == 2:
            return FakeResponse(200, {"features": [_feature(direct)]})
        if json["coordinates"][1][1] > 41.0:  # north detour cannot be routed
            return FakeResponse(404, {"error": {"code": 2010, "message": "point not reachable"}})
        return FakeResponse(200, {"features": [_feature(detour)]})

    monkeypatch.setattr(ors_client.requests, "post", fake_post)

    routes = fetch_truck_routes(origin, dest, load_weight_lb=42000, api_key="key")

    assert len(routes) == 2


def test_short_trip_uses_native_alternatives_when_available(monkeypatch):
    origin, dest = _origin_dest()
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append(json)
        feats = [_feature([[-87.63, 41.88], [-87.40, 41.70]]), _feature([[-87.63, 41.88], [-87.50, 41.60], [-87.40, 41.70]])]
        return FakeResponse(200, {"features": feats})

    monkeypatch.setattr(ors_client.requests, "post", fake_post)

    routes = fetch_truck_routes(origin, dest, load_weight_lb=42000, api_key="key")

    # First call is the native alternatives request; the remaining calls try detours to fill slot 3.
    assert "alternative_routes" in calls[0]
    assert len(calls) > 1
    assert len(routes) == 2


def test_quota_error_is_not_retried(monkeypatch):
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append(json)
        return FakeResponse(403, {"error": {"message": "Quota exceeded"}})

    monkeypatch.setattr(ors_client.requests, "post", fake_post)

    origin, dest = _origin_dest()
    with pytest.raises(ORSAPIError) as excinfo:
        fetch_truck_routes(origin, dest, load_weight_lb=42000, api_key="key")
    assert excinfo.value.status_code == 403
    assert len(calls) == 1


def test_network_error_wrapped(monkeypatch):
    def fake_post(*a, **k):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(ors_client.requests, "post", fake_post)
    origin, dest = _origin_dest()
    with pytest.raises(ORSAPIError):
        fetch_truck_routes(origin, dest, load_weight_lb=42000, api_key="key")
