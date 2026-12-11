import { useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { MapboxOverlay } from "@deck.gl/mapbox";
import { HeatmapLayer } from "@deck.gl/aggregation-layers";
import type { HeatmapPoint, PlanTripResponse, RouteCheckpoint } from "../types/trip";
import { RISK_COLORS, ROUTE_COLORS } from "../utils/riskColors";

export interface FocusedCheckpoint {
  checkpoint: RouteCheckpoint;
  routeName: string;
}

interface RouteMapProps {
  trip: PlanTripResponse | null;
  selectedRouteId: string | null;
  focusedCheckpoint: FocusedCheckpoint | null;
  hourOffset: number;
  heatmapVisible: boolean;
}

const BASEMAP_STYLE =
  "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json";

function buildPopupHtml(props: {
  route_name: string;
  mile_marker: number | string;
  eta: string;
  risk_level: string;
  risk_color: string;
  wind_speed_mph: number | string;
  wind_gusts_mph: number | string;
  rain_in: number | string;
  snow_in: number | string;
  load_rule_triggered?: string | null;
  out_of_forecast_window?: boolean | string;
}): string {
  const etaText = props.eta
    ? new Date(props.eta).toLocaleString([], {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "N/A";

  const loadNoteHtml = props.load_rule_triggered
    ? `<div class="popup-note">${props.load_rule_triggered}</div>`
    : "";
  const oowHtml =
    props.out_of_forecast_window === true || props.out_of_forecast_window === "true"
      ? `<div class="popup-warn">Outside forecast window</div>`
      : "";

  return `
    <div class="cp-popup">
      <div class="cp-popup-header">
        <strong>${props.route_name} · Mile ${props.mile_marker}</strong>
        <span class="cp-badge" style="background:${props.risk_color}">${props.risk_level}</span>
      </div>
      <div class="cp-row"><span>ETA</span><strong>${etaText}</strong></div>
      <div class="cp-row"><span>Wind / Gusts</span><strong>${props.wind_speed_mph} / ${props.wind_gusts_mph} mph</strong></div>
      <div class="cp-row"><span>Rain</span><strong>${props.rain_in} in/hr</strong></div>
      <div class="cp-row"><span>Snow</span><strong>${props.snow_in} in/hr</strong></div>
      ${loadNoteHtml}
      ${oowHtml}
    </div>
  `;
}

export function RouteMap({
  trip,
  selectedRouteId,
  focusedCheckpoint,
  hourOffset,
  heatmapVisible,
}: RouteMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const overlayRef = useRef<MapboxOverlay | null>(null);
  const popupRef = useRef<maplibregl.Popup | null>(null);
  const mapLoadedRef = useRef(false);
  const [mapError, setMapError] = useState<string | null>(null);

  // Initialize MapLibre GL + deck.gl overlay once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    let map: maplibregl.Map;
    try {
      map = new maplibregl.Map({
        container: containerRef.current,
        style: BASEMAP_STYLE,
        center: [-96.5, 39.5],
        zoom: 4,
        canvasContextAttributes: {
          antialias: true,
          failIfMajorPerformanceCaveat: false,
        },
      });
    } catch (err) {
      setMapError(
        err instanceof Error
          ? err.message
          : "WebGL is unavailable in this browser. Enable hardware acceleration to view the map."
      );
      return;
    }

    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");

    let overlay: MapboxOverlay | null = null;
    try {
      overlay = new MapboxOverlay({
        interleaved: false,
        layers: [],
      });
      map.addControl(overlay as unknown as maplibregl.IControl);
    } catch {
      // Keep the interactive MapLibre map working even if deck.gl WebGL2 fails
      overlay = null;
    }

    map.on("load", () => {
      mapLoadedRef.current = true;

      map.addSource("routes-source", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });

      map.addSource("checkpoints-source", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });

      map.addSource("endpoints-source", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });

      map.addLayer({
        id: "routes-casing",
        type: "line",
        source: "routes-source",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: {
          "line-color": "#0f172a",
          "line-width": ["case", ["==", ["get", "is_highlighted"], true], 9, 0],
          "line-opacity": 0.18,
        },
      });

      map.addLayer({
        id: "routes-line",
        type: "line",
        source: "routes-source",
        layout: { "line-join": "round", "line-cap": "round" },
        paint: {
          "line-color": ["get", "color"],
          "line-width": ["case", ["==", ["get", "is_highlighted"], true], 5, 3],
          "line-opacity": ["case", ["==", ["get", "is_highlighted"], true], 0.96, 0.55],
        },
      });

      map.addLayer({
        id: "checkpoints-circle",
        type: "circle",
        source: "checkpoints-source",
        paint: {
          "circle-radius": ["case", ["==", ["get", "is_highlighted"], true], 6, 4],
          "circle-color": ["get", "risk_color"],
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": 1.8,
          "circle-opacity": ["case", ["==", ["get", "is_highlighted"], true], 1.0, 0.65],
        },
      });

      map.addLayer({
        id: "endpoints-circle",
        type: "circle",
        source: "endpoints-source",
        paint: {
          "circle-radius": 7.5,
          "circle-color": "#0f172a",
          "circle-stroke-color": "#ffffff",
          "circle-stroke-width": 2.5,
        },
      });

      map.on("mouseenter", "checkpoints-circle", () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", "checkpoints-circle", () => {
        map.getCanvas().style.cursor = "";
      });

      map.on("click", "checkpoints-circle", (e) => {
        const feature = e.features?.[0];
        if (!feature || feature.geometry.type !== "Point") return;
        const props = feature.properties || {};
        const coords = feature.geometry.coordinates as [number, number];

        popupRef.current?.remove();
        popupRef.current = new maplibregl.Popup({ offset: 12 })
          .setLngLat(coords)
          .setHTML(
            buildPopupHtml({
              route_name: props.route_name,
              mile_marker: props.mile_marker,
              eta: props.eta,
              risk_level: props.risk_level,
              risk_color: props.risk_color,
              wind_speed_mph: props.wind_speed_mph,
              wind_gusts_mph: props.wind_gusts_mph,
              rain_in: props.rain_in,
              snow_in: props.snow_in,
              load_rule_triggered: props.load_rule_triggered,
              out_of_forecast_window: props.out_of_forecast_window,
            })
          )
          .addTo(map);
      });
    });

    mapRef.current = map;
    overlayRef.current = overlay;

    return () => {
      popupRef.current?.remove();
      map.remove();
      mapRef.current = null;
      overlayRef.current = null;
      mapLoadedRef.current = false;
    };
  }, []);

  // Fly to a checkpoint when selected from the Dispatch Board table
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !focusedCheckpoint) return;

    const { checkpoint: cp, routeName } = focusedCheckpoint;
    map.flyTo({
      center: [cp.lon, cp.lat],
      zoom: Math.max(map.getZoom(), 7.5),
      duration: 500,
    });

    popupRef.current?.remove();
    popupRef.current = new maplibregl.Popup({ offset: 12 })
      .setLngLat([cp.lon, cp.lat])
      .setHTML(
        buildPopupHtml({
          route_name: routeName,
          mile_marker: cp.mile_marker,
          eta: cp.eta,
          risk_level: cp.risk_level,
          risk_color: RISK_COLORS[cp.risk_level] || "#16a34a",
          wind_speed_mph: cp.weather.wind_speed_mph,
          wind_gusts_mph: cp.weather.wind_gusts_mph,
          rain_in: cp.weather.rain_in,
          snow_in: cp.weather.snow_in,
          load_rule_triggered: cp.load_rule_triggered,
          out_of_forecast_window: cp.out_of_forecast_window,
        })
      )
      .addTo(map);
  }, [focusedCheckpoint]);

  // Update routes & checkpoints GeoJSON whenever trip or selectedRouteId changes
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !trip) return;

    const applyData = () => {
      const highlightId = selectedRouteId || trip.recommended_route_id;

      const orderedRoutes = [...trip.routes].sort((a, b) => {
        const aHi = a.id === highlightId ? 1 : 0;
        const bHi = b.id === highlightId ? 1 : 0;
        return aHi - bHi;
      });

      const routeFeatures = orderedRoutes.map((route) => {
        const origIdx = trip.routes.findIndex((r) => r.id === route.id);
        return {
          type: "Feature" as const,
          properties: {
            id: route.id,
            name: route.name,
            color: ROUTE_COLORS[origIdx % ROUTE_COLORS.length],
            is_highlighted: route.id === highlightId,
          },
          geometry: {
            type: "LineString" as const,
            coordinates: route.geometry,
          },
        };
      });

      const checkpointFeatures = orderedRoutes.flatMap((route) =>
        route.checkpoints.map((cp) => ({
          type: "Feature" as const,
          properties: {
            route_name: route.name,
            mile_marker: cp.mile_marker,
            eta: cp.eta,
            risk_level: cp.risk_level,
            risk_color: RISK_COLORS[cp.risk_level] || "#16a34a",
            wind_speed_mph: cp.weather.wind_speed_mph,
            wind_gusts_mph: cp.weather.wind_gusts_mph,
            rain_in: cp.weather.rain_in,
            snow_in: cp.weather.snow_in,
            load_rule_triggered: cp.load_rule_triggered || "",
            out_of_forecast_window: cp.out_of_forecast_window,
            is_highlighted: route.id === highlightId,
          },
          geometry: {
            type: "Point" as const,
            coordinates: [cp.lon, cp.lat],
          },
        }))
      );

      const endpointsFeatures = [
        {
          type: "Feature" as const,
          properties: { label: trip.origin.label },
          geometry: {
            type: "Point" as const,
            coordinates: [trip.origin.lon, trip.origin.lat],
          },
        },
        {
          type: "Feature" as const,
          properties: { label: trip.destination.label },
          geometry: {
            type: "Point" as const,
            coordinates: [trip.destination.lon, trip.destination.lat],
          },
        },
      ];

      (map.getSource("routes-source") as maplibregl.GeoJSONSource)?.setData({
        type: "FeatureCollection",
        features: routeFeatures,
      });
      (map.getSource("checkpoints-source") as maplibregl.GeoJSONSource)?.setData({
        type: "FeatureCollection",
        features: checkpointFeatures,
      });
      (map.getSource("endpoints-source") as maplibregl.GeoJSONSource)?.setData({
        type: "FeatureCollection",
        features: endpointsFeatures,
      });

      const bounds = new maplibregl.LngLatBounds();
      for (const route of trip.routes) {
        for (const pt of route.geometry) {
          bounds.extend(pt);
        }
      }
      if (!bounds.isEmpty()) {
        map.fitBounds(bounds, {
          padding: { top: 64, bottom: 110, left: 370, right: 370 },
          maxZoom: 11,
          duration: 600,
        });
      }
    };

    if (mapLoadedRef.current) {
      applyData();
    } else {
      map.once("load", applyData);
    }
  }, [trip, selectedRouteId]);

  // Update deck.gl HeatmapLayer purely from in-memory scores[hourOffset]
  useEffect(() => {
    const overlay = overlayRef.current;
    if (!overlay) return;

    if (!trip || !heatmapVisible || trip.heatmap.points.length === 0) {
      overlay.setProps({ layers: [] });
      return;
    }

    const layer = new HeatmapLayer<HeatmapPoint>({
      id: "corridor-risk-heatmap",
      data: trip.heatmap.points,
      getPosition: (d) => [d.lon, d.lat],
      getWeight: (d) => {
        const s = d.scores[hourOffset] ?? 0;
        return s === 0 ? 0.05 : s * 1.5;
      },
      radiusPixels: 55,
      intensity: 1.2,
      threshold: 0.08,
      opacity: 0.52,
      colorRange: [
        [22, 163, 74, 90],
        [234, 179, 8, 160],
        [249, 115, 22, 200],
        [220, 38, 38, 225],
        [126, 34, 206, 245],
      ],
      updateTriggers: {
        getWeight: hourOffset,
      },
    });

    overlay.setProps({ layers: [layer] });
  }, [trip, hourOffset, heatmapVisible]);

  if (mapError) {
    return (
      <div className="map-container map-fallback">
        <div className="board-panel map-fallback-card">
          <strong>Map renderer unavailable in this browser</strong>
          <p>{mapError}</p>
          <p>Enable Hardware Acceleration / WebGL in browser settings to view the interactive map. Route planning and risk comparison still work normally.</p>
        </div>
      </div>
    );
  }

  return <div ref={containerRef} className="map-container" />;
}
