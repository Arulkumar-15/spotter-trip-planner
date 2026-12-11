export type RiskLabel = "Low" | "Moderate" | "High" | "Severe" | "No Travel";

export interface PlanTripRequest {
  origin: string;
  destination: string;
  departure_time: string;
  load_weight_lb: number;
  checkpoint_interval_miles: 10 | 25 | 50;
}

export interface GeocodedPlace {
  query: string;
  label: string;
  lat: number;
  lon: number;
}

export interface CheckpointWeather {
  forecast_time: string | null;
  wind_speed_mph: number;
  wind_gusts_mph: number;
  rain_in: number;
  snow_in: number;
}

export interface RouteCheckpoint {
  index: number;
  lat: number;
  lon: number;
  mile_marker: number;
  segment_miles: number;
  eta: string;
  weather: CheckpointWeather;
  risk_score: number;
  risk_level: RiskLabel;
  load_rule_triggered: string | null;
  out_of_forecast_window: boolean;
}

export interface RouteSummary {
  miles_by_level: Record<RiskLabel, number>;
  avg_risk_score: number;
  has_no_travel: boolean;
  out_of_forecast_checkpoints: number;
}

export interface PlannedRoute {
  id: string;
  name: string;
  distance_miles: number;
  duration_seconds: number;
  geometry: [number, number][]; // [lon, lat]
  checkpoints: RouteCheckpoint[];
  summary: RouteSummary;
  is_recommended: boolean;
}

export interface HeatmapPoint {
  lat: number;
  lon: number;
  scores: number[]; // length 49 (hours 0..48)
}

export interface HeatmapData {
  start_time: string;
  hours: number;
  points: HeatmapPoint[];
}

export interface PlanTripResponse {
  origin: GeocodedPlace;
  destination: GeocodedPlace;
  departure_time: string;
  load_weight_lb: number;
  checkpoint_interval_miles: number;
  recommended_route_id: string;
  recommendation_reason: string;
  routes: PlannedRoute[];
  heatmap: HeatmapData;
}
