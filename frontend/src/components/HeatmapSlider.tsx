import { useEffect, useState } from "react";
import { Flame, Pause, Play } from "lucide-react";

interface HeatmapSliderProps {
  startTimeIso: string;
  maxHours: number;
  hourOffset: number;
  onHourChange: (hour: number) => void;
  visible: boolean;
  onToggleVisible: () => void;
}

const TICKS = [0, 12, 24, 36, 48];

export function HeatmapSlider({
  startTimeIso,
  maxHours,
  hourOffset,
  onHourChange,
  visible,
  onToggleVisible,
}: HeatmapSliderProps) {
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    if (!playing) return;
    const id = window.setInterval(() => {
      onHourChange(hourOffset >= maxHours ? 0 : hourOffset + 1);
    }, 240);
    return () => window.clearInterval(id);
  }, [playing, hourOffset, maxHours, onHourChange]);

  const displayTime = new Date(
    new Date(startTimeIso).getTime() + hourOffset * 3600 * 1000
  ).toLocaleString([], {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });

  return (
    <div className="board-panel heatmap-dock" role="region" aria-label="48-hour risk timeline">
      <button
        type="button"
        className={`dock-toggle ${visible ? "active" : ""}`}
        onClick={onToggleVisible}
        aria-pressed={visible}
      >
        <Flame size={14} />
        <span>Heatmap</span>
      </button>

      <button
        type="button"
        className="icon-btn"
        onClick={() => setPlaying((p) => !p)}
        disabled={!visible}
        aria-label={playing ? "Pause forecast playback" : "Play 48-hour forecast"}
      >
        {playing ? <Pause size={14} /> : <Play size={14} />}
      </button>

      <div className="scrubber-col">
        <input
          type="range"
          className="scrubber-range"
          min={0}
          max={maxHours}
          step={1}
          value={hourOffset}
          disabled={!visible}
          onChange={(e) => onHourChange(Number(e.target.value))}
          aria-label="Forecast hour offset"
        />
        <div className="scrubber-ticks tabular" aria-hidden="true">
          {TICKS.map((t) => (
            <span key={t}>+{t}h</span>
          ))}
        </div>
      </div>

      <div className="dock-readout tabular">
        <strong>+{hourOffset}h</strong>
        <span>{displayTime}</span>
      </div>
    </div>
  );
}
