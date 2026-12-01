// Text-to-speech in the browser (Web Speech API). Chrome on Android ships Hindi and Marathi
// voices; desktop browsers may only have Hindi. Marathi text is written in Devanagari, so a
// Hindi voice is a usable fallback when no Marathi voice exists.
import type { Lang } from "./api";

const LOCALES: Record<Lang, string[]> = { mr: ["mr-IN", "hi-IN"], hi: ["hi-IN"], en: ["en-IN", "en-GB", "en-US"] };

function voices(): Promise<SpeechSynthesisVoice[]> {
  return new Promise((resolve) => {
    const list = window.speechSynthesis.getVoices();
    if (list.length) return resolve(list);
    window.speechSynthesis.onvoiceschanged = () => resolve(window.speechSynthesis.getVoices());
    setTimeout(() => resolve(window.speechSynthesis.getVoices()), 1500);
  });
}

export function canSpeak(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window;
}

/** Speaks the text; resolves false if no suitable voice exists on this device. */
export async function speak(text: string, lang: Lang): Promise<boolean> {
  if (!canSpeak()) return false;
  const all = await voices();
  const voice = LOCALES[lang]
    .map((loc) => all.find((v) => v.lang.replace("_", "-").toLowerCase() === loc.toLowerCase()))
    .find(Boolean);
  if (!voice && lang !== "en") return false;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text.replace(/[✅❌]/g, ""));
  if (voice) {
    u.voice = voice;
    u.lang = voice.lang;
  }
  u.rate = 0.95;
  window.speechSynthesis.speak(u);
  return true;
}

export function stopSpeaking(): void {
  if (canSpeak()) window.speechSynthesis.cancel();
}
