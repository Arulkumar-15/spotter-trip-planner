from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any


EARTH_RADIUS_MILES = 3958.7613


@dataclass(frozen=True)
class CheckpointSample:
    index: int
    lat: float
    lon: float
    mile_marker: float
    segment_miles: float
    cumulative_seconds: float
    eta: datetime


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_MILES * c


def build_polyline_profile(
    coords: list[tuple[float, float]],
    actions: list[dict[str, Any]],
    total_duration_seconds: float,
) -> tuple[list[float], list[float]]:
    """
    Compute cumulative miles and cumulative duration (seconds) at each polyline vertex.
    Uses per-step anchors (vertex offset + step duration) when available to preserve
    per-step speed variations, interpolating by distance between anchors.
    """
    n = len(coords)
    if n == 0:
        return [], []
    if n == 1:
        return [0.0], [0.0]

    cum_miles = [0.0] * n
    for i in range(1, n):
        cum_miles[i] = cum_miles[i - 1] + haversine_miles(
            coords[i - 1][0], coords[i - 1][1], coords[i][0], coords[i][1]
        )

    total_miles = cum_miles[-1]

    # Build (vertex_index, cumulative_duration_seconds) anchors from route step actions.
    anchors: list[tuple[int, float]] = [(0, 0.0)]
    running_sec = 0.0
    for action in actions:
        offset = action.get("offset")
        duration = float(action.get("duration", 0.0))
        running_sec += duration
        if offset is None:
            continue
        idx = max(0, min(n - 1, int(offset)))
        if idx > anchors[-1][0]:
            anchors.append((idx, running_sec))
        elif idx == anchors[-1][0]:
            anchors[-1] = (idx, running_sec)

    # Ensure the final vertex is anchored to total_duration_seconds.
    if anchors[-1][0] < n - 1:
        anchors.append((n - 1, max(running_sec, total_duration_seconds)))
    elif total_duration_seconds > 0:
        anchors[-1] = (n - 1, total_duration_seconds)

    # If actions had zero duration or no intermediate anchors, scale linearly by distance.
    if len(anchors) <= 2 or anchors[-1][1] <= 0:
        if total_miles > 0:
            cum_sec = [(m / total_miles) * total_duration_seconds for m in cum_miles]
        else:
            cum_sec = [0.0] * n
        return cum_miles, cum_sec

    # Normalize anchor durations so final vertex matches total_duration_seconds exactly.
    scale = (
        total_duration_seconds / anchors[-1][1]
        if anchors[-1][1] > 0 and total_duration_seconds > 0
        else 1.0
    )
    scaled_anchors = [(idx, sec * scale) for idx, sec in anchors]

    cum_sec = [0.0] * n
    for a_i in range(len(scaled_anchors) - 1):
        start_idx, start_sec = scaled_anchors[a_i]
        end_idx, end_sec = scaled_anchors[a_i + 1]
        seg_dist = cum_miles[end_idx] - cum_miles[start_idx]
        seg_dur = end_sec - start_sec
        cum_sec[start_idx] = start_sec
        for v in range(start_idx + 1, end_idx + 1):
            if seg_dist > 0:
                frac = (cum_miles[v] - cum_miles[start_idx]) / seg_dist
            else:
                frac = (v - start_idx) / max(1, end_idx - start_idx)
            cum_sec[v] = start_sec + frac * seg_dur

    return cum_miles, cum_sec


def sample_checkpoints(
    coords: list[tuple[float, float]],
    actions: list[dict[str, Any]],
    total_duration_seconds: float,
    departure_time: datetime,
    interval_miles: float,
) -> list[CheckpointSample]:
    """
    Walk the route polyline and emit a checkpoint every `interval_miles`
    (plus origin at mile 0 and destination at the end).
    Each checkpoint's `segment_miles` is the distance from the previous checkpoint,
    so the sum of `segment_miles` across all checkpoints equals total route miles.
    """
    if len(coords) < 2 or interval_miles <= 0:
        return []

    cum_miles, cum_sec = build_polyline_profile(coords, actions, total_duration_seconds)
    total_miles = cum_miles[-1]

    # Build target mile markers: 0, interval, 2*interval, ..., total_miles
    targets: list[float] = [0.0]
    next_mile = float(interval_miles)
    while next_mile < total_miles - 0.1:
        targets.append(next_mile)
        next_mile += float(interval_miles)
    if total_miles > 0.0:
        targets.append(total_miles)

    checkpoints: list[CheckpointSample] = []
    vertex_idx = 0
    prev_mile = 0.0

    for cp_idx, target_mile in enumerate(targets):
        while vertex_idx < len(cum_miles) - 2 and cum_miles[vertex_idx + 1] < target_mile:
            vertex_idx += 1

        m0 = cum_miles[vertex_idx]
        m1 = cum_miles[vertex_idx + 1]
        if m1 > m0:
            frac = max(0.0, min(1.0, (target_mile - m0) / (m1 - m0)))
        else:
            frac = 0.0

        lat = coords[vertex_idx][0] + frac * (coords[vertex_idx + 1][0] - coords[vertex_idx][0])
        lon = coords[vertex_idx][1] + frac * (coords[vertex_idx + 1][1] - coords[vertex_idx][1])
        sec = cum_sec[vertex_idx] + frac * (cum_sec[vertex_idx + 1] - cum_sec[vertex_idx])

        seg_miles = target_mile - prev_mile
        prev_mile = target_mile

        checkpoints.append(
            CheckpointSample(
                index=cp_idx,
                lat=round(lat, 6),
                lon=round(lon, 6),
                mile_marker=round(target_mile, 2),
                segment_miles=round(seg_miles, 2),
                cumulative_seconds=round(sec, 1),
                eta=departure_time + timedelta(seconds=sec),
            )
        )

    return checkpoints
