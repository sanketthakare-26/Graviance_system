"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { officerApi, type DrillStatus, type Hotspot } from "@/lib/officer-api";
import { NO_OPEN, RISK_STEPS } from "./risk";
import { btnGhost, btnPrimary, Card, ErrorNote, field, parseUtc } from "./ui";

const HotspotMap = dynamic(() => import("./HotspotMap"), { ssr: false, loading: () => <div className="h-[460px] rounded-2xl bg-white" /> });

const PHASES: { key: NonNullable<DrillStatus["phase"]>; label: string }[] = [
  { key: "arrival", label: "Complaints arrive" },
  { key: "early_warning", label: "+18 h early warnings" },
  { key: "fixes", label: "Departments act" },
  { key: "breaches", label: "+40 h breaches" },
];

const TILES: { key: keyof NonNullable<DrillStatus["counters"]>; label: string; hint: string }[] = [
  { key: "filed", label: "Filed", hint: "complaints processed by the agents" },
  { key: "auto_routed", label: "Auto-routed", hint: "work order + webhook + citizen message, no human needed" },
  { key: "human_review", label: "Human review", hint: "held by the policy gate" },
  { key: "sensitive_held", label: "Sensitive held", hint: "never automated, identity hidden" },
  { key: "duplicates_grouped", label: "Duplicates grouped", hint: "each keeps its own ID" },
  { key: "incidents", label: "Incidents", hint: "real-world problems behind them" },
  { key: "early_warnings", label: "Early warnings", hint: "SLA_RISK before any deadline" },
  { key: "breaches_prevented", label: "Breaches prevented", hint: "warned, then fixed before the deadline" },
  { key: "breaches", label: "Breaches", hint: "still overdue: escalated" },
  { key: "escalations_to_d020", label: "Sent to D020", hint: "coordination cell webhooks" },
];

export function DrillPanel() {
  const [st, setSt] = useState<DrillStatus | null>(null);
  const [map, setMap] = useState<Hotspot[] | null>(null);
  const [ai, setAi] = useState<"offline" | "live">("offline");
  const [rate, setRate] = useState(1.5);
  const [limit, setLimit] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  const poll = useCallback(async () => {
    try {
      const [s, h] = await Promise.all([officerApi.drillStatus(), officerApi.hotspots(1)]);
      setSt(s);
      setMap(h.talukas);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- polling the running drill
    void poll();
    timer.current = setInterval(() => void poll(), 1500);
    return () => {
      if (timer.current) clearInterval(timer.current);
    };
  }, [poll]);

  const running = st?.status === "running";
  const c = st?.counters;
  const pct = st?.total ? Math.round(((st.processed ?? 0) / st.total) * 100) : 0;
  const phaseIndex = PHASES.findIndex((p) => p.key === st?.phase);

  return (
    <div className="space-y-4">
      <Card title="Monsoon Day · Nanded district drill"
        right={st?.status && st.status !== "idle" ? <span className="text-xs text-muted">run {st.run_id} · AI: {st.ai} · {st.status}</span> : undefined}>
        <p className="text-sm text-ink">
          ~150 new complaints in Marathi, Hindi and English go through the <strong>real</strong> agents, then a compressed
          next day: the SLA watcher warns early, departments fix what they can, and what is still late is escalated.
        </p>
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <label className="text-xs font-semibold text-muted">AI
            <select className={`${field} mt-1 w-56`} value={ai} onChange={(e) => setAi(e.target.value as "offline" | "live")} disabled={running}>
              <option value="offline">Offline rules (quota-free)</option>
              <option value="live">Live Gemini (needs a paid key)</option>
            </select>
          </label>
          <label className="text-xs font-semibold text-muted">Pace (complaints / s)
            <input type="number" min={0.2} max={10} step={0.5} className={`${field} mt-1 w-32`} value={rate}
                   onChange={(e) => setRate(Number(e.target.value))} disabled={running} />
          </label>
          <label className="text-xs font-semibold text-muted">How many (0 = all 147)
            <input type="number" min={0} max={147} className={`${field} mt-1 w-32`} value={limit}
                   onChange={(e) => setLimit(Number(e.target.value))} disabled={running} />
          </label>
          {!running ? (
            <button type="button" className={`${btnPrimary} min-h-11 px-5 text-base`}
              onClick={async () => {
                setError(null);
                try { setSt(await officerApi.drillStart(ai, rate, limit || undefined)); } catch (e) { setError(e instanceof Error ? e.message : "Failed"); }
              }}>
              🌧 Start Monsoon Day
            </button>
          ) : (
            <button type="button" className={btnGhost} onClick={() => void officerApi.drillStop().then(setSt)}>Stop</button>
          )}
        </div>
        {ai === "offline" && (
          <p className="mt-2 text-xs text-muted">
            Offline mode classifies with keyword rules (logged as <code>offline-rules-v1</code>) so the drill never spends API
            quota. Real-AI accuracy is measured separately: see the Eval tab.
          </p>
        )}
        <ErrorNote error={error} />
      </Card>

      {st && st.status !== "idle" && (
        <>
          <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label="Drill phases">
            {PHASES.map((p, i) => {
              const done = st.phase === "finished" || (phaseIndex > i);
              const now = phaseIndex === i && running;
              return (
                <li key={p.key} className={`rounded-xl border px-3 py-2 text-sm font-semibold ${
                  now ? "border-brand-700 bg-brand-50 text-brand-ink" : done ? "border-line bg-white text-ink" : "border-line bg-paper text-muted"}`}>
                  {done ? "✓ " : now ? "● " : ""}{p.label}
                  {p.key === "arrival" && <span className="ml-1 font-normal tabular-nums">{st.processed}/{st.total}</span>}
                </li>
              );
            })}
          </ol>
          <div className="h-2 rounded-full bg-white" aria-label={`${pct}% received`}>
            <div className="h-2 rounded-full bg-brand-700 transition-[width]" style={{ width: `${pct}%` }} />
          </div>

          {c && (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
              {TILES.map((t) => (
                <div key={t.key} className={`rounded-2xl border bg-white px-3 py-3 ${t.key === "breaches_prevented" ? "border-brand-700" : "border-line"}`} title={t.hint}>
                  <p className="text-xs text-muted">{t.label}</p>
                  <p className="text-3xl font-bold tabular-nums text-ink">{c[t.key]}</p>
                  <p className="text-[11px] leading-tight text-muted">{t.hint}</p>
                </div>
              ))}
            </div>
          )}

          <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
            <Card title="Live map · today">
              {map && <HotspotMap talukas={map} />}
              <div className="mt-2 flex flex-wrap gap-3 text-xs text-ink">
                {RISK_STEPS.map((s) => (
                  <span key={s.label} className="inline-flex items-center gap-1.5">
                    <span className="inline-block h-3 w-3 rounded-full" style={{ background: s.color }} />risk {s.label}
                  </span>
                ))}
                <span className="inline-flex items-center gap-1.5">
                  <span className="inline-block h-3 w-3 rounded-full" style={{ background: NO_OPEN }} />no open cases
                </span>
              </div>
            </Card>
            <Card title="What happened">
              <ol className="space-y-2 text-sm">
                {(st.timeline ?? []).map((t, i) => (
                  <li key={i} className="flex gap-3">
                    <span className="w-16 shrink-0 text-xs tabular-nums text-muted">
                      {parseUtc(t.at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
                    </span>
                    <span className="text-ink">{t.text}</span>
                  </li>
                ))}
              </ol>
              <div className="mt-4 flex flex-wrap gap-2">
                <Link className={btnGhost} href="/officer">Open the queue</Link>
                <Link className={btnGhost} href="/officer/incidents">Incident groups</Link>
                <Link className={btnGhost} href="/officer/alerts">Alerts</Link>
                <Link className={btnGhost} href="/officer/mission-control">Mission Control</Link>
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
