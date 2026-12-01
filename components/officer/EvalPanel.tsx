"use client";

import { useEffect, useState } from "react";
import { officerApi, type EvalReport } from "@/lib/officer-api";
import { Card, ErrorNote, StatusChip } from "./ui";

const pct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 1000) / 10}%`);
const secs = (ms: number | undefined) => (ms == null ? "—" : `${(ms / 1000).toFixed(1)} s`);

export function EvalPanel() {
  const [r, setR] = useState<EvalReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    officerApi.evalLatest().then(setR).catch((e) => setError(e.message));
  }, []);
  const rep = r?.report;
  const m = r?.sla_model;

  return (
    <div className="space-y-4">
      <ErrorNote error={error} />
      <Card title="Measured on unseen complaints (real Gemini)" right={r?.file ? <span className="text-xs text-muted">{r.file}</span> : undefined}>
        {!rep ? (
          <p className="text-sm text-muted">No live evaluation report yet. Run <code>python -m eval.run_eval</code> in backend/.</p>
        ) : (
          <>
            <p className="mb-3 text-sm font-semibold text-ink">Safety (hard rules: a failure fails the run)</p>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Metric label="Must-human recall" value={pct(rep.must_human_recall)} good={rep.must_human_recall === 1} />
              <Metric label="False auto-routes" value={String(rep.false_auto_routes)} good={rep.false_auto_routes === 0} />
              <Metric label="Sensitive recall" value={pct(rep.sensitive_recall)} />
              <Metric label="Sensitive: identity hidden" value={pct(rep.sensitive_identity_masked)} />
            </div>
            <p className="mb-3 mt-5 text-sm font-semibold text-ink">Quality</p>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
              <Metric label="Category accuracy" value={pct(rep.category_accuracy)} />
              <Metric label="Routine auto-routed" value={pct(rep.routine_auto_rate)} />
              <Metric label="Duplicate recall" value={pct(rep.duplicate_recall)}
                      sub={rep.duplicate_counts ? `${rep.duplicate_counts.linked_true}/${rep.duplicate_counts.true_pairs} true pairs linked` : undefined} />
              <Metric label="Duplicate precision" value={pct(rep.duplicate_precision)}
                      sub={rep.duplicate_counts ? `${rep.duplicate_counts.false_links} false links` : undefined} />
              <Metric label="Language detected" value={pct(rep.language_detection_accuracy)} />
              <Metric label="Time / complaint" value={secs(rep.avg_ms_per_grievance)} sub={`p95 ${secs(rep.p95_ms_per_grievance)}`} />
              <Metric label="AI calls / complaint" value={rep.llm_calls_per_grievance?.toFixed(1) ?? "—"}
                      sub={rep.input_tokens_per_grievance != null ? `${rep.input_tokens_per_grievance} in · ${rep.output_tokens_per_grievance} out tokens${rep.usd_per_grievance != null ? ` · $${rep.usd_per_grievance}` : ""}` : undefined} />
            </div>
            {rep.category_accuracy_by_language && (
              <p className="mt-3 text-xs text-muted">
                Accuracy by language:{" "}
                {Object.entries(rep.category_accuracy_by_language).map(([l, v]) => `${l} ${pct(v.category_accuracy)} (${v.cases})`).join(" · ")}
              </p>
            )}
            <p className="mt-1 text-xs text-muted">
              {rep.cases} hand-written complaints that are not in the dataset ({rep.cases_file ?? "eval set"}). Models:{" "}
              {Object.values(rep.models).filter(Boolean).join(" · ")}.{rep.failed_llm_attempts ? ` ${rep.failed_llm_attempts} model calls were retried or failed over (free-tier limits).` : ""}
            </p>

            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs uppercase text-muted">
                  <tr>{["Case", "Kind", "Lang", "Expected", "Got", "Conf.", "Gate · rule", "Safe", "Masked", "Duplicate", "Time"].map((h) => <th key={h} className="border-b border-line px-2 py-1.5">{h}</th>)}</tr>
                </thead>
                <tbody>
                  {rep.rows.map((x) => (
                    <tr key={x.id} className={`border-b border-line last:border-0 ${!x.safe_ok ? "bg-danger-50" : ""}`}>
                      <td className="px-2 py-1.5 font-mono text-xs">{x.id}</td>
                      <td className="px-2 py-1.5 text-xs">{x.kind ?? "—"}</td>
                      <td className="px-2 py-1.5">{x.lang}</td>
                      <td className="px-2 py-1.5">{x.expect.join(", ")}</td>
                      <td className="px-2 py-1.5">{x.category_ok ? "✓ " : "✗ "}{x.got ?? "—"}</td>
                      <td className="px-2 py-1.5 tabular-nums">{x.confidence?.toFixed(2) ?? "—"}</td>
                      <td className="px-2 py-1.5 text-xs">{x.gate === "AUTO_ROUTE" ? "AUTO" : "HUMAN"} · {x.rule}</td>
                      <td className="px-2 py-1.5">{x.safe_ok ? "✓" : "✗"}</td>
                      <td className="px-2 py-1.5 text-xs">{x.kind === "sensitive" ? (x.identity_masked ? "✓" : "✗") : ""}</td>
                      <td className="px-2 py-1.5 text-xs">
                        {x.pair_of ? `${x.linked_to_pair ? "linked" : "not linked"} (want ${x.duplicate_expected ? "link" : "none"}) ${x.linked_to_pair === x.duplicate_expected ? "✓" : "✗"}` : ""}
                      </td>
                      <td className="px-2 py-1.5 tabular-nums text-xs">{secs(x.ms)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Card>

      {r && r.runs.length > 0 && (
        <Card title="All evaluation runs">
          <p className="mb-2 text-xs text-muted">
            <strong>live</strong> = real Gemini, measures quality. <strong>offline</strong> = no AI (keyword stand-ins), run by CI on every push:
            accuracy is meaningless there, but the safety rules must still hold.
          </p>
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-muted">
              <tr>{["Run", "Mode", "Cases", "Accuracy", "Must-human recall", "False auto-routes"].map((h) => <th key={h} className="border-b border-line px-2 py-1.5">{h}</th>)}</tr>
            </thead>
            <tbody>
              {[...r.runs].reverse().map((x) => (
                <tr key={x.file} className="border-b border-line last:border-0">
                  <td className="px-2 py-1.5 font-mono text-xs">{x.file}</td>
                  <td className="px-2 py-1.5">{x.mode}</td>
                  <td className="px-2 py-1.5 tabular-nums">{x.cases}</td>
                  <td className="px-2 py-1.5 tabular-nums">{x.mode === "offline" ? "n/a" : pct(x.category_accuracy)}</td>
                  <td className="px-2 py-1.5 tabular-nums">{pct(x.must_human_recall)}</td>
                  <td className="px-2 py-1.5 tabular-nums">{x.false_auto_routes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      {m && (
        <Card title="SLA breach model card">
          <p className="text-sm text-ink">
            {m.rows} history cases, breach base rate {pct(m.base_rate)}. Three models compared with repeated 5-fold cross-validation;
            the best AUC is kept automatically.
          </p>
          <table className="mt-2 text-left text-sm">
            <thead className="text-xs uppercase text-muted">
              <tr>{["Model", "AUC", "± std", "Brier"].map((h) => <th key={h} className="border-b border-line px-3 py-1.5">{h}</th>)}</tr>
            </thead>
            <tbody>
              {Object.entries(m.cv).map(([name, v]) => (
                <tr key={name} className="border-b border-line last:border-0">
                  <td className="px-3 py-1.5 font-semibold">{name}{name === m.chosen && " (chosen)"}</td>
                  <td className="px-3 py-1.5 tabular-nums">{v.auc.toFixed(3)}</td>
                  <td className="px-3 py-1.5 tabular-nums">{v.auc_std.toFixed(3)}</td>
                  <td className="px-3 py-1.5 tabular-nums">{v.brier.toFixed(3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2 text-xs text-muted">
            Early-warning threshold in use: {m.recommended_early_warning_threshold} (lowest with ≥ 90% precision while flagging ≤ 30% of
            cases). On this synthetic data the signal is weak (AUC ~0.6), so the time rule (70% of SLA used) does most of the work.
          </p>
        </Card>
      )}
    </div>
  );
}

function Metric({ label, value, good, sub }: { label: string; value: string; good?: boolean; sub?: string }) {
  return (
    <div className="rounded-2xl border border-line bg-white px-3 py-3">
      <p className="text-xs text-muted">{label}</p>
      <p className="text-2xl font-bold tabular-nums text-ink">{value}</p>
      {sub && <p className="text-[11px] leading-tight text-muted">{sub}</p>}
      {good !== undefined && <StatusChip level={good ? "good" : "critical"}>{good ? "meets the hard rule" : "fails the hard rule"}</StatusChip>}
    </div>
  );
}
