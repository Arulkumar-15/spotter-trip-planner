import { useState } from "react";
import { AlertTriangle, CheckCircle2, Clock, Route as RouteIcon } from "lucide-react";
import type { PlanTripResponse, RouteCheckpoint } from "../types/trip";
import {
  formatDuration,
  RISK_COLORS,
  RISK_ORDER,
  ROUTE_COLORS,
} from "../utils/riskColors";

interface RouteSummaryPanelProps {
  trip: PlanTripResponse;
  selectedRouteId: string | null;
  onSelectRoute: (routeId: string) => void;
  onFocusCheckpoint: (cp: RouteCheckpoint, routeName: string) => void;
}

export function RouteSummaryPanel({
  trip,
  selectedRouteId,
  onSelectRoute,
  onFocusCheckpoint,
}: RouteSummaryPanelProps) {
  const [activeTab, setActiveTab] = useState<"routes" | "checkpoints">("routes");

  const activeRoute =
    trip.routes.find((r) => r.id === (selectedRouteId || trip.recommended_route_id)) ||
    trip.routes[0];

  return (
    <aside className="board-panel dispatch-board" aria-label="Route comparison board">
      <div className="panel-header">
        <div className="segmented" role="tablist" aria-label="Board view">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "routes"}
            className={`seg-btn ${activeTab === "routes" ? "active" : ""}`}
            onClick={() => setActiveTab("routes")}
          >
            Routes ({trip.routes.length})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "checkpoints"}
            className={`seg-btn ${activeTab === "checkpoints" ? "active" : ""}`}
            onClick={() => setActiveTab("checkpoints")}
          >
            Checkpoints ({activeRoute?.checkpoints.length ?? 0})
          </button>
        </div>
      </div>

      <div className="decision-strip">
        <CheckCircle2 size={15} className="decision-icon" />
        <p>{trip.recommendation_reason}</p>
      </div>

      {activeTab === "routes" ? (
        <div className="board-scroll route-list">
          {trip.routes.map((route, idx) => {
            const color = ROUTE_COLORS[idx % ROUTE_COLORS.length];
            const isSelected = (selectedRouteId || trip.recommended_route_id) === route.id;
            const totalMiles = Math.max(route.distance_miles, 0.1);

            return (
              <div
                key={route.id}
                className={`route-row ${isSelected ? "selected" : ""}`}
                onClick={() => onSelectRoute(route.id)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") onSelectRoute(route.id);
                }}
              >
                <div className="route-row-top">
                  <div className="route-id-group">
                    <span className="route-bar-accent" style={{ background: color }} />
                    <strong>{route.name}</strong>
                    {route.is_recommended && (
                      <span className="rec-tag">Best</span>
                    )}
                  </div>
                  <span className="risk-index tabular">
                    Avg <strong>{route.summary.avg_risk_score.toFixed(2)}</strong>
                  </span>
                </div>

                <div className="route-metrics tabular">
                  <span>
                    <RouteIcon size={12} /> {route.distance_miles.toFixed(1)} mi
                  </span>
                  <span>
                    <Clock size={12} /> {formatDuration(route.duration_seconds)}
                  </span>
                  <span>{route.checkpoints.length} pts</span>
                </div>

                {route.summary.has_no_travel && (
                  <div className="alert-row danger">
                    <AlertTriangle size={13} />
                    <span>
                      No Travel: {route.summary.miles_by_level["No Travel"]} mi
                    </span>
                  </div>
                )}

                {route.summary.out_of_forecast_checkpoints > 0 && (
                  <div className="alert-row warn">
                    <AlertTriangle size={13} />
                    <span>
                      {route.summary.out_of_forecast_checkpoints} pt(s) past forecast
                    </span>
                  </div>
                )}

                <div className="risk-meter" aria-label="Miles by risk level">
                  {RISK_ORDER.map((lvl) => {
                    const miles = route.summary.miles_by_level[lvl] || 0;
                    if (miles <= 0) return null;
                    return (
                      <div
                        key={lvl}
                        style={{
                          width: `${(miles / totalMiles) * 100}%`,
                          background: RISK_COLORS[lvl],
                        }}
                        title={`${lvl}: ${miles} mi`}
                      />
                    );
                  })}
                </div>

                <div className="risk-breakdown tabular">
                  {RISK_ORDER.map((lvl) => {
                    const miles = route.summary.miles_by_level[lvl] || 0;
                    return (
                      <div key={lvl} className="risk-cell">
                        <span
                          className="risk-dot"
                          style={{ background: RISK_COLORS[lvl] }}
                        />
                        <span className="risk-cell-label">{lvl}</span>
                        <span className="risk-cell-val">{miles}</span>
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="board-scroll cp-table-wrap">
          <div className="cp-table-head">
            <span>Mile</span>
            <span>ETA</span>
            <span>Gusts</span>
            <span>Precip</span>
            <span>Risk</span>
          </div>
          {activeRoute?.checkpoints.map((cp) => {
            const etaShort = new Date(cp.eta).toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit",
            });
            const precip =
              cp.weather.snow_in > 0
                ? `${cp.weather.snow_in}"❄`
                : cp.weather.rain_in > 0
                  ? `${cp.weather.rain_in}"`
                  : "—";

            return (
              <button
                key={cp.index}
                type="button"
                className="cp-table-row tabular"
                onClick={() => onFocusCheckpoint(cp, activeRoute.name)}
              >
                <span className="cp-mile">{cp.mile_marker.toFixed(0)}</span>
                <span className="cp-eta">{etaShort}</span>
                <span>{cp.weather.wind_gusts_mph} mph</span>
                <span>{precip}</span>
                <span
                  className="cp-risk-pill"
                  style={{ background: RISK_COLORS[cp.risk_level] }}
                >
                  {cp.risk_level}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </aside>
  );
}
