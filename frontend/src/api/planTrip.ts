import type { PlanTripRequest, PlanTripResponse } from "../types/trip";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ||
  (import.meta.env.DEV ? "http://localhost:8000" : "");

export async function planTrip(payload: PlanTripRequest): Promise<PlanTripResponse> {
  const response = await fetch(`${API_BASE_URL}/api/plan-trip`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message =
      (data as { error?: string }).error ||
      `Request failed with status ${response.status}`;
    throw new Error(message);
  }

  return data as PlanTripResponse;
}
