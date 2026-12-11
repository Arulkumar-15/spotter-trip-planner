from trips.services.risk import (
    RiskLevel,
    classify_conditions,
    classify_rain,
    classify_snow,
    classify_wind,
    recommend_routes,
    summarize_route_risk,
)


def test_base_wind_classification():
    assert classify_wind(10.0, 20000.0)[0] == RiskLevel.LOW
    assert classify_wind(25.0, 20000.0)[0] == RiskLevel.MODERATE
    assert classify_wind(34.0, 20000.0)[0] == RiskLevel.HIGH
    assert classify_wind(42.0, 20000.0)[0] == RiskLevel.SEVERE
    assert classify_wind(55.0, 10000.0)[0] == RiskLevel.NO_TRAVEL


def test_wind_load_weight_rules():
    # >= 55 mph is No Travel for any load
    level, note = classify_wind(55.0, 5000.0)
    assert level == RiskLevel.NO_TRAVEL
    assert note is not None

    # 45-54 mph and > 30,000 lb -> No Travel
    level, note = classify_wind(48.0, 30001.0)
    assert level == RiskLevel.NO_TRAVEL
    assert "30,000" in (note or "")

    # 45-54 mph and <= 30,000 lb -> Severe (not escalated to No Travel)
    level, note = classify_wind(48.0, 30000.0)
    assert level == RiskLevel.SEVERE
    assert note is None

    # 35-44 mph and > 40,000 lb -> Severe
    level, note = classify_wind(38.0, 40001.0)
    assert level == RiskLevel.SEVERE
    assert "40,000" in (note or "")

    # 35-44 mph and <= 40,000 lb -> High (for 35-39 mph)
    level, note = classify_wind(38.0, 40000.0)
    assert level == RiskLevel.HIGH
    assert note is None


def test_rain_and_snow_thresholds():
    assert classify_rain(0.05) == RiskLevel.LOW
    assert classify_rain(0.15) == RiskLevel.MODERATE
    assert classify_rain(0.35) == RiskLevel.HIGH
    assert classify_rain(0.75) == RiskLevel.SEVERE
    assert classify_rain(1.2) == RiskLevel.NO_TRAVEL

    assert classify_snow(0.1) == RiskLevel.LOW
    assert classify_snow(0.5) == RiskLevel.MODERATE
    assert classify_snow(1.0) == RiskLevel.HIGH
    assert classify_snow(2.0) == RiskLevel.SEVERE
    assert classify_snow(2.5) == RiskLevel.NO_TRAVEL


def test_classify_conditions_takes_worst_of_three():
    cond = classify_conditions(
        wind_mph=15.0,  # Low
        rain_in=0.4,  # High
        snow_in=2.6,  # No Travel
        load_weight_lb=25000.0,
    )
    assert cond.level == RiskLevel.NO_TRAVEL
    assert cond.label == "No Travel"
    assert cond.wind_level == RiskLevel.LOW
    assert cond.rain_level == RiskLevel.HIGH
    assert cond.snow_level == RiskLevel.NO_TRAVEL


def test_summarize_route_risk_attributes_segment_miles():
    checkpoints = [
        {"segment_miles": 0.0, "risk_score": int(RiskLevel.LOW)},
        {"segment_miles": 25.0, "risk_score": int(RiskLevel.MODERATE)},
        {"segment_miles": 25.0, "risk_score": int(RiskLevel.SEVERE)},
        {"segment_miles": 50.0, "risk_score": int(RiskLevel.LOW)},
    ]
    summary = summarize_route_risk(checkpoints)
    assert summary["miles_by_level"]["Low"] == 50.0
    assert summary["miles_by_level"]["Moderate"] == 25.0
    assert summary["miles_by_level"]["Severe"] == 25.0
    assert summary["miles_by_level"]["No Travel"] == 0.0
    assert summary["has_no_travel"] is False
    # Weighted avg: (25*1 + 25*3 + 50*0) / 100 = 1.0
    assert summary["avg_risk_score"] == 1.0


def _make_route(
    rid: str,
    name: str,
    no_travel: float = 0.0,
    severe: float = 0.0,
    high: float = 0.0,
    avg: float = 0.0,
    duration: int = 3600,
):
    return {
        "id": rid,
        "name": name,
        "duration_seconds": duration,
        "summary": {
            "miles_by_level": {
                "Low": 100.0,
                "Moderate": 0.0,
                "High": high,
                "Severe": severe,
                "No Travel": no_travel,
            },
            "avg_risk_score": avg,
        },
    }


def test_recommendation_sort_order():
    # 1. No Travel miles wins over everything
    r1 = _make_route("r1", "Route 1", no_travel=10.0, severe=0.0, duration=1000)
    r2 = _make_route("r2", "Route 2", no_travel=0.0, severe=50.0, duration=9000)
    rec_id, reason = recommend_routes([r1, r2])
    assert rec_id == "r2"
    assert "No Travel" in reason

    # 2. Severe miles tie-breaker
    r1 = _make_route("r1", "Route 1", severe=12.0, duration=1000)
    r2 = _make_route("r2", "Route 2", severe=0.0, high=40.0, duration=5000)
    rec_id, reason = recommend_routes([r1, r2])
    assert rec_id == "r2"
    assert "Severe" in reason

    # 3. High miles tie-breaker
    r1 = _make_route("r1", "Route 1", high=25.0)
    r2 = _make_route("r2", "Route 2", high=10.0)
    rec_id, reason = recommend_routes([r1, r2])
    assert rec_id == "r2"
    assert "High-risk" in reason

    # 4. Average risk score tie-breaker
    r1 = _make_route("r1", "Route 1", avg=1.4)
    r2 = _make_route("r2", "Route 2", avg=0.8)
    rec_id, reason = recommend_routes([r1, r2])
    assert rec_id == "r2"
    assert "average risk" in reason

    # 5. Shortest duration tie-breaker
    r1 = _make_route("r1", "Route 1", avg=0.5, duration=7200)
    r2 = _make_route("r2", "Route 2", avg=0.5, duration=5400)
    rec_id, reason = recommend_routes([r1, r2])
    assert rec_id == "r2"
    assert "faster" in reason
