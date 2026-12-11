import { useState, type FormEvent } from "react";
import { ArrowUpDown, ChevronUp, ChevronDown, Navigation } from "lucide-react";
import type { PlanTripRequest } from "../types/trip";

interface TripFormProps {
  onSubmit: (req: PlanTripRequest) => void;
  loading: boolean;
  hasTrip: boolean;
}

const WEIGHT_PRESETS = [25000, 35000, 42000, 60000] as const;
const INTERVALS = [10, 25, 50] as const;

function getDefaultLocalDateTime(): string {
  const now = new Date();
  now.setMinutes(0, 0, 0);
  now.setHours(now.getHours() + 1);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T${pad(
    now.getHours()
  )}:${pad(now.getMinutes())}`;
}

export function TripForm({ onSubmit, loading, hasTrip }: TripFormProps) {
  const [origin, setOrigin] = useState("Chicago, IL");
  const [destination, setDestination] = useState("Denver, CO");
  const [departureLocal, setDepartureLocal] = useState(getDefaultLocalDateTime);
  const [loadWeight, setLoadWeight] = useState(42000);
  const [interval, setInterval] = useState<10 | 25 | 50>(25);
  const [collapsed, setCollapsed] = useState(false);

  const handleSwap = () => {
    setOrigin(destination);
    setDestination(origin);
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!origin.trim() || !destination.trim()) return;
    onSubmit({
      origin: origin.trim(),
      destination: destination.trim(),
      departure_time: new Date(departureLocal).toISOString(),
      load_weight_lb: Number(loadWeight),
      checkpoint_interval_miles: interval,
    });
  };

  return (
    <section className="board-panel composer-panel" aria-label="Trip planner">
      <div className="panel-header">
        <div className="brand-lockup">
          <Navigation size={15} strokeWidth={2.2} />
          <h1>Spotter</h1>
          <span className="brand-sep" aria-hidden="true" />
          <span className="brand-role">Route Risk Board</span>
        </div>
        {hasTrip && (
          <button
            type="button"
            className="icon-btn"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Expand trip form" : "Collapse trip form"}
            title={collapsed ? "Expand trip form" : "Collapse trip form"}
          >
            {collapsed ? <ChevronDown size={15} /> : <ChevronUp size={15} />}
          </button>
        )}
      </div>

      {collapsed ? (
        <div className="collapsed-summary">
          <span className="collapsed-route">
            {origin} → {destination}
          </span>
          <span className="collapsed-meta tabular">
            {(loadWeight / 1000).toFixed(0)}k lb · {interval} mi
          </span>
        </div>
      ) : (
        <form className="composer-form" onSubmit={handleSubmit}>
          <div className="od-group">
            <div className="od-inputs">
              <label className="inline-field">
                <span className="field-label">From</span>
                <input
                  type="text"
                  value={origin}
                  onChange={(e) => setOrigin(e.target.value)}
                  placeholder="Origin city or address"
                  required
                />
              </label>
              <div className="od-divider" />
              <label className="inline-field">
                <span className="field-label">To</span>
                <input
                  type="text"
                  value={destination}
                  onChange={(e) => setDestination(e.target.value)}
                  placeholder="Destination city or address"
                  required
                />
              </label>
            </div>
            <button
              type="button"
              className="swap-btn"
              onClick={handleSwap}
              aria-label="Swap origin and destination"
              title="Swap origin and destination"
            >
              <ArrowUpDown size={14} />
            </button>
          </div>

          <label className="control-block">
            <span className="control-label">Departure</span>
            <input
              type="datetime-local"
              className="text-input tabular"
              value={departureLocal}
              onChange={(e) => setDepartureLocal(e.target.value)}
              required
            />
          </label>

          <div className="control-block">
            <div className="control-label-row">
              <span className="control-label">Gross Load (lb)</span>
              <span className="control-hint tabular">
                {loadWeight > 40000
                  ? ">40k wind rule active"
                  : loadWeight > 30000
                    ? ">30k wind rule active"
                    : "Standard wind rules"}
              </span>
            </div>
            <div className="weight-row">
              <input
                type="number"
                className="text-input tabular weight-input"
                min={1000}
                max={160000}
                step={500}
                value={loadWeight}
                onChange={(e) => setLoadWeight(Number(e.target.value))}
                required
              />
              <div className="segmented" role="group" aria-label="Load weight presets">
                {WEIGHT_PRESETS.map((w) => (
                  <button
                    key={w}
                    type="button"
                    className={`seg-btn tabular ${loadWeight === w ? "active" : ""}`}
                    onClick={() => setLoadWeight(w)}
                  >
                    {w / 1000}k
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="control-block">
            <span className="control-label">Checkpoint Interval</span>
            <div className="segmented full" role="group" aria-label="Checkpoint interval">
              {INTERVALS.map((val) => (
                <button
                  key={val}
                  type="button"
                  className={`seg-btn tabular ${interval === val ? "active" : ""}`}
                  onClick={() => setInterval(val)}
                >
                  {val} mi
                </button>
              ))}
            </div>
          </div>

          <button type="submit" className="btn-primary" disabled={loading}>
            {loading ? "Analyzing Routes & Weather…" : "Plan Route"}
          </button>
        </form>
      )}
    </section>
  );
}
