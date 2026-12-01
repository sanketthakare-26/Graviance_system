"use client";

import { useCallback, useEffect, useState } from "react";
import { officerApi, type LedgerRow, type Verify } from "@/lib/officer-api";
import { btnGhost, btnPrimary, Card, ErrorNote, StatusChip } from "./ui";

export function Ledger() {
  const [rows, setRows] = useState<LedgerRow[]>([]);
  const [verify, setVerify] = useState<Verify | null>(null);
  const [tampered, setTampered] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const r = await officerApi.ledger(40);
      setRows(r.rows);
      setVerify(r.verify);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    }
  }, []);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch
    void load();
  }, [load]);

  const act = async (fn: () => Promise<{ verify: Verify }>, after?: (r: unknown) => void) => {
    setBusy(true);
    setError(null);
    try {
      const r = await fn();
      after?.(r);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card title="Sakshi Ledger · tamper-proof audit">
        <p className="text-sm text-ink">
          Every action by the AI, an officer or a citizen is a row whose hash includes the previous row&apos;s hash:
          <code className="mx-1 rounded bg-paper px-1">hash = SHA-256(prev_hash + row)</code>. Change any past row and the chain breaks
          exactly there. <em>No officer or AI can secretly change what happened to a citizen&apos;s complaint.</em>
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <button type="button" className={btnPrimary} disabled={busy} onClick={() => void load()}>Verify integrity</button>
          {verify && (verify.ok ? (
            <StatusChip level="good">Chain intact · {verify.checked} rows checked</StatusChip>
          ) : (
            <StatusChip level="critical">Chain BROKEN at row {verify.broken_at}: {verify.reason}</StatusChip>
          ))}
          <span className="ml-auto flex gap-2">
            <button type="button" className={btnGhost} disabled={busy}
              onClick={() => act(officerApi.ledgerTamper, (r) => setTampered((r as { tampered_row: number }).tampered_row))}>
              Demo: secretly edit a past row
            </button>
            <button type="button" className={btnGhost} disabled={busy}
              onClick={() => act(officerApi.ledgerRestore, () => setTampered(null))}>
              Restore
            </button>
          </span>
        </div>
        <p className="mt-2 text-xs text-muted">
          The demo edits the database directly, as a dishonest insider would, bypassing the app. Restore puts the original text back.
          Disabled in production with DEMO_TAMPER_ENABLED=false.
        </p>
        <ErrorNote error={error} />
      </Card>

      <div className="overflow-x-auto rounded-2xl border border-line bg-white">
        <table className="w-full min-w-[900px] text-left text-sm">
          <thead className="border-b border-line bg-paper text-xs uppercase text-muted">
            <tr>{["#", "Actor", "Agent · tool", "Record", "What happened", "prev hash", "hash"].map((h) => <th key={h} className="px-3 py-2">{h}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const broken = verify && !verify.ok && verify.broken_at === r.id;
              return (
                <tr key={r.id} className={`border-b border-line last:border-0 ${broken ? "bg-danger-50" : ""}`}>
                  <td className="px-3 py-2 tabular-nums">{r.id}</td>
                  <td className="px-3 py-2 text-xs font-semibold">{r.actor}</td>
                  <td className="px-3 py-2 text-xs">{[r.agent, r.tool].filter(Boolean).join(" · ")}</td>
                  <td className="px-3 py-2 font-mono text-xs">{r.record_id ?? "—"}</td>
                  <td className={`max-w-md px-3 py-2 text-xs ${broken || tampered === r.id ? "font-semibold text-danger-700" : "text-ink"}`}>
                    {broken && "⛔ "}{r.outcome !== "OK" && <span className="mr-1 font-semibold">[{r.outcome}]</span>}{r.summary}
                  </td>
                  <td className="px-3 py-2 font-mono text-[11px] text-muted">{r.prev_hash.slice(0, 10)}…</td>
                  <td className="px-3 py-2 font-mono text-[11px] text-muted">{r.hash.slice(0, 10)}…</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
