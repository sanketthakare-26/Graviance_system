"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { API_URL } from "@/lib/api";
import { officerToken } from "@/lib/officer-api";
import { Card, Pill } from "./ui";

type Ev = {
  seq: number;
  kind: string;
  agent?: string;
  grievance_id?: string;
  draft_id?: string;
  trace_url?: string | null;
  gate?: string;
  rule?: string;
  category_id?: string;
  confidence?: number;
  incident_id?: string | null;
  taluka?: string;
  text?: string;
  output?: Record<string, unknown>;
  at: string;
};

// Node positions on a 1000 x 420 canvas
const NODES: Record<string, { x: number; y: number; label: string; sub: string }> = {
  Intake: { x: 70, y: 210, label: "Intake", sub: "draft · PII mask" },
  Memory: { x: 220, y: 210, label: "Memory", sub: "similar past cases" },
  Classifier: { x: 370, y: 210, label: "Classifier", sub: "LLM + kNN" },
  Duplicate: { x: 520, y: 210, label: "Duplicate", sub: "meaning+place+time" },
  PolicyGate: { x: 670, y: 210, label: "Policy gate", sub: "plain code" },
  ActionAgent: { x: 830, y: 110, label: "Action agent", sub: "assign · WO · webhook" },
  HumanQueue: { x: 830, y: 310, label: "Human queue", sub: "officer decides" },
  Notify: { x: 940, y: 210, label: "Notify", sub: "mr · hi · en" },
  SLAWatcher: { x: 300, y: 370, label: "SLA watcher", sub: "early warning" },
  DisputeAgent: { x: 520, y: 370, label: "Dispute agent", sub: "reopen · escalate" },
};
const EDGES: [string, string][] = [
  ["Intake", "Memory"], ["Memory", "Classifier"], ["Classifier", "Duplicate"], ["Duplicate", "PolicyGate"],
  ["PolicyGate", "ActionAgent"], ["PolicyGate", "HumanQueue"], ["ActionAgent", "Notify"], ["HumanQueue", "Notify"],
];
const W = 120, H = 54;

function summary(e: Ev): string {
  const o = e.output ?? {};
  if (e.agent === "Classifier" && o.classification) {
    const c = o.classification as { category_id?: string; confidence?: number };
    return `${c.category_id ?? "?"} · ${c.confidence?.toFixed(2) ?? ""}`;
  }
  if (e.agent === "PolicyGate" && o.gate) {
    const g = o.gate as { decision?: string; rule?: string };
    return `${g.decision === "AUTO_ROUTE" ? "AUTO" : "HUMAN"} · ${g.rule?.split("_")[0] ?? ""}`;
  }
  if (e.agent === "Duplicate" && o.duplicate) {
    const d = o.duplicate as { action?: string; incident_id?: string | null };
    return d.incident_id ? `→ ${d.incident_id}` : String(d.action ?? "");
  }
  if (e.agent === "ActionAgent" && o.route) return String((o.route as { work_order_id?: string }).work_order_id ?? "routed");
  if (e.agent === "Notify") return String(o.event ?? "");
  if (e.agent === "SLAWatcher") return `${o.alert} · risk ${(o.risk as number)?.toFixed?.(2) ?? ""}`;
  if (e.agent === "DisputeAgent") return `${o.type}${o.escalated ? " · escalated" : ""}`;
  if (e.agent === "Intake") return o.sensitive ? "sensitive" : String(o.language ?? "");
  return "";
}

export function MissionControl() {
  const [connected, setConnected] = useState(false);
  const [active, setActive] = useState<Record<string, number>>({});
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [last, setLast] = useState<Record<string, string>>({});
  const [edge, setEdge] = useState<string | null>(null);
  const [feed, setFeed] = useState<Ev[]>([]);
  const [rate, setRate] = useState(0);
  const stamps = useRef<number[]>([]);

  useEffect(() => {
    const tok = officerToken(); // EventSource cannot send headers: pass the token as a query parameter
    const es = new EventSource(`${API_URL}/api/events/stream${tok ? `?token=${encodeURIComponent(tok)}` : ""}`);
    es.onopen = () => setConnected(true);
    es.onerror = () => setConnected(false);
    es.onmessage = (m) => {
      const e: Ev = JSON.parse(m.data);
      const agent = e.agent;
      if (agent && NODES[agent]) {
        if (e.kind === "agent_start") setActive((a) => ({ ...a, [agent]: Date.now() }));
        if (e.kind === "agent_end") {
          setActive((a) => ({ ...a, [agent]: Date.now() - 900 }));
          setCounts((c) => ({ ...c, [agent]: (c[agent] ?? 0) + 1 }));
          const s = summary(e);
          if (s) setLast((l) => ({ ...l, [agent]: s }));
          const out = EDGES.find(([a, b]) => a === agent && (agent !== "PolicyGate" || b === (String((e.output?.gate as { decision?: string })?.decision) === "AUTO_ROUTE" ? "ActionAgent" : "HumanQueue")));
          if (out) setEdge(out.join(">"));
        }
      }
      if (e.kind === "pipeline_done" || e.kind === "drill") {
        setFeed((f) => [e, ...f].slice(0, 40));
        if (e.kind === "pipeline_done") {
          const now = Date.now();
          stamps.current = [...stamps.current.filter((t) => now - t < 60000), now];
          setRate(stamps.current.length);
        }
      }
    };
    return () => es.close();
  }, []);

  // fade nodes ~1.2 s after their last start
  const [, tick] = useState(0);
  useEffect(() => {
    const t = setInterval(() => tick((x) => x + 1), 300);
    return () => clearInterval(t);
  }, []);
  // eslint-disable-next-line react-hooks/purity -- the clock drives the glow fade on purpose
  const now = Date.now();
  const lit = (n: string) => active[n] !== undefined && now - active[n] < 1200;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-bold text-ink">Mission Control</h1>
        <Pill tone={connected ? "brand" : "neutral"}>{connected ? "● live" : "○ connecting…"}</Pill>
        <span className="text-sm text-muted">{rate} complaints in the last minute</span>
        <span className="ml-auto text-xs text-muted">
          File a complaint in <Link className="text-brand-700 underline" href="/citizen">/citizen</Link> or start the{" "}
          <Link className="text-brand-700 underline" href="/officer/drill">Monsoon Drill</Link> to watch the agents work.
        </span>
      </div>

      <Card title="Agents (live)">
        <svg viewBox="0 0 1010 420" className="w-full" role="img" aria-label="Live agent graph">
          <defs>
            <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0,0 L10,5 L0,10 z" fill="#9a9a9a" />
            </marker>
          </defs>
          {EDGES.map(([a, b]) => {
            const A = NODES[a], B = NODES[b];
            const hot = edge === `${a}>${b}`;
            return (
              <line key={`${a}-${b}`} x1={A.x + W / 2} y1={A.y} x2={B.x - W / 2} y2={B.y}
                    stroke={hot ? "#b45309" : "#c9c4b8"} strokeWidth={hot ? 3 : 1.5} markerEnd="url(#arrow)"
                    strokeDasharray={hot ? "6 4" : undefined} className={hot ? "animate-pulse" : undefined} />
            );
          })}
          {Object.entries(NODES).map(([key, n]) => {
            const on = lit(key);
            return (
              <g key={key} transform={`translate(${n.x - W / 2},${n.y - H / 2})`}>
                <rect width={W} height={H} rx={12} fill={on ? "#fdf0dc" : "#ffffff"} stroke={on ? "#b45309" : "#dcd8cf"} strokeWidth={on ? 3 : 1.5} />
                <text x={W / 2} y={20} textAnchor="middle" fontSize="13" fontWeight="700" fill="#1c2321">{n.label}</text>
                <text x={W / 2} y={36} textAnchor="middle" fontSize="10" fill="#5b6662">{last[key] ?? n.sub}</text>
                <text x={W - 8} y={H - 6} textAnchor="end" fontSize="10" fill="#5b6662">{counts[key] ?? 0}</text>
              </g>
            );
          })}
        </svg>
        <p className="mt-1 text-xs text-muted">
          A node glows while its agent runs; the small number is how many times it ran since you opened this page. Events carry ids and
          decisions only, never complaint text.
        </p>
      </Card>

      <Card title="Finished complaints">
        {feed.length === 0 ? (
          <p className="text-sm text-muted">Waiting for complaints…</p>
        ) : (
          <ul className="divide-y divide-line text-sm">
            {feed.map((e) => (
              <li key={e.seq} className="flex flex-wrap items-center gap-3 py-2">
                {e.kind === "drill" ? (
                  <span className="text-brand-800">🌧 {e.text}</span>
                ) : (
                  <>
                    <Link href={`/officer/grievances/${e.grievance_id}`} className="font-mono text-xs font-semibold text-brand-700 hover:underline">{e.grievance_id}</Link>
                    <span className="text-ink">{e.category_id ?? "unclassified"}</span>
                    <span className="tabular-nums text-muted">{e.confidence?.toFixed(2)}</span>
                    <Pill tone={e.gate === "AUTO_ROUTE" ? "brand" : "safe"}>{e.gate === "AUTO_ROUTE" ? "AUTO" : "HUMAN"} · {e.rule}</Pill>
                    {e.incident_id && <Pill>{e.incident_id}</Pill>}
                    <span className="text-xs text-muted">{e.taluka}</span>
                    {e.trace_url && <a className="ml-auto text-xs font-semibold text-brand-700 hover:underline" href={e.trace_url} target="_blank" rel="noreferrer">trace ↗</a>}
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
