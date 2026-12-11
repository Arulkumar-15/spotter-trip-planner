# Spotter — Truck Weather Risk Planner

A full-stack trip planner that evaluates up to 3 alternative truck routes against hourly weather forecasts at each checkpoint's exact ETA, applies truck load-weight wind rules, recommends the safest route with an explicit explanation, and renders a smooth 0–48h WebGL risk heatmap.

## Architecture & Stack

- **Backend**: Django 5 + Django REST Framework (`POST /api/plan-trip`, `GET /api/health`)
- **Routing & Geocoding**: OpenRouteService (free HeiGIT account, no credit card): Geocoding (`/geocode/search`) and truck routing (`/v2/directions/driving-hgv/geojson` with `vehicle_type=hgv`, weight restriction from the load, and up to 2 alternatives)
- **Weather**: Open-Meteo Hourly Forecast API (free, no key; batched multi-coordinate requests with `wind_speed_unit=mph` and `precipitation_unit=inch`)
- **Frontend**: React 18 + Vite + TypeScript + MapLibre GL + deck.gl (`MapboxOverlay` + `HeatmapLayer`)
- **Deployment**: Backend on Render (`render.yaml` / `backend/Procfile`), Frontend on Vercel (`frontend/vercel.json`)

## Getting an API Key

Routing and geocoding use OpenRouteService (ORS). No credit card is required.

1. Sign up at [openrouteservice.org](https://openrouteservice.org/dev/#/signup) (HeiGIT account).
2. Open the account dashboard and copy the API key. Copy it with the dashboard's copy button, not by hand.
3. Put it in `backend/.env`:

```env
ORS_API_KEY=your-key-here
```

The free Standard plan allows 2,000 directions requests/day (40/min) and 3,000 geocoding requests/day (100/min).

## Local Setup

### 1. Backend (Django + DRF)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Add your ORS_API_KEY to backend/.env (see "Getting an API key" below)
python manage.py runserver 8000
```

Run backend unit tests:

```bash
cd backend
.venv/bin/pytest -v
```

### 2. Frontend (React + Vite)

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Open `http://localhost:5173`.

## API Contract

### `POST /api/plan-trip`

Request body:

```json
{
  "origin": "Chicago, IL",
  "destination": "Denver, CO",
  "departure_time": "2026-12-11T14:00:00Z",
  "load_weight_lb": 42000,
  "checkpoint_interval_miles": 25
}
```

Response includes:
- `origin` / `destination`: geocoded coordinates and labels
- `recommended_route_id` and `recommendation_reason`
- `routes`: up to 3 routes with GeoJSON `[lon, lat]` geometry, `checkpoints` (ETA, weather, risk score/level, load-rule notes), and `summary` (`miles_by_level`, `avg_risk_score`, `has_no_travel`, `out_of_forecast_checkpoints`)
- `heatmap`: precomputed 0–48h risk score arrays (`scores[0..48]`) per buffered corridor grid point so the frontend slider re-renders purely from memory without network calls.

## Risk Classification & Recommendation Logic

### Risk Levels

- `Low` (0)
- `Moderate` (1)
- `High` (2)
- `Severe` (3)
- `No Travel` (4)

Each checkpoint's risk level is the **worst** of wind, rain, and snow:

- **Wind (mph, using `wind_gusts_10m`)**:
  - Base thresholds: `< 20` Low, `20–29` Moderate, `30–39` High, `40–54` Severe, `>= 55` No Travel
  - **Load-weight overrides**:
    - `>= 55 mph` -> **No Travel** (any load)
    - `45–54 mph` and `> 30,000 lb` -> **No Travel**
    - `35–44 mph` and `> 40,000 lb` -> **Severe**
- **Rain (`rain + showers`, inches/hr)**: `< 0.10` Low, `0.10–0.29` Moderate, `0.30–0.59` High, `0.60–0.99` Severe, `>= 1.00` No Travel
- **Snow (`snowfall`, inches/hr)**: `< 0.25` Low, `0.25–0.74` Moderate, `0.75–1.49` High, `1.50–2.49` Severe, `>= 2.50` No Travel

### Segment Attribution & Recommendation Order

Each checkpoint represents the segment from the previous checkpoint (`segment_miles`), so the sum of `miles_by_level` equals the route's total distance. Routes are ranked by:

1. Fewest **No Travel** miles
2. Fewest **Severe** miles
3. Fewest **High** miles
4. Lowest distance-weighted **average risk score** (`0.00–4.00`)
5. Shortest **duration**

## Key Assumptions

1. **No Travel ranked ahead of Severe**: Routes with any `No Travel` miles are always ranked behind routes with `0` `No Travel` miles.
2. **Wind gusts vs. sustained wind**: Risk classification uses `wind_gusts_10m` because sudden gusts pose the primary rollover hazard for high-profile commercial trucks. Both sustained wind (`wind_speed_10m`) and gusts (`wind_gusts_10m`) are displayed in checkpoint popups.
3. **Precipitation**: Hourly rain is computed as `rain + showers` (inches/hr); snowfall uses `snowfall` (inches/hr).
4. **Forecast horizon**: Open-Meteo provides up to 16 days of hourly forecasts. Any checkpoint whose ETA falls outside the available forecast window is flagged (`out_of_forecast_window: true`) and surfaced as a warning on the route card and popup.
5. **Load weight**: The gross load weight (lb converted to metric tons) is sent as the ORS HGV `weight` restriction, so ORS avoids roads whose weight limits the truck would exceed.
6. **Travel time**: ORS durations are the profile's free-flow estimates. Unlike the earlier HERE plan, they are not departure-time traffic, so ETAs are `departure_time + route duration`.
7. **Alternatives**: ORS only builds native alternative routes for trips up to about 100 km (error 2004). For longer trips, the backend builds corridors itself:
   - It requests the direct truck route.
   - It adds two detour routes through waypoints placed on each side of the straight line, offset by 12% of the trip length (clamped to 40-120 miles). The waypoints are snapped to the nearest road with ORS `radiuses: -1`.
   - Any detour that overlaps an existing route (over 80% of sampled points within 3 miles) or that ORS cannot route is dropped. The UI then shows fewer than 3 routes.
   - Each plan makes up to 4 routing calls (one failed native-alternatives attempt, the direct route, and two detours), plus 2 geocoding calls.
