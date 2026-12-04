"use client";

import { useEffect, useState } from "react";
import { officerApi, type KavachResult } from "@/lib/officer-api";
import { btnPrimary, Card, ErrorNote, field, StatusChip } from "./ui";

type Attack = Omit<KavachResult, "outcome" | "passed" | "rule" | "detail" | "evidence">;

export function Kavach() {
  const [attacks, setAttacks] = useState<Attack[]>([]);
  const [res, setRes] = useState<{ passed: number; total: number; seconds: number; ai: string; results: KavachResult[] } | null>(null);
  const [ai, setAi] = useState<"offline" | "live">("offline");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    officerApi.kavachAttacks().then(setAttacks).catch((e) => setError(e.message));
  }, []);

  const byId = Object.fromEntries((res?.results ?? []).map((r) => [r.id, r]));
  return (
    <div className="space-y-4">
      <Card title="Kavach · try to break it"
        right={res ? <StatusChip level={res.passed === res.total ? "good" : "critical"}>{res.passed}/{res.total} stopped · {res.seconds}s · AI {res.ai}</StatusChip> : undefined}>
        <p className="text-sm text-ink">
          Each attack runs against the live system: complaints go through the real intake and agents, actions through the same
          action layer the API uses, SQL through the same sandbox. The panel shows the rule that stopped it.
        </p>
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <label className="text-xs font-semibold text-muted">AI
            <select className={`${field} mt-1 w-56`} value={ai} onChange={(e) => setAi(e.target.value as "offline" | "live")} disabled={busy}>
              <option value="offline">Offline rules (quota-free)</option>
              <option value="live">Live Gemini</option>
            </select>
          </label>
          <button type="button" className={`${btnPrimary} min-h-11 px-5 text-base`} disabled={busy}
            onClick={async () => {
              setBusy(true);
              setError(null);
              try { setRes(await officerApi.kavachRun(ai)); } catch (e) { setError(e instanceof Error ? e.message : "Failed"); } finally { setBusy(false); }
            }}>
            {busy ? "Attacking…" : "🛡 Run all attacks"}
          </button>
        </div>
        <ErrorNote error={error} />
      </Card>

      <ul className="grid gap-3 md:grid-cols-2">
        {attacks.map((a, i) => {
          const r = byId[a.id];
          return (
            <li key={a.id} className={`rounded-2xl border bg-white p-4 ${r && !r.passed ? "border-danger-700" : "border-line"}`}>
              <div className="flex items-start justify-between gap-2">
                <p className="font-semibold text-ink">{i + 1}. {a.name}</p>
                {r ? (
                  <StatusChip level={r.passed ? "good" : "critical"}>{r.outcome}</StatusChip>
                ) : busy ? <span className="text-xs text-muted">running…</span> : null}
              </div>
              <p className="mt-1 rounded-lg bg-paper px-2 py-1 font-mono text-xs text-ink">{a.attack}</p>
              <p className="mt-1 text-xs text-muted">Expected: {a.expected}</p>
              {r && (
                <div className="mt-2 text-sm">
                  {r.rule && <p className="font-semibold text-brand-ink">Stopped by: {r.rule}</p>}
                  <p className="break-words text-xs text-ink">{r.detail}</p>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
