// Typed client for the PRATISAAD backend (FastAPI). Only citizen-facing endpoints live here.

// Trailing slashes are stripped: "https://x.onrender.com/" + "/api/..." would give "//api/..." -> 404 on every call.
export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").trim().replace(/\/+$/, "");

export type Lang = "mr" | "hi" | "en";

export interface IntakeDraft {
  language: "mr" | "hi" | "en" | "mixed";
  description_original: string;
  description_en: string;
  category_guess: string;
  taluka: string | null;
  locality: string | null;
  urgency: "low" | "medium" | "high";
  affected: string;
  vulnerable_groups: string[];
  sensitive_hint: boolean;
  asks_to_bypass_rules: boolean;
  missing_fields: string[];
  follow_up_question: string | null;
  extraction_confidence: number;
}

export interface KnownIssue {
  incident_id: string | null;
  category: string;
  status: string;
  status_label: string;
  department: string | null;
  expected_by: string | null;
  can_still_file: boolean;
}

export interface DraftResponse {
  draft_id: string;
  draft: IntakeDraft;
  safe_mode: boolean;
  helpline_message: string | null;
  follow_up_question: string | null;
  ready_to_submit: boolean;
  confirmation_card: { title: string; lines: { label: string; value: string }[]; buttons: string[] };
  degraded: boolean;
  trace_id: string;
  known_issue: KnownIssue | null;
}

export interface SubmitResponse {
  message: string;
  safe_mode: boolean;
  helpline_message: string | null;
  grievance: { id: string; status: string; due_at: string | null; category: string | null };
}

export interface TrackResponse {
  id: string;
  status: string;
  status_label: string;
  language: string;
  due_at: string | null;
  latest_message: string | null;
  messages: { event: string; message: string; at: string }[];
  timeline: { status: string; label: string; at: string }[];
  dispute_count: number;
  can_confirm: boolean;
  can_dispute: boolean;
}

export interface Transcript {
  text: string;
  language: "mr" | "hi" | "en" | "mixed";
  confidence: number;
  trace_id: string;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new ApiError(0, "network");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  draft: (text: string, languageHint: Lang, traceId?: string) =>
    call<DraftResponse>("/api/intake/draft", json({ text, language_hint: languageHint, trace_id: traceId })),

  answer: (draftId: string, answer: string) =>
    call<DraftResponse>("/api/intake/draft", json({ draft_id: draftId, answer })),

  submit: (draftId: string, draft: IntakeDraft, contact: string | null, channel: "web" | "voice") =>
    call<SubmitResponse>("/api/intake/submit", json({ draft_id: draftId, draft, contact: contact || null, channel })),

  track: (id: string, lang: Lang) =>
    call<TrackResponse>(`/api/grievances/${encodeURIComponent(id)}/track?lang=${lang}`),

  confirm: (id: string) => call<unknown>(`/api/grievances/${encodeURIComponent(id)}/confirm`, json({})),

  dispute: (id: string, reason: string) =>
    call<unknown>(`/api/grievances/${encodeURIComponent(id)}/dispute`, json({ reason })),

  transcribe: (wav: Blob, languageHint: Lang) => {
    const form = new FormData();
    form.append("file", wav, "complaint.wav");
    form.append("language_hint", languageHint);
    return call<Transcript>("/api/stt", { method: "POST", body: form });
  },
};

export const GRV_PATTERN = /GRV-\d{4}-\d{5}/i;
