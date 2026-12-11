from datetime import datetime, timedelta, timezone

from trips.services.checkpoints import haversine_miles, sample_checkpoints


def test_haversine_one_degree_latitude():
    # 1 degree of latitude is ~69.09 miles
    dist = haversine_miles(40.0, -90.0, 41.0, -90.0)
    assert 68.5 < dist < 69.5


def test_sample_checkpoints_interval_and_eta_interpolation():
    # Straight north line of ~69.1 miles (40.0 -> 41.0 lat)
    coords = [(40.0, -90.0), (40.5, -90.0), (41.0, -90.0)]
    # First half takes 1200s, second half takes 2400s (total 3600s)
    actions = [
        {"offset": 0, "duration": 0},
        {"offset": 1, "duration": 1200},
        {"offset": 2, "duration": 2400},
    ]
    dep = datetime(2026, 12, 11, 12, 0, 0, tzinfo=timezone.utc)

    cps = sample_checkpoints(
        coords=coords,
        actions=actions,
        total_duration_seconds=3600.0,
        departure_time=dep,
        interval_miles=25.0,
    )

    # Expect checkpoints at 0, 25, 50, ~69.1
    assert len(cps) == 4
    assert cps[0].mile_marker == 0.0
    assert cps[0].eta == dep
    assert cps[1].mile_marker == 25.0
    assert cps[2].mile_marker == 50.0
    assert cps[-1].eta == dep + timedelta(seconds=3600)

    # Sum of segment miles equals total distance
    total_seg = sum(cp.segment_miles for cp in cps)
    assert abs(total_seg - cps[-1].mile_marker) < 0.05

    # Because first half is faster (1200s for ~34.5 mi), mile 25 should be < 1200s
    assert cps[1].cumulative_seconds < 1200.0
    # Mile 50 is in the slower second half, so it should be > 1200s
    assert cps[2].cumulative_seconds > 1200.0
