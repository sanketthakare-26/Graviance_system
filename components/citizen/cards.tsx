"use client";

import { useState } from "react";
import type { DraftResponse, IntakeDraft, KnownIssue, Lang, SubmitResponse, TrackResponse } from "@/lib/api";
import { t } from "@/lib/i18n";
import { TALUKAS, talukaLabel } from "@/lib/places";
import { speak } from "@/lib/speak";

const card = "rounded-2xl border border-line bg-white p-4 shadow-sm";
const btn = "min-h-12 rounded-xl px-4 font-semibold transition active:scale-[0.98] disabled:opacity-50";
const btnPrimary = `${btn} bg-brand-700 text-white hover:bg-brand-800`;
const btnGhost = `${btn} border border-line bg-white text-ink hover:bg-brand-50`;
const field = "w-full rounded-xl border border-line bg-white px-3 py-2.5 text-ink";

function fmtDate(iso: string | null, lang: Lang): string {
  if (!iso) return "—";
  const d = new Date(iso.endsWith("Z") ? iso : `${iso}Z`);
  // Western digits everywhere, matching the official messages ("2026-12-03")
  return d.toLocaleDateString(lang === "en" ? "en-IN" : `${lang}-IN`, {
    day: "numeric",
    month: "long",
    year: "numeric",
    numberingSystem: "latn",
  });
}

export function ListenButton({ text, lang }: { text: string; lang: Lang }) {
  const [missing, setMissing] = useState(false);
  return (
    <span className="inline-flex flex-col">
      <button
        type="button"
        className={`${btnGhost} min-h-10 py-1 text-sm`}
        onClick={async () => setMissing(!(await speak(text, lang)))}
        aria-label={t("listen", lang)}
      >
        🔊 {t("listen", lang)}
      </button>
      {missing && <span className="mt-1 text-xs text-muted">{t("noVoice", lang)}</span>}
    </span>
  );
}

// ---------- Draft confirmation ----------

export function DraftCard({
  data,
  lang,
  onSubmit,
}: {
  data: DraftResponse;
  lang: Lang;
  onSubmit: (draft: IntakeDraft, contact: string) => Promise<void>;
}) {
  const [draft, setDraft] = useState<IntakeDraft>(data.draft);
  const [editing, setEditing] = useState(false);
  const [contact, setContact] = useState("");
  const [state, setState] = useState<"idle" | "busy" | "done">("idle");
  const urgencyLabel = { low: t("urgencyLow", lang), medium: t("urgencyMedium", lang), high: t("urgencyHigh", lang) };
  const place = [draft.locality, talukaLabel(draft.taluka, lang)].filter((x) => x && x !== "—").join(", ") || "—";

  return (
    <div className={`${card} animate-rise`} aria-label={data.confirmation_card.title}>
      <p className="font-semibold text-brand-800">{data.confirmation_card.title}</p>
      <p className="mt-0.5 text-sm text-muted">{t("aiNote", lang)}</p>

      {!editing ? (
        <dl className="mt-3 space-y-2">
          <Row label={t("problem", lang)} value={draft.description_original} />
          <Row label={`${t("locality", lang)} / ${t("taluka", lang)}`} value={place} />
          <Row label={t("urgency", lang)} value={urgencyLabel[draft.urgency]} />
        </dl>
      ) : (
        <div className="mt-3 space-y-3">
          <label className="block text-sm font-medium">
            {t("problem", lang)}
            <textarea
              className={`${field} mt-1`}
              rows={3}
              value={draft.description_original}
              onChange={(e) => setDraft({ ...draft, description_original: e.target.value })}
            />
          </label>
          <label className="block text-sm font-medium">
            {t("taluka", lang)}
            <select
              className={`${field} mt-1`}
              value={draft.taluka ?? ""}
              onChange={(e) => setDraft({ ...draft, taluka: e.target.value || null })}
            >
              <option value="">{t("chooseTaluka", lang)}</option>
              {TALUKAS.map((x) => (
                <option key={x.value} value={x.value}>
                  {lang === "en" ? x.value : `${x.mr} (${x.value})`}
                </option>
              ))}
            </select>
          </label>
          <label className="block text-sm font-medium">
            {t("locality", lang)}
            <input
              className={`${field} mt-1`}
              value={draft.locality ?? ""}
              onChange={(e) => setDraft({ ...draft, locality: e.target.value || null })}
            />
          </label>
          <fieldset>
            <legend className="text-sm font-medium">{t("urgency", lang)}</legend>
            <div className="mt-1 grid grid-cols-3 gap-2">
              {(["low", "medium", "high"] as const).map((u) => (
                <button
                  type="button"
                  key={u}
                  aria-pressed={draft.urgency === u}
                  onClick={() => setDraft({ ...draft, urgency: u })}
                  className={`${btn} min-h-11 border ${draft.urgency === u ? "border-brand-700 bg-brand-50 text-brand-800" : "border-line bg-white"}`}
                >
                  {urgencyLabel[u]}
                </button>
              ))}
            </div>
          </fieldset>
        </div>
      )}

      <label className="mt-4 block text-sm font-medium">
        {t("contact", lang)}
        <input
          className={`${field} mt-1`}
          autoComplete="tel"
          value={contact}
          onChange={(e) => setContact(e.target.value)}
          disabled={state !== "idle"}
        />
        <span className="mt-1 block text-xs font-normal text-muted">🔒 {t("contactNote", lang)}</span>
      </label>

      {state !== "done" && (
        <div className="mt-4 flex gap-2">
          <button type="button" className={btnGhost} onClick={() => setEditing(!editing)} disabled={state === "busy"}>
            {editing ? t("done", lang) : t("edit", lang)}
          </button>
          <button
            type="button"
            className={`${btnPrimary} flex-1`}
            disabled={state === "busy"}
            onClick={async () => {
              setState("busy");
              try {
                await onSubmit(draft, contact.trim());
                setState("done");
              } catch {
                setState("idle");
              }
            }}
          >
            {state === "busy" ? t("submitting", lang) : t("submit", lang)}
          </button>
        </div>
      )}
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs font-medium uppercase tracking-wide text-muted">{label}</dt>
      <dd className="text-ink">{value}</dd>
    </div>
  );
}

// ---------- Safe mode ----------

export function SafeCard({ lang }: { lang: Lang }) {
  const lines: [string, string][] = [
    ["112", t("call112", lang)],
    ["1098", t("call1098", lang)],
    ["181", t("call181", lang)],
  ];
  return (
    <div className="animate-rise rounded-2xl border border-safe-200 bg-safe-50 p-4" role="note">
      <p className="text-lg font-semibold text-safe-700">💜 {t("safeTitle", lang)}</p>
      <p className="mt-1 text-ink">{t("safeBody", lang)}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        {lines.map(([num, label]) => (
          <a
            key={num}
            href={`tel:${num}`}
            className="flex min-h-12 flex-1 basis-52 items-center justify-center whitespace-nowrap rounded-xl bg-safe-700 px-3 font-semibold text-white"
          >
            📞 {label}
          </a>
        ))}
      </div>
    </div>
  );
}

// ---------- Known issue (repeat-complaint notice) ----------

export function KnownIssueCard({ known, lang, onFileAnyway }: { known: KnownIssue; lang: Lang; onFileAnyway: () => void }) {
  const [used, setUsed] = useState(false);
  return (
    <div className="animate-rise rounded-2xl border border-saffron-600/30 bg-saffron-100 p-4">
      <p className="font-semibold text-saffron-600">ℹ️ {t("knownTitle", lang)}</p>
      <p className="mt-1">{t("knownBody", lang)}</p>
      <dl className="mt-2 space-y-1 text-sm">
        {known.incident_id && <Row label="Incident" value={known.incident_id} />}
        <Row label={t("problem", lang)} value={known.category} />
        <Row label={t("status", lang)} value={`${known.status_label}${known.department ? ` · ${known.department}` : ""}`} />
        <Row label={t("expectedBy", lang)} value={fmtDate(known.expected_by, lang)} />
      </dl>
      {!used && (
        <button type="button" className={`${btnGhost} mt-3 w-full`} onClick={() => { setUsed(true); onFileAnyway(); }}>
          {t("fileAnyway", lang)}
        </button>
      )}
    </div>
  );
}

// ---------- Registered ----------

export function RegisteredCard({ res, lang, onTrack }: { res: SubmitResponse; lang: Lang; onTrack: (id: string) => void }) {
  return (
    <div className={`${card} animate-rise border-brand-100`}>
      <p className="text-sm font-medium text-brand-700">✅ {t("registeredTitle", lang)}</p>
      <p className="mt-1 font-mono text-2xl font-bold tracking-wide text-ink">{res.grievance.id}</p>
      <p className="mt-2">{res.message}</p>
      <p className="mt-1 text-sm text-muted">
        {t("expectedBy", lang)}: {fmtDate(res.grievance.due_at, lang)}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <ListenButton text={`${res.message}`} lang={lang} />
        <button type="button" className={`${btnGhost} min-h-10 py-1 text-sm`} onClick={() => onTrack(res.grievance.id)}>
          🔎 {t("checkStatus", lang)}
        </button>
      </div>
    </div>
  );
}

// ---------- Track ----------

export function TrackCard({
  data,
  lang,
  onConfirm,
  onDispute,
}: {
  data: TrackResponse;
  lang: Lang;
  onConfirm: (id: string) => Promise<void>;
  onDispute: (id: string, reason: string) => Promise<void>;
}) {
  const [mode, setMode] = useState<"idle" | "dispute" | "busy" | "done">("idle");
  const [reason, setReason] = useState("");
  const recent = data.messages.slice(-3).reverse();
  const spoken = `${data.id}. ${t("status", lang)}: ${data.status_label}. ${data.latest_message ?? ""}`;

  return (
    <div className={`${card} animate-rise`}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="font-mono text-sm text-muted">{data.id}</p>
          <p className="text-lg font-semibold text-brand-800">{data.status_label}</p>
          <p className="text-sm text-muted">
            {t("expectedBy", lang)}: {fmtDate(data.due_at, lang)}
          </p>
        </div>
        <ListenButton text={spoken} lang={lang} />
      </div>

      <ol className="mt-3 flex flex-wrap gap-x-2 gap-y-1 text-sm" aria-label={t("status", lang)}>
        {data.timeline.map((s, i) => (
          <li key={`${s.status}-${i}`} className="flex items-center gap-2">
            <span className={`rounded-full px-2 py-0.5 ${i === data.timeline.length - 1 ? "bg-brand-700 text-white" : "bg-brand-50 text-brand-800"}`}>
              {s.label}
            </span>
            {i < data.timeline.length - 1 && <span aria-hidden className="text-muted">→</span>}
          </li>
        ))}
      </ol>

      {recent.length > 0 && (
        <div className="mt-3 space-y-2 border-t border-line pt-3">
          <p className="text-xs font-medium uppercase tracking-wide text-muted">{t("updates", lang)}</p>
          {recent.map((m, i) => (
            <p key={i} className="text-sm">
              {m.message}
            </p>
          ))}
        </div>
      )}

      {data.can_confirm && mode !== "done" && (
        <div className="mt-4 rounded-xl bg-brand-50 p-3">
          <p className="font-semibold">{t("fixedQuestion", lang)}</p>
          {mode !== "dispute" ? (
            <div className="mt-2 grid grid-cols-2 gap-2">
              <button
                type="button"
                className={btnPrimary}
                disabled={mode === "busy"}
                onClick={async () => {
                  setMode("busy");
                  try {
                    await onConfirm(data.id);
                    setMode("done");
                  } catch {
                    setMode("idle");
                  }
                }}
              >
                {t("yesConfirm", lang)}
              </button>
              <button type="button" className={btnGhost} disabled={mode === "busy"} onClick={() => setMode("dispute")}>
                {t("noDispute", lang)}
              </button>
            </div>
          ) : (
            <DisputeForm
              lang={lang}
              reason={reason}
              setReason={setReason}
              onCancel={() => setMode("idle")}
              onSend={async () => {
                setMode("busy");
                try {
                  await onDispute(data.id, reason.trim());
                  setMode("done");
                } catch {
                  setMode("dispute");
                }
              }}
            />
          )}
        </div>
      )}

      {!data.can_confirm && data.can_dispute && mode !== "done" && (
        <div className="mt-4">
          {mode !== "dispute" ? (
            <button type="button" className={`${btnGhost} w-full`} onClick={() => setMode("dispute")}>
              {t("noDispute", lang)}
            </button>
          ) : (
            <DisputeForm
              lang={lang}
              reason={reason}
              setReason={setReason}
              onCancel={() => setMode("idle")}
              onSend={async () => {
                setMode("busy");
                try {
                  await onDispute(data.id, reason.trim());
                  setMode("done");
                } catch {
                  setMode("dispute");
                }
              }}
            />
          )}
        </div>
      )}
    </div>
  );
}

function DisputeForm({
  lang,
  reason,
  setReason,
  onSend,
  onCancel,
}: {
  lang: Lang;
  reason: string;
  setReason: (v: string) => void;
  onSend: () => void;
  onCancel: () => void;
}) {
  return (
    <div className="mt-2 space-y-2">
      <label className="block text-sm font-medium">
        {t("disputeAsk", lang)}
        <textarea className={`${field} mt-1`} rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />
      </label>
      <div className="flex gap-2">
        <button type="button" className={btnGhost} onClick={onCancel}>
          {t("cancel", lang)}
        </button>
        <button type="button" className={`${btnPrimary} flex-1`} disabled={reason.trim().length < 2} onClick={onSend}>
          {t("disputeSend", lang)}
        </button>
      </div>
    </div>
  );
}
