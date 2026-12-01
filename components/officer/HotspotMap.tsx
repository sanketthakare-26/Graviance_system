"use client";

// Leaflet map of complaints per taluka. Circles sit on taluka centres only (never exact points, so
// sensitive cases stay anonymous). Size = complaints; colour = average breach risk of open cases on a
// validated one-hue ordinal ramp (dataviz check: monotone, single hue, light end >= 2:1 on white).
import "leaflet/dist/leaflet.css";
import { CircleMarker, MapContainer, TileLayer, Tooltip } from "react-leaflet";
import type { Hotspot } from "@/lib/officer-api";
import { riskColor } from "./risk";

export default function HotspotMap({ talukas }: { talukas: Hotspot[] }) {
  const maxTotal = Math.max(1, ...talukas.map((t) => t.total));
  return (
    <MapContainer center={[19.15, 77.6]} zoom={9} scrollWheelZoom={false} className="h-[460px] w-full rounded-2xl"
                  aria-label="Map of complaints by taluka">
      <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
                 url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
      {talukas.map((t) => (
        <CircleMarker key={t.taluka} center={[t.lat, t.lng]}
          radius={t.total ? 8 + 22 * Math.sqrt(t.total / maxTotal) : 5}
          pathOptions={{ color: "#ffffff", weight: 2, fillColor: riskColor(t.open ? t.avg_breach_risk : null), fillOpacity: 0.78 }}>
          <Tooltip>
            <strong>{t.taluka}</strong>
            <br />
            {t.total} complaints · {t.open} open · {t.overdue} overdue
            {t.sensitive ? <><br />{t.sensitive} sensitive (counted, not shown)</> : null}
            {t.avg_breach_risk != null ? <><br />avg breach risk {t.avg_breach_risk.toFixed(2)}</> : null}
            {t.top_categories.length ? <><br />Top: {t.top_categories.map((c) => `${c.name} (${c.count})`).join(", ")}</> : null}
          </Tooltip>
        </CircleMarker>
      ))}
    </MapContainer>
  );
}
