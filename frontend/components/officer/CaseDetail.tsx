"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  officerApi,
  type Category,
  type Department,
  type Grievance,
  type SlaRisk,
  type WhyCard,
} from "@/lib/officer-api";
import { btnGhost, btnPrimary, Card, Countdown, ErrorNote, field, GateBadge, Meter, parseUtc, Pill, StatusChip } from "./ui";

type Note = { event: string; channel: string; message: string; recipient: string | null; created_at: string };
const RESOLVABLE = new Set(["IN_REVIEW", "ASSIGNED", "IN_PROGRESS", "REOPENED"]);

const when = (iso: string) => parseUtc(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export function CaseDetail({ id }: { id: string }) {
  const [g, setG] = useState<Grievance | null>(null);
  const [why, setWhy] = useState<WhyCard | null>(null);
  const [sla, setSla] = useState<SlaRisk | null>(null);
  const [notes, setNotes] = useState<Note[]>([]);
  const [cats, setCats] = useState<Category[]>([]);
  const [deps, setDeps] = useState<Department[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [gg, w, n] = await Promise.all([officerApi.grievance(id), officerApi.why(id), officerApi.notifications(id)]);
      setG(gg);
      setWhy(w);
      setNotes(n);
      setSla(await officerApi.sla(id).catch(() => null));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    }
  }, [id]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch
    void load();
    officerApi.categories().then(setCats).catch(() => {});
    officerApi.departments().then(setDeps).catch(() => {});
  }, [load]);

  if (!g || !why) return error ? <ErrorNote error={error} /> : <p className="text-muted">Loading…</p>;
  const closed = g.status === "RESOLVED" || g.status === "CLOSED";

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Link href="/officer" className="text-sm font-semibold text-brand-ink hover:underline">← Queue</Link>
        <h1 className="font-mono text-2xl font-bold text-ink">{g.id}</h1>
        <Pill tone="brand">{g.status}</Pill>
        <GateBadge decision={g.gate.decision} rule={g.gate.rule} />
        <Countdown due={g.due_at} closed={closed} />
        {g.sensitive && <Pill tone="safe">sensitive · identity hidden</Pill>}
        {g.incident_id && <Link href="/officer/incidents"><Pill tone="brand">incident {g.incident_id}</Pill></Link>}
      </div>
      <ErrorNote error={error} />

      <div className="grid gap-4 lg:grid-cols-[1.1fr_1fr]">
        <div className="space-y-4">
          <Card title="Complaint">
            <p className="text-xs text-muted">
              {g.citizen_ref} · {g.channel} · {g.language} · sentiment: {g.sentiment ?? "—"} · urgency: {g.urgency}
            </p>
            <p className="mt-2 text-lg leading-relaxed text-ink" lang={g.language === "auto" ? undefined : g.language}>
              {g.raw_text}
            </p>
            {g.description && g.description !== g.raw_text && (
              <p className="mt-2 rounded-xl bg-paper px-3 py-2 text-sm text-ink">
                <span className="font-semibold">AI summary (English): </span>
                {g.description}
              </p>
            )}
            <dl className="mt-3 grid grid-cols-2 gap-2 text-sm">
              <Item k="Category" v={g.category ?? "Unclassified"} />
              <Item k="Place" v={g.identity_masked ? `${g.taluka ?? "—"} (taluka only: identity-hiding category)` : [g.locality, g.taluka].filter(Boolean).join(", ") || "—"} />
              <Item k="Department" v={g.assigned_dept ? `${g.assigned_dept} · ${g.assignee ?? ""}` : "not assigned"} />
              <Item k="Priority" v={g.priority_score == null ? "—" : `${Math.round(g.priority_score)} / 100`} />
              {g.resolution_text && <Item k="Resolution" v={`${g.resolution_text} (${g.resolution_actor})`} />}
              {g.dispute_count > 0 && <Item k="Disputes" v={String(g.dispute_count)} />}
            </dl>
          </Card>

          <Actions g={g} cats={cats} deps={deps} onDone={load} />
          <Copilot g={g} onSent={load} />

          <Card title="Status timeline">
            <ol className="space-y-2 text-sm">
              {g.status_history?.map((h, i) => (
                <li key={i} className="flex gap-3">
                  <span className="w-28 shrink-0 text-xs text-muted">{when(h.timestamp)}</span>
                  <span>
                    <span className="font-semibold">{h.new}</span> <span className="text-xs text-muted">by {h.actor}</span>
                    {h.note && <span className="block text-xs text-muted">{h.note}</span>}
                  </span>
                </li>
              ))}
            </ol>
          </Card>

          <Card title={`Messages sent to the citizen (${notes.length})`}>
            {notes.length === 0 ? (
              <p className="text-sm text-muted">None yet.</p>
            ) : (
              <ul className="space-y-2 text-sm">
                {notes.map((n, i) => (
                  <li key={i}>
                    <span className="text-xs text-muted">
                      {when(n.created_at)} · {n.channel}
                      {n.recipient ? ` → ${n.recipient}` : ""} · {n.event}
                    </span>
                    <span className="block text-ink">{n.message}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <div className="space-y-4">
          <Why why={why} />
          {sla && <SlaCard sla={sla} />}
        </div>
      </div>
    </div>
  );
}

function Item({ k, v }: { k: string; v: string }) {
  return (
    <div>
      <dt className="text-xs text-muted">{k}</dt>
      <dd className="text-ink">{v}</dd>
    </div>
  );
}

// ---------- Why? card ----------

function Why({ why }: { why: WhyCard }) {
  const c = why.confidence;
  const breakdown = why.priority.breakdown ?? {};
  return (
    <Card
      title="Why? (AI reasoning)"
      right={why.trace_url ? (
        <a href={why.trace_url} target="_blank" rel="noreferrer" className="text-xs font-semibold text-brand-ink hover:underline">
          Open Langfuse trace ↗
        </a>
      ) : undefined}
    >
      <p className="mb-3 text-xs text-muted">{why.label}</p>

      <h3 className="text-sm font-semibold text-ink">
        {why.category.id ?? "—"} · {why.category.name ?? "Unclassified"}
      </h3>
      <div className="mt-2 grid gap-2">
        <Meter label="LLM score" value={c.llm_score} />
        <Meter label="Agreement of 5 most similar past cases (kNN)" value={c.knn_agree} />
        <Meter label={`Confidence = ${c.formula ?? "0.6 × LLM + 0.4 × kNN"}`} value={c.value} />
      </div>
      {c.rationale && <p className="mt-2 text-sm text-ink">“{c.rationale}”</p>}
      {c.error && <p className="mt-2 text-sm text-danger-700">Classifier error: {c.error}</p>}
      {!!c.alternates?.length && (
        <p className="mt-1 text-xs text-muted">Alternatives: {c.alternates.map((a) => `${a.category_id} (${a.score.toFixed(2)})`).join(", ")}</p>
      )}

      <div className="mt-4 rounded-xl border border-line bg-paper p-3">
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">Policy gate (plain code)</p>
        <p className="mt-1 text-sm font-semibold text-ink">
          {why.gate.decision} · {why.gate.rule}
        </p>
        <p className="text-sm text-ink">{why.gate.reason}</p>
      </div>

      <div className="mt-4">
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">Evidence: similar past cases</p>
        <p className="mt-1 text-sm text-ink">{why.evidence.summary ?? "—"}</p>
        <ul className="mt-2 space-y-2">
          {why.evidence.similar_cases.map((s) => (
            <li key={s.grievance_id} className="rounded-xl border border-line px-3 py-2 text-sm">
              <span className="font-mono text-xs text-muted">
                {s.grievance_id} · {s.category_id} · similarity {s.similarity.toFixed(2)}
                {s.days_taken != null ? ` · ${s.days_taken} days` : ""}
              </span>
              <span className="block text-ink">{s.complaint_text}</span>
              {s.resolution_text && <span className="block text-xs text-muted">Resolved: {s.resolution_text}</span>}
            </li>
          ))}
        </ul>
        <p className="mt-1 text-xs text-muted">{why.evidence.note}</p>
      </div>

      {(why.duplicates.incident_id || why.duplicates.suggestions?.length) && (
        <p className="mt-3 text-sm text-ink">
          Duplicates: {why.duplicates.incident_id ? `linked to ${why.duplicates.incident_id}` : "not linked"}
          {why.duplicates.suggestions?.length ? ` · suggested: ${why.duplicates.suggestions.map((s) => `${s.grievance_id} (${s.score.toFixed(2)})`).join(", ")}` : ""}
        </p>
      )}

      <div className="mt-4">
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">Priority {why.priority.score == null ? "—" : Math.round(why.priority.score)}</p>
        <ul className="mt-1 grid grid-cols-2 gap-x-3 text-xs text-ink">
          {Object.entries(breakdown)
            .filter(([, v]) => typeof v === "object")
            .map(([k, v]) => (
              <li key={k}>
                {k.replace(/_/g, " ")}: <span className="font-semibold">{typeof v === "object" ? String(v.value ?? "") : ""}</span>
                {typeof v === "object" && v.groups?.length ? ` (${v.groups.join(", ")})` : ""}
              </li>
            ))}
        </ul>
      </div>

      <div className="mt-4">
        <p className="text-xs font-semibold uppercase tracking-wide text-muted">Agent path (audit log)</p>
        <ol className="mt-1 space-y-1.5">
          {why.agent_path.map((s, i) => (
            <li key={i} className="text-xs">
              <span className="font-semibold text-ink">{s.agent}</span>
              {s.tool && <span className="text-muted"> · {s.tool}</span>}
              {s.model && <span className="text-muted"> · {s.model}</span>}
              {s.confidence != null && <span className="text-muted"> · {s.confidence.toFixed(2)}</span>}
              {s.outcome !== "OK" && <span className="ml-1"><StatusChip level="critical">{s.outcome}</StatusChip></span>}
              <span className="block text-muted">{s.summary}</span>
            </li>
          ))}
        </ol>
      </div>
    </Card>
  );
}

function SlaCard({ sla }: { sla: SlaRisk }) {
  return (
    <Card title="SLA risk (AI estimate)">
      <Meter label={`Breach risk (model: ${sla.model}; early warning at ≥ ${sla.threshold})`} value={sla.risk} />
      <div className="mt-2">
        <Meter label="Share of SLA time used" value={Math.min(1, sla.elapsed_ratio)} />
      </div>
      <p className="mt-3 text-sm text-ink">{sla.explanation}</p>
      {sla.drivers.length > 0 && (
        <p className="mt-1 text-xs text-muted">
          Main factors: {sla.drivers.map((d) => `${d.feature} = ${String(d.value)} (${d.push})`).join(" · ")}
        </p>
      )}
    </Card>
  );
}

// ---------- Actions ----------

function Actions({ g, cats, deps, onDone }: { g: Grievance; cats: Category[]; deps: Department[]; onDone: () => Promise<void> }) {
  const [dept, setDept] = useState(g.assigned_dept ?? "");
  const [cat, setCat] = useState(g.category_id ?? "");
  const [catReason, setCatReason] = useState("");
  const [resolution, setResolution] = useState("");
  const [escReason, setEscReason] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run(name: string, fn: () => Promise<unknown>, ok: string) {
    setBusy(name);
    setError(null);
    setMsg(null);
    try {
      await fn();
      setMsg(ok);
      await onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Action failed");
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card title="Officer actions">
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="text-xs font-semibold text-muted" htmlFor="dept">Assign department</label>
          <div className="mt-1 flex gap-2">
            <select id="dept" className={field} value={dept} onChange={(e) => setDept(e.target.value)}>
              <option value="">Choose…</option>
              {deps.map((d) => (
                <option key={d.department_id} value={d.department_id}>{d.department_id} {d.department_name}</option>
              ))}
            </select>
            <button type="button" className={btnPrimary} disabled={!dept || busy !== null || g.status === "CLOSED"}
              onClick={() => run("assign", () => officerApi.assign(g.id, dept), `Assigned to ${dept}`)}>
              Assign
            </button>
          </div>
        </div>

        <div>
          <label className="text-xs font-semibold text-muted" htmlFor="esc">Escalate to D020</label>
          <div className="mt-1 flex gap-2">
            <input id="esc" className={field} placeholder="Reason" value={escReason} onChange={(e) => setEscReason(e.target.value)} />
            <button type="button" className={btnGhost} disabled={escReason.trim().length < 2 || busy !== null}
              onClick={() => run("esc", () => officerApi.escalate(g.id, escReason.trim()), "Escalated to the District Grievance Coordination Cell")}>
              Escalate
            </button>
          </div>
        </div>

        <div className="sm:col-span-2">
          <label className="text-xs font-semibold text-muted" htmlFor="cat">Correct the category (saved as a learning example for the AI)</label>
          <div className="mt-1 flex flex-wrap gap-2">
            <select id="cat" className={`${field} sm:w-72`} value={cat} onChange={(e) => setCat(e.target.value)}>
              {cats.map((c) => (
                <option key={c.category_id} value={c.category_id}>
                  {c.category_id} {c.subcategory}{c.sensitive ? " (sensitive)" : ""}
                </option>
              ))}
            </select>
            <input className={`${field} flex-1`} placeholder="Why is the AI's category wrong?" value={catReason} onChange={(e) => setCatReason(e.target.value)} />
            <button type="button" className={btnGhost} disabled={!cat || cat === g.category_id || catReason.trim().length < 2 || busy !== null}
              onClick={() => run("cat", () => officerApi.changeCategory(g.id, cat, catReason.trim()), `Category changed to ${cat}`)}>
              Save correction
            </button>
          </div>
        </div>

        <div className="sm:col-span-2">
          <label className="text-xs font-semibold text-muted" htmlFor="res">Mark resolved (the citizen will be asked to confirm or dispute)</label>
          <div className="mt-1 flex gap-2">
            <input id="res" className={field} placeholder="What was done" value={resolution} onChange={(e) => setResolution(e.target.value)} />
            <button type="button" className={btnPrimary} disabled={!RESOLVABLE.has(g.status) || resolution.trim().length < 2 || busy !== null}
              onClick={() => run("res", () => officerApi.setStatus(g.id, "RESOLVED", resolution.trim()), "Marked resolved; citizen notified")}>
              Resolve
            </button>
          </div>
          {!RESOLVABLE.has(g.status) && <p className="mt-1 text-xs text-muted">Assign the case first (status {g.status}).</p>}
        </div>
      </div>
      {msg && <p role="status" className="mt-3 rounded-xl bg-brand-50 px-3 py-2 text-sm text-brand-ink">✓ {msg}</p>}
      <ErrorNote error={error} />
    </Card>
  );
}

// ---------- Copilot reply ----------

function Copilot({ g, onSent }: { g: Grievance; onSent: () => Promise<void> }) {
  const [note, setNote] = useState("");
  const [text, setText] = useState("");
  const [gloss, setGloss] = useState<string | null>(null);
  const [state, setState] = useState<"idle" | "drafting" | "sending">("idle");
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  return (
    <Card title="Reply to the citizen">
      <div className="flex flex-wrap gap-2">
        <input className={`${field} flex-1`} placeholder="Optional instruction for the AI draft, e.g. mention the team visits tomorrow"
          value={note} onChange={(e) => setNote(e.target.value)} />
        <button type="button" className={btnGhost} disabled={state !== "idle"}
          onClick={async () => {
            setState("drafting");
            setError(null);
            try {
              const d = await officerApi.draftReply(g.id, note.trim());
              setText(d.reply);
              setGloss(d.english_gloss);
            } catch (e) {
              setError(e instanceof Error ? e.message : "Draft failed");
            } finally {
              setState("idle");
            }
          }}>
          {state === "drafting" ? "Drafting…" : "✨ Draft with AI"}
        </button>
      </div>
      <textarea className={`${field} mt-2`} rows={4} lang={g.language} value={text} onChange={(e) => setText(e.target.value)}
        placeholder="Write or edit the reply. It is sent only when you press Send." aria-label="Reply text" />
      {gloss && <p className="mt-1 text-xs text-muted">AI draft in English: {gloss}</p>}
      <div className="mt-2 flex items-center gap-2">
        <button type="button" className={btnPrimary} disabled={text.trim().length < 2 || state !== "idle"}
          onClick={async () => {
            setState("sending");
            setError(null);
            try {
              const r = await officerApi.reply(g.id, text.trim());
              setResult(`Sent via ${r.sent.map((s) => s.channel).join(" + ")}`);
              setText("");
              setGloss(null);
              await onSent();
            } catch (e) {
              setError(e instanceof Error ? e.message : "Send failed");
            } finally {
              setState("idle");
            }
          }}>
          Send to citizen
        </button>
        <p className="text-xs text-muted">{g.sensitive ? "Sensitive case: in-app only." : "In-app + WhatsApp/email if the citizen gave a contact."}</p>
      </div>
      {result && <p role="status" className="mt-2 text-sm text-brand-ink">✓ {result}</p>}
      <ErrorNote error={error} />
    </Card>
  );
}
