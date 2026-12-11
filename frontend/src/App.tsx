import { useState } from "react";
import { planTrip } from "./api/planTrip";
import { HeatmapSlider } from "./components/HeatmapSlider";
import { RouteMap, type FocusedCheckpoint } from "./components/RouteMap";
import { RouteSummaryPanel } from "./components/RouteSummaryPanel";
import { TripForm } from "./components/TripForm";
import type { PlanTripRequest, PlanTripResponse, RouteCheckpoint } from "./types/trip";
import { RISK_COLORS, RISK_ORDER } from "./utils/riskColors";

export function App() {
  const [trip, setTrip] = useState<PlanTripResponse | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string | null>(null);
  const [focusedCheckpoint, setFocusedCheckpoint] = useState<FocusedCheckpoint | null>(null);
  const [hourOffset, setHourOffset] = useState(0);
  const [heatmapVisible, setHeatmapVisible] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handlePlanTrip = async (req: PlanTripRequest) => {
    setLoading(true);
    setError(null);
    setFocusedCheckpoint(null);
    try {
      const result = await planTrip(req);
      setTrip(result);
      setSelectedRouteId(result.recommended_route_id);
      setHourOffset(0);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to plan trip.");
    } finally {
      setLoading(false);
    }
  };

  const handleFocusCheckpoint = (checkpoint: RouteCheckpoint, routeName: string) => {
    setFocusedCheckpoint({ checkpoint, routeName });
  };

  return (
    <div className="board-viewport">
      <RouteMap
        trip={trip}
        selectedRouteId={selectedRouteId}
        focusedCheckpoint={focusedCheckpoint}
        hourOffset={hourOffset}
        heatmapVisible={heatmapVisible}
      />

      <div className="floating-left">
        <TripForm
          onSubmit={handlePlanTrip}
          loading={loading}
          hasTrip={trip !== null}
        />
        {error && (
          <div className="board-panel error-toast" role="alert">
            {error}
          </div>
        )}
      </div>

      <div className="board-panel risk-scale" aria-label="Risk level scale">
        {RISK_ORDER.map((lvl) => (
          <span key={lvl} className="scale-item">
            <span className="risk-dot" style={{ background: RISK_COLORS[lvl] }} />
            <span>{lvl}</span>
          </span>
        ))}
      </div>

      {trip && (
        <RouteSummaryPanel
          trip={trip}
          selectedRouteId={selectedRouteId}
          onSelectRoute={(id) => {
            setSelectedRouteId(id);
            setFocusedCheckpoint(null);
          }}
          onFocusCheckpoint={handleFocusCheckpoint}
        />
      )}

      {trip && trip.heatmap.points.length > 0 && (
        <HeatmapSlider
          startTimeIso={trip.heatmap.start_time}
          maxHours={trip.heatmap.hours}
          hourOffset={hourOffset}
          onHourChange={setHourOffset}
          visible={heatmapVisible}
          onToggleVisible={() => setHeatmapVisible((v) => !v)}
        />
      )}
    </div>
  );
}

export default App;
