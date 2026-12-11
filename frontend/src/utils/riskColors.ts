import type { RiskLabel } from "../types/trip";

export const RISK_ORDER: RiskLabel[] = [
  "Low",
  "Moderate",
  "High",
  "Severe",
  "No Travel",
];

export const RISK_COLORS: Record<RiskLabel, string> = {
  Low: "#16a34a",
  Moderate: "#eab308",
  High: "#f97316",
  Severe: "#dc2626",
  "No Travel": "#7e22ce",
};

export const ROUTE_COLORS = ["#2563eb", "#0891b2", "#d97706"];

export function formatDuration(seconds: number): string {
  const totalMin = Math.round(seconds / 60);
  const hrs = Math.floor(totalMin / 60);
  const mins = totalMin % 60;
  if (hrs === 0) return `${mins}m`;
  return `${hrs}h ${mins}m`;
}
