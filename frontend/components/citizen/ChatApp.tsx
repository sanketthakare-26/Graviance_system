"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  api,
  ApiError,
  GRV_PATTERN,
  type DraftResponse,
  type IntakeDraft,
  type KnownIssue,
  type Lang,
  type SubmitResponse,
  type TrackResponse,
} from "@/lib/api";
import { LANGS, t } from "@/lib/i18n";
import { rememberId, savedLang, saveLang } from "@/lib/storage";
import { DraftCard, KnownIssueCard, RegisteredCard, SafeCard, TrackCard } from "./cards";
import { MicButton } from "./MicButton";
import { MyComplaints } from "./MyComplaints";

type Msg =
  | { id: number; from: "bot"; kind: "greeting" }
  | { id: number; from: "me"; kind: "text"; text: string; voice?: boolean }
  | { id: number; from: "bot"; kind: "text"; text: string; tone?: "error" | "info" }
  | { id: number; from: "bot"; kind: "draft"; data: DraftResponse; channel: "web" | "voice" }
  | { id: number; from: "bot"; kind: "safe" }
  | { id: number; from: "bot"; kind: "known"; known: KnownIssue; data: DraftResponse; channel: "web" | "voice" }
  | { id: number; from: "bot"; kind: "registered"; res: SubmitResponse }
  | { id: number; from: "bot"; kind: "track"; data: TrackResponse };

// Omit that keeps each union member separate (plain Omit<Union, K> collapses the union).
type NewMsg = Msg extends infer M ? (M extends Msg ? Omit<M, "id"> : never) : never;

type Pending = { kind: "followup"; draftId: string; channel: "web" | "voice" } | null;
type Activity = "idle" | "thinking" | "submitting" | "recording" | "transcribing";

export function ChatApp() {
  const [lang, setLang] = useState<Lang>("mr");
  const [msgs, setMsgs] = useState<Msg[]>([{ id: 0, from: "bot", kind: "greeting" }]);
  const [input, setInput] = useState("");
  const [activity, setActivity] = useState<Activity>("idle");
  const [pending, setPending] = useState<Pending>(null);
  const [drawer, setDrawer] = useState(false);
  const nextId = useRef(1);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const stored = savedLang();
    // eslint-disable-next-line react-hooks/set-state-in-effect -- localStorage is only readable after hydration
    if (stored) setLang(stored);
  }, []);
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [msgs, activity]);

  const push = (...items: NewMsg[]) =>
    setMsgs((m) => [...m, ...items.map((x) => ({ ...x, id: nextId.current++ }) as Msg)]);
  const say = (text: string, tone?: "error" | "info") => push({ from: "bot", kind: "text", text, tone });

  function errorText(e: unknown): string {
    if (e instanceof ApiError) {
      if (e.status === 0) return t("networkError", lang);
      if (e.status === 404) return t("notFound", lang);
      if (e.status === 503 || e.status === 429) return t("busyError", lang);
      return e.message;
    }
    return t("networkError", lang);
  }

  function showDraft(data: DraftResponse, channel: "web" | "voice") {
    if (data.degraded) say(t("degraded", lang), "info");
    if (data.follow_up_question) {
      say(data.follow_up_question);
      setPending({ kind: "followup", draftId: data.draft_id, channel });
      return;
    }
    setPending(null);
    if (data.safe_mode) push({ from: "bot", kind: "safe" }, { from: "bot", kind: "draft", data, channel });
    else if (data.known_issue) push({ from: "bot", kind: "known", known: data.known_issue, data, channel });
    else push({ from: "bot", kind: "draft", data, channel });
  }

  async function track(id: string) {
    setActivity("thinking");
    try {
      push({ from: "bot", kind: "track", data: await api.track(id, lang) });
    } catch (e) {
      say(errorText(e), "error");
    } finally {
      setActivity("idle");
    }
  }

  async function handle(text: string, opts: { voice?: boolean; traceId?: string } = {}) {
    const clean = text.trim();
    if (!clean || activity !== "idle") return;
    push({ from: "me", kind: "text", text: clean, voice: opts.voice });
    setInput("");
    const channel = opts.voice ? "voice" : "web";

    const id = clean.match(GRV_PATTERN);
    if (id) return track(id[0].toUpperCase());

    setActivity("thinking");
    try {
      if (pending?.kind === "followup") {
        showDraft(await api.answer(pending.draftId, clean), pending.channel);
      } else {
        showDraft(await api.draft(clean, lang, opts.traceId), channel);
      }
    } catch (e) {
      say(errorText(e), "error");
    } finally {
      setActivity("idle");
    }
  }

  async function submit(data: DraftResponse, draft: IntakeDraft, contact: string, channel: "web" | "voice") {
    setActivity("submitting");
    try {
      const res = await api.submit(data.draft_id, draft, contact || null, channel);
      rememberId(res.grievance.id);
      push({ from: "bot", kind: "registered", res });
      if (res.safe_mode && !data.safe_mode) push({ from: "bot", kind: "safe" });
    } catch (e) {
      say(errorText(e), "error");
      throw e;
    } finally {
      setActivity("idle");
    }
  }

  const status: Record<Activity, string> = {
    idle: "",
    thinking: t("thinking", lang),
    submitting: t("submitting", lang),
    recording: t("listening", lang),
    transcribing: t("transcribing", lang),
  };

  return (
    <div className="mx-auto flex h-dvh w-full max-w-2xl flex-col bg-paper">
      {/* Header */}
      <header className="flex items-center gap-2 border-b border-line bg-brand-800 px-4 py-3 text-white">
        <Link href="/" className="mr-auto leading-tight" aria-label="PRATISAAD home">
          <span className="block text-xl font-bold">प्रतिसाद</span>
          <span className="block text-xs text-brand-100">{t("appTagline", lang)}</span>
        </Link>
        <button
          type="button"
          onClick={() => setDrawer(true)}
          className="min-h-11 rounded-xl border border-white/30 px-3 text-sm font-semibold hover:bg-white/10"
        >
          📋 {t("myComplaints", lang)}
        </button>
      </header>
      <nav aria-label="Language" className="flex gap-1 border-b border-line bg-white px-3 py-2">
        {LANGS.map((l) => (
          <button
            key={l.code}
            type="button"
            lang={l.code}
            aria-pressed={lang === l.code}
            onClick={() => {
              setLang(l.code);
              saveLang(l.code);
            }}
            className={`min-h-11 flex-1 rounded-xl text-base font-semibold ${
              lang === l.code ? "bg-brand-700 text-white" : "text-ink hover:bg-brand-50"
            }`}
          >
            {l.label}
          </button>
        ))}
      </nav>

      {/* Conversation */}
      <main className="flex-1 space-y-3 overflow-y-auto px-3 py-4" aria-live="polite" aria-relevant="additions">
        {msgs.map((m) => (
          <Bubble key={m.id} m={m}>
            {renderMsg(m)}
          </Bubble>
        ))}
        {msgs.length === 1 && (
          <div className="flex flex-wrap gap-2 pl-1">
            <Chip onClick={() => { say(t("newPrompt", lang)); inputRef.current?.focus(); }}>✍️ {t("quickFile", lang)}</Chip>
            <Chip onClick={() => { say(t("askId", lang)); inputRef.current?.focus(); }}>🔎 {t("quickTrack", lang)}</Chip>
          </div>
        )}
        <div ref={endRef} />
      </main>

      {/* Composer */}
      <footer className="border-t border-line bg-white px-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-2">
        <p className="min-h-5 text-sm text-muted" role="status">
          {status[activity]}
        </p>
        <form
          className="flex items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void handle(input);
          }}
        >
          <MicButton
            lang={lang}
            disabled={activity === "thinking" || activity === "submitting"}
            onState={(s) => setActivity(s === "idle" ? "idle" : s)}
            onError={(msg) => say(msg, "error")}
            onTranscript={(tr) => void handle(tr.text, { voice: true, traceId: tr.trace_id })}
          />
          <label className="sr-only" htmlFor="composer">
            {t("placeholder", lang)}
          </label>
          <textarea
            id="composer"
            ref={inputRef}
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void handle(input);
              }
            }}
            placeholder={t("placeholder", lang)}
            className="max-h-36 min-h-14 flex-1 resize-none rounded-2xl border border-line bg-paper px-4 py-3.5 text-ink"
          />
          <button
            type="submit"
            disabled={!input.trim() || activity !== "idle"}
            className="h-14 shrink-0 rounded-2xl bg-brand-700 px-5 font-semibold text-white disabled:opacity-40"
          >
            {t("send", lang)}
          </button>
        </form>
      </footer>

      {drawer && <MyComplaints lang={lang} onClose={() => setDrawer(false)} onPick={(id) => { setDrawer(false); void track(id); }} />}
    </div>
  );

  function renderMsg(m: Msg) {
    switch (m.kind) {
      case "greeting":
        return <p>{t("greeting", lang)}</p>;
      case "text":
        return m.from === "me" ? (
          <p>
            {"voice" in m && m.voice && <span aria-hidden>🎤 </span>}
            {m.text}
          </p>
        ) : (
          <p className={m.tone === "error" ? "text-danger-700" : m.tone === "info" ? "text-muted" : undefined}>{m.text}</p>
        );
      case "draft":
        return <DraftCard data={m.data} lang={lang} onSubmit={(d, c) => submit(m.data, d, c, m.channel)} />;
      case "safe":
        return <SafeCard lang={lang} />;
      case "known":
        return (
          <KnownIssueCard
            known={m.known}
            lang={lang}
            onFileAnyway={() => push({ from: "bot", kind: "draft", data: m.data, channel: m.channel })}
          />
        );
      case "registered":
        return <RegisteredCard res={m.res} lang={lang} onTrack={(id) => void track(id)} />;
      case "track":
        return (
          <TrackCard
            data={m.data}
            lang={lang}
            onConfirm={async (id) => {
              await api.confirm(id);
              say(t("thanksConfirm", lang));
              await track(id);
            }}
            onDispute={async (id, reason) => {
              await api.dispute(id, reason);
              await track(id);
            }}
          />
        );
    }
  }
}

function Bubble({ m, children }: { m: Msg; children: React.ReactNode }) {
  const card = ["draft", "safe", "known", "registered", "track"].includes(m.kind);
  if (card) return <div className="max-w-[92%]">{children}</div>;
  const mine = m.from === "me";
  return (
    <div className={`flex ${mine ? "justify-end" : "justify-start"}`}>
      <div
        className={`animate-rise max-w-[85%] rounded-2xl px-4 py-2.5 leading-relaxed ${
          mine ? "rounded-br-md bg-brand-700 text-white" : "rounded-bl-md border border-line bg-white"
        }`}
      >
        {children}
      </div>
    </div>
  );
}

function Chip({ children, onClick }: { children: React.ReactNode; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="min-h-11 rounded-full border border-brand-700/30 bg-white px-4 font-semibold text-brand-800 hover:bg-brand-50"
    >
      {children}
    </button>
  );
}
