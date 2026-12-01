"use client";

import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { officerApi, type Hotspot } from "@/lib/officer-api";
import { NO_OPEN, RISK_STEPS } from "./risk";
import { Card, ErrorNote, field } from "./ui";

// Leaflet touches `window`, so the map renders only in the browser.
const HotspotMap = dynamic(() => import("./HotspotMap"), { ssr: false, loading: () => <div className="h-[460px] rounded-2xl bg-white" /> });

export function MapPanel() {
  const [days, setDays] = useState(30);
  const [data, setData] = useState<Hotspot[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    officerApi.hotspots(days).then((r) => setData(r.talukas)).catch((e) => setError(e.message));
  }, [days]);

  const rows = [...(data ?? [])].sort((a, b) => b.total - a.total);
  return (
    <div className="space-y-4">
      <Card title="Hotspot map"
        right={
          <label className="flex items-center gap-2 text-xs text-muted">
            Period
            <select className={`${field} w-32`} value={days} onChange={(e) => setDays(Number(e.target.value))}>
              {[1, 7, 30, 90, 365].map((d) => <option key={d} value={d}>last {d} day{d > 1 ? "s" : ""}</option>)}
            </select>
          </label>
        }>
        <ErrorNote error={error} />
        {data && <HotspotMap talukas={data} />}
        <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-ink" aria-label="Legend">
          <span className="font-semibold">Circle size = complaints · colour = average breach risk of open cases:</span>
          {RISK_STEPS.map((s) => (
            <span key={s.label} className="inline-flex items-center gap-1.5">
              <span className="inline-block h-3 w-3 rounded-full" style={{ background: s.color }} />
              {s.label}
            </span>
          ))}
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-3 w-3 rounded-full" style={{ background: NO_OPEN }} />
            no open cases
          </span>
        </div>
      </Card>

      <Card title="By taluka (table view)">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-muted">
              <tr>
                {["Taluka", "Complaints", "Open", "Overdue", "Sensitive", "Avg risk", "Top problems"].map((h) => (
                  <th key={h} className="border-b border-line px-2 py-1.5">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((t) => (
                <tr key={t.taluka} className="border-b border-line last:border-0">
                  <td className="px-2 py-1.5 font-semibold">{t.taluka}</td>
                  <td className="px-2 py-1.5 tabular-nums">{t.total}</td>
                  <td className="px-2 py-1.5 tabular-nums">{t.open}</td>
                  <td className="px-2 py-1.5 tabular-nums">{t.overdue}</td>
                  <td className="px-2 py-1.5 tabular-nums">{t.sensitive}</td>
                  <td className="px-2 py-1.5 tabular-nums">{t.avg_breach_risk == null ? "—" : t.avg_breach_risk.toFixed(2)}</td>
                  <td className="px-2 py-1.5 text-xs">{t.top_categories.map((c) => `${c.name} (${c.count})`).join(", ") || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
