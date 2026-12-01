"use client";

import { useEffect, useState } from "react";
import { api, type Lang, type TrackResponse } from "@/lib/api";
import { t } from "@/lib/i18n";
import { savedIds } from "@/lib/storage";

export function MyComplaints({ lang, onClose, onPick }: { lang: Lang; onClose: () => void; onPick: (id: string) => void }) {
  const [rows, setRows] = useState<(TrackResponse | { id: string; error: true })[] | null>(null);

  useEffect(() => {
    let alive = true;
    Promise.all(
      savedIds().map((id) => api.track(id, lang).catch(() => ({ id, error: true as const }))),
    ).then((r) => alive && setRows(r));
    return () => {
      alive = false;
    };
  }, [lang]);

  return (
    <div className="fixed inset-0 z-20 flex items-end justify-center bg-ink/40 sm:items-center" role="dialog" aria-modal="true"
         aria-label={t("myComplaints", lang)} onClick={onClose}>
      <div className="max-h-[80dvh] w-full max-w-lg overflow-y-auto rounded-t-3xl bg-paper p-4 sm:rounded-3xl"
           onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-lg font-bold">📋 {t("myComplaints", lang)}</h2>
          <button type="button" onClick={onClose} className="min-h-11 rounded-xl px-3 font-semibold hover:bg-brand-50">
            {t("close", lang)}
          </button>
        </div>
        {rows === null ? (
          <p className="text-muted">…</p>
        ) : rows.length === 0 ? (
          <p className="text-muted">{t("noComplaints", lang)}</p>
        ) : (
          <ul className="space-y-2">
            {rows.map((r) => (
              <li key={r.id}>
                <button type="button" onClick={() => onPick(r.id)}
                        className="flex min-h-14 w-full items-center justify-between rounded-2xl border border-line bg-white px-4 py-3 text-left hover:bg-brand-50">
                  <span className="font-mono font-semibold">{r.id}</span>
                  <span className="text-sm text-brand-800">{"error" in r ? "—" : r.status_label}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
