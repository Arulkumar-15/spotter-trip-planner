import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { PlanTripResponse } from "../types/trip";
import { RISK_COLORS, ROUTE_COLORS } from "../utils/riskColors";
import type { FocusedCheckpoint } from "./RouteMap";

interface LeafletFallbackMapProps {
  trip: PlanTripResponse | null;
  selectedRouteId: string | null;
  focusedCheckpoint: FocusedCheckpoint | null;
  hourOffset: number;
  heatmapVisible: boolean;
}

const SCORE_COLORS = ["#16a34a", "#eab308", "#f97316", "#dc2626", "#7e22ce"];

export function LeafletFallbackMap({
  trip,
  selectedRouteId,
  focusedCheckpoint,
  hourOffset,
  heatmapVisible,
}: LeafletFallbackMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const routeLayerRef = useRef<L.LayerGroup | null>(null);
  const heatLayerRef = useRef<L.LayerGroup | null>(null);
  const canvasRendererRef = useRef<L.Canvas | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [39.5, -96.5],
      zoom: 4,
      zoomControl: false,
    });

    L.control.zoom({ position: "bottomright" }).addTo(map);

    L.tileLayer("https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png", {
      attribution: "&copy; OpenStreetMap &copy; CARTO",
      maxZoom: 19,
    }).addTo(map);

    canvasRendererRef.current = L.canvas({ padding: 0.5 });
    heatLayerRef.current = L.layerGroup().addTo(map);
    routeLayerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
      routeLayerRef.current = null;
      heatLayerRef.current = null;
    };
  }, []);

  // Render routes & checkpoints
  useEffect(() => {
    const map = mapRef.current;
    const layer = routeLayerRef.current;
    if (!map || !layer) return;

    layer.clearLayers();
    if (!trip) return;

    const highlightId = selectedRouteId || trip.recommended_route_id;
    const orderedRoutes = [...trip.routes].sort((a, b) => {
      return (a.id === highlightId ? 1 : 0) - (b.id === highlightId ? 1 : 0);
    });

    const allLatLngs: L.LatLngExpression[] = [];

    for (const route of orderedRoutes) {
      const origIdx = trip.routes.findIndex((r) => r.id === route.id);
      const color = ROUTE_COLORS[origIdx % ROUTE_COLORS.length];
      const isHi = route.id === highlightId;
      const latlngs: L.LatLngExpression[] = route.geometry.map(([lon, lat]) => [lat, lon]);
      allLatLngs.push(...latlngs);

      if (isHi) {
        L.polyline(latlngs, {
          color: "#0f172a",
          weight: 9,
          opacity: 0.16,
          renderer: canvasRendererRef.current ?? undefined,
        }).addTo(layer);
      }

      L.polyline(latlngs, {
        color,
        weight: isHi ? 5 : 3,
        opacity: isHi ? 0.95 : 0.55,
        renderer: canvasRendererRef.current ?? undefined,
      }).addTo(layer);

      for (const cp of route.checkpoints) {
        const riskColor = RISK_COLORS[cp.risk_level] || "#16a34a";
        const etaText = new Date(cp.eta).toLocaleString([], {
          month: "short",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
        });

        const loadNoteHtml = cp.load_rule_triggered
          ? `<div class="popup-note">${cp.load_rule_triggered}</div>`
          : "";
        const oowHtml = cp.out_of_forecast_window
          ? `<div class="popup-warn">Outside forecast window</div>`
          : "";

        L.circleMarker([cp.lat, cp.lon], {
          radius: isHi ? 6 : 4,
          fillColor: riskColor,
          color: "#ffffff",
          weight: 1.8,
          fillOpacity: isHi ? 1 : 0.65,
          renderer: canvasRendererRef.current ?? undefined,
        })
          .bindPopup(
            `<div class="cp-popup">
              <div class="cp-popup-header">
                <strong>${route.name} · Mile ${cp.mile_marker}</strong>
                <span class="cp-badge" style="background:${riskColor}">${cp.risk_level}</span>
              </div>
              <div class="cp-row"><span>ETA</span><strong>${etaText}</strong></div>
              <div class="cp-row"><span>Wind / Gusts</span><strong>${cp.weather.wind_speed_mph} / ${cp.weather.wind_gusts_mph} mph</strong></div>
              <div class="cp-row"><span>Rain</span><strong>${cp.weather.rain_in} in/hr</strong></div>
              <div class="cp-row"><span>Snow</span><strong>${cp.weather.snow_in} in/hr</strong></div>
              ${loadNoteHtml}
              ${oowHtml}
            </div>`
          )
          .addTo(layer);
      }
    }

    // Origin & destination pins
    for (const pt of [trip.origin, trip.destination]) {
      L.circleMarker([pt.lat, pt.lon], {
        radius: 7.5,
        fillColor: "#0f172a",
        color: "#ffffff",
        weight: 2.5,
        fillOpacity: 1,
      }).addTo(layer);
    }

    if (allLatLngs.length > 0) {
      map.fitBounds(L.latLngBounds(allLatLngs), {
        paddingTopLeft: [370, 64],
        paddingBottomRight: [370, 110],
        maxZoom: 11,
      });
    }
  }, [trip, selectedRouteId]);

  // Render 0-48h heatmap purely in memory on Canvas
  useEffect(() => {
    const heatLayer = heatLayerRef.current;
    if (!heatLayer) return;

    heatLayer.clearLayers();
    if (!trip || !heatmapVisible || trip.heatmap.points.length === 0) return;

    for (const pt of trip.heatmap.points) {
      const score = pt.scores[hourOffset] ?? 0;
      const color = SCORE_COLORS[Math.min(4, Math.max(0, score))];
      L.circle([pt.lat, pt.lon], {
        radius: score === 0 ? 18000 : 28000,
        stroke: false,
        fillColor: color,
        fillOpacity: score === 0 ? 0.1 : 0.28 + score * 0.06,
        renderer: canvasRendererRef.current ?? undefined,
        interactive: false,
      }).addTo(heatLayer);
    }
  }, [trip, hourOffset, heatmapVisible]);

  // Fly to focused checkpoint from Dispatch Board table
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !focusedCheckpoint) return;
    const { checkpoint: cp } = focusedCheckpoint;
    map.flyTo([cp.lat, cp.lon], Math.max(map.getZoom(), 7), { duration: 0.5 });
  }, [focusedCheckpoint]);

  return <div ref={containerRef} className="map-container" />;
}
