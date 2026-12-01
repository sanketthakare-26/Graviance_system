"use client";

import { useState } from "react";
import { officerApi, type AskResult } from "@/lib/officer-api";
import { HBarChart, LineChart } from "./Charts";
import { btnPrimary, Card, ErrorNote, field } from "./ui";

const EXAMPLES = [
  "Which department breached SLA most in the history?",
  "Breach rate by taluka for drainage complaints",
  "How many past cases per month in 2025?",
  "Which categories have the most 'Not satisfied' feedback?",
  "Open complaints by status right now",
];

export function AskDistrict() {
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<AskResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function ask(question: string) {
    if (question.trim().length < 3) return;
    setQ(question);
    setBusy(true);
    setError(null);
    try {
      setRes(await officerApi.ask(question.trim()));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed");
    } finally {
      setBusy(false);
    }
  }

  const xi = res?.chart.x ? res.columns.indexOf(res.chart.x) : -1;
  const yi = res?.chart.y ? res.columns.indexOf(res.chart.y) : -1;
  const series =
    res && xi >= 0 && yi >= 0
      ? res.rows.filter((r) => typeof r[yi] === "number").map((r) => ({ label: String(r[xi] ?? "—"), value: Number(r[yi]) }))
      : [];
  // A one-row answer is a headline, not a chart: "Sanitation Department — breach_rate 1.0".
  const single =
    res && res.rows.length === 1
      ? res.columns.length === 1
        ? String(res.rows[0][0])
        : yi >= 0
          ? `${xi >= 0 && xi !== yi ? `${res.rows[0][xi]} — ` : ""}${res.rows[0][yi]}`
          : null
      : null;

  return (
    <div className="space-y-4">
      <Card title="Ask the district">
        <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); void ask(q); }}>
          <input className={`${field} min-w-72 flex-1 py-3 text-base`} value={q} onChange={(e) => setQ(e.target.value)}
                 placeholder="e.g. Which department breached SLA most in Kinwat last 3 months?" aria-label="Question" />
          <button className={btnPrimary} disabled={busy || q.trim().length < 3}>{busy ? "Thinking…" : "Ask"}</button>
        </form>
        <div className="mt-3 flex flex-wrap gap-2">
          {EXAMPLES.map((e) => (
            <button key={e} type="button" onClick={() => void ask(e)} disabled={busy}
                    className="rounded-full border border-line bg-white px-3 py-1.5 text-xs font-semibold text-brand-800 hover:bg-brand-50">
              {e}
            </button>
          ))}
        </div>
        <p className="mt-3 text-xs text-muted">
          The AI writes one read-only SQL query over privacy-safe views (no complaint text, no contacts). It runs in a sandbox
          holding only those views. The SQL is always shown so you can check it.
        </p>
        <ErrorNote error={error} />
      </Card>

      {res && (
        <>
          <Card title={res.question} right={res.repaired ? <span className="text-xs text-muted">query was auto-repaired once</span> : undefined}>
            <p className="text-sm text-ink">{res.explanation}</p>
            {single !== null ? (
              <p className="mt-3 text-4xl font-bold tabular-nums text-ink">
                {single}
                {res.chart.y && res.columns.length > 1 && <span className="ml-2 text-base font-normal text-muted">{res.chart.y}</span>}
              </p>
            ) : series.length > 0 && res.chart.type === "line" ? (
              <div className="mt-3"><LineChart data={series} valueLabel={res.chart.y ?? "value"} /></div>
            ) : series.length > 0 && res.chart.type !== "table" ? (
              <div className="mt-3"><HBarChart data={series.slice(0, 25)} valueLabel={res.chart.y ?? "value"} /></div>
            ) : null}
            <p className="mt-3 text-xs text-muted">{res.label}</p>
          </Card>

          <Card title={`Data (${res.rows.length}${res.truncated ? "+, truncated" : ""} rows)`}>
            <div className="max-h-96 overflow-auto">
              <table className="w-full text-left text-sm">
                <thead className="sticky top-0 bg-white text-xs uppercase text-muted">
                  <tr>{res.columns.map((c) => <th key={c} className="border-b border-line px-2 py-1.5">{c}</th>)}</tr>
                </thead>
                <tbody>
                  {res.rows.map((r, i) => (
                    <tr key={i} className="border-b border-line last:border-0">
                      {r.map((v, j) => <td key={j} className="px-2 py-1.5 tabular-nums">{v === null ? "—" : String(v)}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card title="SQL that was run">
            <pre className="overflow-x-auto whitespace-pre-wrap rounded-xl bg-paper p-3 text-xs text-ink">{res.sql}</pre>
          </Card>
        </>
      )}
    </div>
  );
}
