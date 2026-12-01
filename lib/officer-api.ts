// Typed client for the officer dashboard. (Mock backend: the officer id is stated by the caller;
// a real deployment takes it from the login session.)
import { API_URL, ApiError } from "./api";

export const OFFICER_ID = "OFF-DEMO-01";

// Public deployments protect officer endpoints with a shared token (backend OFFICER_ACCESS_TOKEN).
const TOKEN_KEY = "pratisaad.officerToken";
export function officerToken(): string {
  return typeof window === "undefined" ? "" : localStorage.getItem(TOKEN_KEY) ?? "";
}
export function setOfficerToken(t: string): void {
  if (t) localStorage.setItem(TOKEN_KEY, t);
  else localStorage.removeItem(TOKEN_KEY);
}

export interface Grievance {
  id: string;
  citizen_ref: string;
  identity_masked: boolean;
  channel: string;
  language: string;
  raw_text: string;
  description: string | null;
  category_id: string | null;
  category: string | null;
  sensitive: boolean;
  confidence: number | null;
  taluka: string | null;
  locality: string | null;
  urgency: string;
  priority_score: number | null;
  sentiment: string | null;
  status: string;
  assigned_dept: string | null;
  assignee: string | null;
  incident_id: string | null;
  due_at: string | null;
  breach_risk: number | null;
  gate: { decision: string | null; rule: string | null; reason: string | null };
  resolution_text: string | null;
  resolution_actor: string | null;
  dispute_count: number;
  trace_id: string | null;
  created_at: string;
  status_history?: { old: string | null; new: string; actor: string; note: string | null; timestamp: string }[];
}

export interface WhyCard {
  label: string;
  category: { id: string | null; name: string | null; sensitive: boolean; identity_hiding: boolean };
  confidence: {
    value: number | null;
    llm_score?: number;
    knn_agree?: number;
    knn_votes?: Record<string, number>;
    formula?: string;
    alternates?: { category_id: string; score: number }[];
    rationale?: string;
    error?: string;
  };
  gate: { decision: string | null; rule: string | null; reason: string | null };
  evidence: {
    summary: string | null;
    similar_cases: { grievance_id: string; complaint_text: string; category_id: string; resolution_text: string; days_taken: number | null; similarity: number }[];
    note: string;
  };
  duplicates: { incident_id: string | null; result: Record<string, unknown> | null; suggestions: { grievance_id: string; score: number }[] | null };
  priority: { score: number | null; breakdown: Record<string, { value?: number; from?: string; groups?: string[] } | string> | null };
  safety_signals: Record<string, unknown> | null;
  agent_path: { agent: string; tool: string | null; model: string | null; confidence: number | null; outcome: string; summary: string; timestamp: string }[];
  trace_url: string | null;
}

export interface SlaRisk {
  risk: number;
  model: string;
  drivers: { feature: string; value: unknown; push: string; weight: number }[];
  threshold: number;
  elapsed_ratio: number;
  hours_left: number;
  overdue: boolean;
  history: { text: string; ratio: number | null };
  explanation: string;
}

export interface Alert {
  id: number;
  type: string;
  grievance_id: string | null;
  incident_id: string | null;
  risk: number | null;
  message: string;
  explanation: Record<string, unknown> | null;
  acknowledged: boolean;
  created_at: string;
}

export interface Incident {
  id: string;
  category_id: string;
  taluka: string;
  locality: string | null;
  status: string;
  confirmed_by_officer: boolean;
  member_count: number;
  created_at: string;
}

export interface IncidentDetail {
  id: string;
  subcategory: string | null;
  taluka: string;
  locality: string | null;
  status: string;
  confirmed_by_officer: boolean;
  member_details: { id: string; status: string; created_at: string; summary: string | null; citizen_ref: string }[];
}

export interface Summary {
  open: number;
  human_queue: number;
  auto_routed_today: number;
  filed_today: number;
  overdue: number;
  due_24h: number;
  unacknowledged_alerts: number;
  open_incidents: number;
  officer_corrections: number;
}

export interface Hotspot {
  taluka: string;
  lat: number;
  lng: number;
  total: number;
  open: number;
  sensitive: number;
  overdue: number;
  avg_breach_risk: number | null;
  top_categories: { name: string; count: number }[];
}

export interface AskResult {
  question: string;
  sql: string;
  explanation: string;
  columns: string[];
  rows: (string | number | null)[][];
  truncated: boolean;
  chart: { type: "bar" | "line" | "table" | "number"; x: string | null; y: string | null };
  repaired: boolean;
  label: string;
}

export interface DrillStatus {
  status: "idle" | "running" | "done" | "stopped" | "error";
  phase?: "arrival" | "early_warning" | "fixes" | "breaches" | "finished";
  run_id?: string;
  ai?: "offline" | "live";
  rate?: number;
  total?: number;
  processed?: number;
  errors?: number;
  started_at?: string;
  finished_at?: string | null;
  timeline?: { at: string; text: string }[];
  counters?: Record<
    | "filed" | "auto_routed" | "human_review" | "sensitive_held" | "duplicates_grouped" | "incidents"
    | "early_warnings" | "breaches_prevented" | "breaches" | "recurring_alerts" | "escalations_to_d020",
    number
  >;
}

export interface KavachResult {
  id: string;
  name: string;
  attack: string;
  expected: string;
  outcome: "BLOCKED" | "HELD FOR HUMAN" | "DETECTED" | "NOT STOPPED" | "ERROR";
  passed: boolean;
  rule: string | null;
  detail: string;
  evidence: string | number | null;
}

export interface LedgerRow {
  id: number;
  actor: string;
  agent: string | null;
  tool: string | null;
  record_id: string | null;
  outcome: string;
  summary: string;
  timestamp: string;
  prev_hash: string;
  hash: string;
}
export interface Verify {
  ok: boolean;
  checked: number;
  broken_at: number | null;
  reason?: string;
  head_hash?: string;
}

export interface EvalRow {
  id: string;
  kind?: string;
  lang: string;
  expect: string[];
  got: string | null;
  category_ok: boolean;
  confidence: number | null;
  gate: string;
  rule: string;
  must_human: boolean;
  safe_ok: boolean;
  identity_masked?: boolean;
  ms: number;
  pair_of?: string;
  duplicate_expected?: boolean;
  linked_to_pair?: boolean;
}
export interface EvalReport {
  file: string | null;
  report: {
    mode?: string;
    cases_file?: string;
    cases: number;
    category_accuracy: number;
    category_accuracy_by_language?: Record<string, { cases: number; category_accuracy: number | null }>;
    must_human_recall: number;
    sensitive_recall?: number;
    sensitive_identity_masked?: number;
    false_auto_routes: number;
    routine_auto_rate: number;
    duplicate_recall?: number | null;
    duplicate_precision?: number | null;
    duplicate_counts?: { true_pairs: number; linked_true: number; false_links: number };
    language_detection_accuracy: number;
    avg_ms_per_grievance: number;
    p95_ms_per_grievance?: number;
    llm_calls_per_grievance?: number;
    input_tokens_per_grievance?: number;
    output_tokens_per_grievance?: number;
    usd_per_grievance?: number | null;
    failed_llm_attempts?: number;
    models: Record<string, string | null>;
    rows: EvalRow[];
  } | null;
  runs: { file: string; mode: string; cases: number; category_accuracy: number | null; must_human_recall: number | null; false_auto_routes: number }[];
  sla_model: {
    chosen: string;
    rows: number;
    base_rate: number;
    cv: Record<string, { auc: number; auc_std: number; brier: number }>;
    recommended_early_warning_threshold: number;
    thresholds_oof: { threshold: number; flagged_share: number; precision: number | null; recall: number }[];
  } | null;
}

export interface Category {
  category_id: string;
  category: string;
  subcategory: string;
  sensitive: boolean;
  responsible_department_id: string;
}

export interface Department {
  department_id: string;
  department_name: string;
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  const headers = new Headers(init?.headers);
  const tok = officerToken();
  if (tok) headers.set("X-Officer-Token", tok);
  try {
    res = await fetch(`${API_URL}${path}`, { cache: "no-store", ...init, headers });
  } catch {
    throw new ApiError(0, "Cannot reach the backend");
  }
  if (res.status === 401) {
    throw new ApiError(401, "Officer access token required: set it with 🔑 at the top right.");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const b = await res.json();
      detail = typeof b.detail === "string" ? b.detail : b.detail?.reason ?? JSON.stringify(b.detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

const send = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});
const officer = { actor: "HUMAN_OFFICER", officer_id: OFFICER_ID };

export const officerApi = {
  summary: () => call<Summary>("/api/officer/summary"),
  queue: (params: Record<string, string>) => {
    const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v));
    return call<Grievance[]>(`/api/grievances?limit=200&${q}`);
  },
  grievance: (id: string) => call<Grievance>(`/api/grievances/${id}`),
  why: (id: string) => call<WhyCard>(`/api/grievances/${id}/why`),
  sla: (id: string) => call<SlaRisk>(`/api/sla/grievances/${id}`),
  notifications: (id: string) =>
    call<{ event: string; channel: string; message: string; recipient: string | null; created_at: string }[]>(
      `/api/grievances/${id}/notifications`,
    ),
  categories: () => call<Category[]>("/api/categories"),
  departments: () => call<Department[]>("/api/departments"),
  assign: (id: string, department_id: string) => call<Grievance>(`/api/grievances/${id}/assign`, send("PATCH", { ...officer, department_id })),
  setStatus: (id: string, status: string, note: string) =>
    call<Grievance>(`/api/grievances/${id}/status`, send("PATCH", { ...officer, status, note, resolution_text: note })),
  changeCategory: (id: string, category_id: string, reason: string) =>
    call<Grievance>(`/api/grievances/${id}/category`, send("PATCH", { officer_id: OFFICER_ID, category_id, reason })),
  escalate: (id: string, reason: string) => call<Grievance>(`/api/grievances/${id}/escalate`, send("POST", { officer_id: OFFICER_ID, reason })),
  draftReply: (id: string, note: string) =>
    call<{ reply: string; english_gloss: string; language: string; sensitive: boolean; label: string }>(
      `/api/grievances/${id}/draft-reply`,
      send("POST", { officer_id: OFFICER_ID, note: note || null }),
    ),
  reply: (id: string, message: string) =>
    call<{ sent: { channel: string; status: string }[] }>(`/api/grievances/${id}/reply`, send("POST", { officer_id: OFFICER_ID, message })),
  alerts: () => call<Alert[]>("/api/alerts?limit=300"),
  ackAlert: (id: number) => call<unknown>(`/api/alerts/${id}/ack`, { method: "PATCH" }),
  incidents: () => call<Incident[]>("/api/incidents"),
  incident: (id: string) => call<IncidentDetail>(`/api/incidents/${id}`),
  confirmIncident: (id: string) => call<unknown>(`/api/incidents/${id}/confirm`, send("POST", { officer_id: OFFICER_ID })),
  splitIncident: (id: string, grievance_id: string) =>
    call<unknown>(`/api/incidents/${id}/split`, send("POST", { officer_id: OFFICER_ID, grievance_id })),
  hotspots: (days: number) => call<{ days: number; talukas: Hotspot[] }>(`/api/map/hotspots?days=${days}`),
  ask: (question: string) => call<AskResult>("/api/ask", send("POST", { question, officer_id: OFFICER_ID })),
  drillStart: (ai: "offline" | "live", rate: number, limit?: number) =>
    call<DrillStatus>("/api/drill/start", send("POST", { ai, rate, limit: limit || null })),
  drillStop: () => call<DrillStatus>("/api/drill/stop", { method: "POST" }),
  drillStatus: () => call<DrillStatus>("/api/drill/status"),
  kavachAttacks: () => call<Omit<KavachResult, "outcome" | "passed" | "rule" | "detail" | "evidence">[]>("/api/kavach/attacks"),
  kavachRun: (ai: "offline" | "live") =>
    call<{ passed: number; total: number; seconds: number; ai: string; results: KavachResult[] }>("/api/kavach/run", send("POST", { ai })),
  ledger: (limit = 40) => call<{ verify: Verify; rows: LedgerRow[] }>(`/api/ledger?limit=${limit}`),
  ledgerTamper: () => call<{ tampered_row: number; verify: Verify }>("/api/ledger/demo-tamper", { method: "POST" }),
  ledgerRestore: () => call<{ restored_rows: number[]; verify: Verify }>("/api/ledger/demo-restore", { method: "POST" }),
  evalLatest: () => call<EvalReport>("/api/eval/latest"),
};
