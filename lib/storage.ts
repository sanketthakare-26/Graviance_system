// Complaint numbers filed from this device, kept only in the browser (no account needed).
import type { Lang } from "./api";

const IDS_KEY = "pratisaad.complaints";
const LANG_KEY = "pratisaad.lang";

export function savedIds(): string[] {
  try {
    return JSON.parse(localStorage.getItem(IDS_KEY) ?? "[]");
  } catch {
    return [];
  }
}

export function rememberId(id: string): void {
  const ids = savedIds().filter((x) => x !== id);
  localStorage.setItem(IDS_KEY, JSON.stringify([id, ...ids].slice(0, 30)));
}

export function savedLang(): Lang | null {
  const v = typeof window !== "undefined" ? localStorage.getItem(LANG_KEY) : null;
  return v === "mr" || v === "hi" || v === "en" ? v : null;
}

export function saveLang(lang: Lang): void {
  localStorage.setItem(LANG_KEY, lang);
}
