"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { officerApi, type Department, type Grievance, type Summary } from "@/lib/officer-api";
import { TALUKAS } from "@/lib/places";
import { Countdown, ErrorNote, field, GateBadge, Pill } from "./ui";

const SENTIMENT: Record<string, string> = { calm: "🙂 calm", concerned: "😐 concerned", frustrated: "😠 frustrated", distressed: "😟 distressed" };
const CLOSED = new Set(["RESOLVED", "CLOSED"]);

export function Queue() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [rows, setRows] = useState<Grievance[] | null>(null);
  const [deps, setDeps] = useState<Department[]>([]);
  const [filters, setFilters] = useState({ gate: "HUMAN_REVIEW", status: "", department_id: "", taluka: "" });
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [s, q] = await Promise.all([officerApi.summary(), officerApi.queue(filters)]);
      setSummary(s);
      setRows(q);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    }
  }, [filters]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- fetching on filter change
    void load();
    const t = setInterval(() => void load(), 20000);
    return () => clearInterval(t);
  }, [load]);
  useEffect(() => {
    officerApi.departments().then(setDeps).catch(() => {});
  }, []);

  const set = (k: keyof typeof filters) => (e: React.ChangeEvent<HTMLSelectElement>) => setFilters({ ...filters, [k]: e.target.value });

  return (
    <div className="space-y-4">
      {summary && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
          <Tile label="Open" value={summary.open} />
          <Tile label="Needs a human" value={summary.human_queue} strong />
          <Tile label="Overdue" value={summary.overdue} warn={summary.overdue > 0} />
          <Tile label="Due in 24 h" value={summary.due_24h} />
          <Tile label="Filed today" value={summary.filed_today} />
          <Tile label="Auto-routed today" value={summary.auto_routed_today} />
          <Tile label="Open incidents" value={summary.open_incidents} />
          <Tile label="Unread alerts" value={summary.unacknowledged_alerts} />
        </div>
      )}

      <div className="flex flex-wrap items-end gap-3 rounded-2xl border border-line bg-white p-3">
        <Filter label="Gate">
          <select className={field} value={filters.gate} onChange={set("gate")}>
            <option value="">All</option>
            <option value="HUMAN_REVIEW">Needs a human</option>
            <option value="AUTO_ROUTE">Auto-routed</option>
          </select>
        </Filter>
        <Filter label="Status">
          <select className={field} value={filters.status} onChange={set("status")}>
            <option value="">All</option>
            {["SUBMITTED", "IN_REVIEW", "ASSIGNED", "IN_PROGRESS", "RESOLVED", "REOPENED", "CLOSED"].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </Filter>
        <Filter label="Department">
          <select className={field} value={filters.department_id} onChange={set("department_id")}>
            <option value="">All</option>
            {deps.map((d) => (
              <option key={d.department_id} value={d.department_id}>
                {d.department_id} {d.department_name}
              </option>
            ))}
          </select>
        </Filter>
        <Filter label="Taluka">
          <select className={field} value={filters.taluka} onChange={set("taluka")}>
            <option value="">All</option>
            {TALUKAS.map((t) => (
              <option key={t.value}>{t.value}</option>
            ))}
          </select>
        </Filter>
        <p className="ml-auto text-xs text-muted">Sorted by priority · refreshes every 20 s</p>
      </div>

      <ErrorNote error={error} />

      <div className="overflow-x-auto rounded-2xl border border-line bg-white">
        <table className="w-full min-w-[960px] text-left text-sm">
          <thead className="border-b border-line bg-paper text-xs uppercase tracking-wide text-muted">
            <tr>
              <th className="px-3 py-2">Priority</th>
              <th className="px-3 py-2">Complaint</th>
              <th className="px-3 py-2">Category</th>
              <th className="px-3 py-2">Conf.</th>
              <th className="px-3 py-2">Citizen</th>
              <th className="px-3 py-2">Gate</th>
              <th className="px-3 py-2">SLA</th>
              <th className="px-3 py-2">Status</th>
            </tr>
          </thead>
          <tbody>
            {rows === null && (
              <tr>
                <td colSpan={8} className="px-3 py-6 text-center text-muted">Loading…</td>
              </tr>
            )}
            {rows?.length === 0 && (
              <tr>
                <td colSpan={8} className="px-3 py-6 text-center text-muted">Nothing here. Try other filters.</td>
              </tr>
            )}
            {rows?.map((g) => (
              <tr key={g.id} className="border-b border-line last:border-0 hover:bg-brand-50/50">
                <td className="px-3 py-2.5">
                  <PriorityBar score={g.priority_score} />
                </td>
                <td className="max-w-md px-3 py-2.5">
                  <Link href={`/officer/grievances/${g.id}`} className="font-mono text-xs font-semibold text-brand-ink underline-offset-2 hover:underline">
                    {g.id}
                  </Link>
                  {g.incident_id && <span className="ml-2"><Pill tone="brand">{g.incident_id}</Pill></span>}
                  <p className="mt-0.5 line-clamp-2 text-ink">{g.description || g.raw_text}</p>
                  <p className="text-xs text-muted">
                    {g.identity_masked ? `${g.taluka ?? "—"} (taluka only)` : [g.locality, g.taluka].filter(Boolean).join(", ") || "—"}
                  </p>
                </td>
                <td className="px-3 py-2.5">
                  <span className="text-ink">{g.category ?? "Unclassified"}</span>
                  {g.sensitive && (
                    <span className="ml-1">
                      <Pill tone="safe">sensitive</Pill>
                    </span>
                  )}
                </td>
                <td className="px-3 py-2.5 tabular-nums">{g.confidence == null ? "—" : g.confidence.toFixed(2)}</td>
                <td className="px-3 py-2.5 text-xs">
                  <span className="block text-ink">{g.citizen_ref}</span>
                  <span className="text-muted">{g.sentiment ? SENTIMENT[g.sentiment] ?? g.sentiment : "—"}</span>
                </td>
                <td className="px-3 py-2.5">
                  <GateBadge decision={g.gate.decision} rule={g.gate.rule} />
                </td>
                <td className="px-3 py-2.5">
                  <Countdown due={g.due_at} closed={CLOSED.has(g.status)} />
                </td>
                <td className="px-3 py-2.5 text-xs font-semibold text-ink">{g.status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Tile({ label, value, strong, warn }: { label: string; value: number; strong?: boolean; warn?: boolean }) {
  return (
    <div className={`rounded-2xl border bg-white px-3 py-2.5 ${strong ? "border-brand-700" : "border-line"}`}>
      <p className="text-xs text-muted">{label}</p>
      <p className="text-2xl font-bold tabular-nums text-ink">
        {warn && <span aria-hidden className="mr-1 text-base" style={{ color: "#dc3c3d" }}>⛔</span>}
        {value}
      </p>
    </div>
  );
}

function Filter({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block min-w-40 text-xs font-semibold text-muted">
      {label}
      <div className="mt-1">{children}</div>
    </label>
  );
}

function PriorityBar({ score }: { score: number | null }) {
  const v = score ?? 0;
  return (
    <div className="w-20" title={`Priority ${score ?? "—"} / 100`}>
      <div className="text-xs font-semibold tabular-nums text-ink">{score == null ? "—" : Math.round(v)}</div>
      <div className="mt-1 h-1.5 rounded-full bg-paper">
        <div className="h-1.5 rounded-full" style={{ width: `${v}%`, background: "#2370cd" }} />
      </div>
    </div>
  );
}
