"use client";

import { useEffect, useState } from "react";

// Status colours (fixed, from the dataviz reference palette): always paired with an icon + label.
export const STATUS = {
  critical: { color: "#dc3c3d", icon: "⛔" },
  serious: { color: "#f18a59", icon: "▲" },
  warning: { color: "#fbb315", icon: "◆" },
  good: { color: "#0aac23", icon: "●" },
} as const;

export function StatusChip({ level, children }: { level: keyof typeof STATUS; children: React.ReactNode }) {
  const s = STATUS[level];
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2 py-0.5 text-xs font-semibold text-ink">
      <span aria-hidden style={{ color: s.color }}>
        {s.icon}
      </span>
      {children}
    </span>
  );
}

export function Pill({ children, tone = "neutral" }: { children: React.ReactNode; tone?: "neutral" | "brand" | "safe" }) {
  const cls =
    tone === "brand" ? "bg-brand-50 text-brand-800" : tone === "safe" ? "bg-safe-50 text-safe-700" : "bg-paper text-muted";
  return <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-semibold ${cls}`}>{children}</span>;
}

export function GateBadge({ decision, rule }: { decision: string | null; rule: string | null }) {
  if (!decision) return <Pill>—</Pill>;
  return decision === "AUTO_ROUTE" ? (
    <StatusChip level="good">AUTO · {rule?.split("_")[0]}</StatusChip>
  ) : (
    <StatusChip level={rule?.startsWith("R1") ? "critical" : "warning"}>HUMAN · {rule?.split("_")[0]}</StatusChip>
  );
}

function useNow(intervalMs = 30000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(t);
  }, [intervalMs]);
  return now;
}

export const parseUtc = (iso: string) => new Date(iso.endsWith("Z") ? iso : `${iso}Z`);

/** SLA countdown, e.g. "4h left", "2d left", "overdue 3h". */
export function Countdown({ due, closed }: { due: string | null; closed?: boolean }) {
  const now = useNow();
  if (!due) return <span className="text-muted">—</span>;
  if (closed) return <span className="text-muted">done</span>;
  const ms = parseUtc(due).getTime() - now;
  const h = Math.abs(ms) / 3.6e6;
  const txt = h >= 48 ? `${Math.round(h / 24)}d` : `${Math.max(1, Math.round(h))}h`;
  if (ms < 0) return <StatusChip level="critical">overdue {txt}</StatusChip>;
  if (h < 24) return <StatusChip level="serious">{txt} left</StatusChip>;
  return <span className="text-sm text-ink">{txt} left</span>;
}

export function Meter({ value, label }: { value: number | null | undefined; label: string }) {
  const v = Math.max(0, Math.min(1, value ?? 0));
  return (
    <div>
      <div className="flex justify-between text-xs text-muted">
        <span>{label}</span>
        <span className="font-semibold text-ink">{value == null ? "—" : v.toFixed(2)}</span>
      </div>
      <div className="mt-1 h-2 rounded-full bg-paper" role="meter" aria-valuemin={0} aria-valuemax={1} aria-valuenow={v} aria-label={label}>
        <div className="h-2 rounded-full" style={{ width: `${v * 100}%`, background: "#2370cd" }} />
      </div>
    </div>
  );
}

export function Card({ title, children, right }: { title: string; children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-line bg-white p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="text-sm font-bold uppercase tracking-wide text-muted">{title}</h2>
        {right}
      </div>
      {children}
    </section>
  );
}

export const btn = "min-h-10 rounded-xl px-3 text-sm font-semibold transition disabled:opacity-50";
export const btnPrimary = `${btn} bg-brand-700 text-white hover:bg-brand-800`;
export const btnGhost = `${btn} border border-line bg-white text-ink hover:bg-brand-50`;
export const field = "w-full rounded-xl border border-line bg-white px-3 py-2 text-sm text-ink";

export function ErrorNote({ error }: { error: string | null }) {
  return error ? (
    <p role="alert" className="mt-2 rounded-xl bg-danger-50 px-3 py-2 text-sm text-danger-700">
      {error}
    </p>
  ) : null;
}
