"use client";

import { useRef, useState } from "react";
import { api, type Lang, type Transcript } from "@/lib/api";
import { t } from "@/lib/i18n";
import { VoiceRecorder } from "@/lib/recorder";

type State = "idle" | "recording" | "transcribing";

export function MicButton({
  lang,
  disabled,
  onTranscript,
  onError,
  onState,
}: {
  lang: Lang;
  disabled?: boolean;
  onTranscript: (t: Transcript) => void;
  onError: (message: string) => void;
  onState?: (s: State) => void;
}) {
  const [state, setStateRaw] = useState<State>("idle");
  const rec = useRef<VoiceRecorder | null>(null);
  const setState = (s: State) => {
    setStateRaw(s);
    onState?.(s);
  };

  async function stop() {
    if (!rec.current) return;
    setState("transcribing");
    try {
      const wav = await rec.current.stop();
      onTranscript(await api.transcribe(wav, lang));
    } catch {
      onError(t("busyError", lang));
    } finally {
      rec.current = null;
      setState("idle");
    }
  }

  async function start() {
    if (!VoiceRecorder.supported()) return onError(t("micDenied", lang));
    const r = new VoiceRecorder();
    try {
      await r.start(() => void stop());
      rec.current = r;
      setState("recording");
    } catch {
      onError(t("micDenied", lang));
    }
  }

  const label = state === "recording" ? t("micStop", lang) : t("micStart", lang);
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      aria-pressed={state === "recording"}
      disabled={disabled || state === "transcribing"}
      onClick={() => (state === "recording" ? void stop() : void start())}
      className={`flex h-14 w-14 shrink-0 items-center justify-center rounded-full text-2xl transition disabled:opacity-50 ${
        state === "recording" ? "animate-pulse-ring bg-saffron-600 text-white" : "bg-brand-700 text-white hover:bg-brand-800"
      }`}
    >
      {state === "transcribing" ? "…" : state === "recording" ? "■" : "🎤"}
    </button>
  );
}
