"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { officerApi, type Alert } from "@/lib/officer-api";
import { btnGhost, ErrorNote, parseUtc, StatusChip, STATUS } from "./ui";

const LEVEL: Record<string, keyof typeof STATUS> = {
  SLA_BREACH: "critical", ESCALATION: "critical", WORK_ORDER_FAILED: "critical",
  SLA_RISK: "serious", DISPUTE: "serious", RECURRING: "warning", VERIFY_RESOLUTION: "warning",
};
const LABEL: Record<string, string> = {
  SLA_BREACH: "SLA breached", SLA_RISK: "SLA at risk", RECURRING: "Recurring (C029)", DISPUTE: "Citizen dispute",
  ESCALATION: "Escalated", VERIFY_RESOLUTION: "Verify resolution", WORK_ORDER_FAILED: "Work order failed",
};

export function Alerts() {
  const [alerts, setAlerts] = useState<Alert[] | null>(null);
  const [type, setType] = useState("");
  const [showAck, setShowAck] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setAlerts(await officerApi.alerts());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    }
  }, []);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch
    void load();
    const t = setInterval(() => void load(), 20000);
    return () => clearInterval(t);
  }, [load]);

  const shown = (alerts ?? []).filter((a) => (!type || a.type === type) && (showAck || !a.acknowledged));
  const counts = (alerts ?? []).reduce<Record<string, number>>((m, a) => (a.acknowledged ? m : { ...m, [a.type]: (m[a.type] ?? 0) + 1 }), {});

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => setType("")} className={`${btnGhost} ${type === "" ? "border-brand-700" : ""}`}>All</button>
        {Object.keys(LABEL).map((t) => (
          <button key={t} type="button" onClick={() => setType(t)} className={`${btnGhost} ${type === t ? "border-brand-700" : ""}`}>
            {LABEL[t]} {counts[t] ? `(${counts[t]})` : ""}
          </button>
        ))}
        <label className="ml-auto flex items-center gap-2 text-sm text-muted">
          <input type="checkbox" checked={showAck} onChange={(e) => setShowAck(e.target.checked)} /> show acknowledged
        </label>
      </div>
      <ErrorNote error={error} />
      {alerts && shown.length === 0 && <p className="text-muted">No alerts.</p>}
      <ul className="space-y-2">
        {shown.map((a) => (
          <li key={a.id} className={`rounded-2xl border border-line bg-white p-3 ${a.acknowledged ? "opacity-60" : ""}`}>
            <div className="flex flex-wrap items-center gap-2">
              <StatusChip level={LEVEL[a.type] ?? "warning"}>{LABEL[a.type] ?? a.type}</StatusChip>
              {a.grievance_id && (
                <Link href={`/officer/grievances/${a.grievance_id}`} className="font-mono text-xs font-semibold text-brand-ink hover:underline">
                  {a.grievance_id}
                </Link>
              )}
              {a.risk != null && <span className="text-xs text-muted">risk {a.risk.toFixed(2)}</span>}
              <span className="ml-auto text-xs text-muted">{parseUtc(a.created_at).toLocaleString("en-IN")}</span>
              {!a.acknowledged && (
                <button type="button" className={btnGhost} onClick={async () => { await officerApi.ackAlert(a.id); await load(); }}>
                  Acknowledge
                </button>
              )}
            </div>
            <p className="mt-1.5 text-sm text-ink">{a.message}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}
