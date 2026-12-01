"use client";

import { useState } from "react";
import { officerToken, setOfficerToken } from "@/lib/officer-api";

/** Enter the shared officer access token of a public deployment (kept in this browser only). */
export function TokenBox() {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  return (
    <div className="relative">
      <button type="button" onClick={() => { setValue(officerToken()); setOpen(!open); }}
              className="rounded-full border border-white/30 px-3 py-1 text-xs hover:bg-white/10" aria-expanded={open}>
        🔑 Access token
      </button>
      {open && (
        <form className="absolute right-0 z-30 mt-2 w-72 rounded-2xl border border-line bg-white p-3 text-ink shadow-lg"
              onSubmit={(e) => { e.preventDefault(); setOfficerToken(value.trim()); window.location.reload(); }}>
          <label className="block text-xs font-semibold text-muted" htmlFor="officer-token">Officer access token</label>
          <input id="officer-token" type="password" autoComplete="off" value={value} onChange={(e) => setValue(e.target.value)}
                 className="mt-1 w-full rounded-xl border border-line px-3 py-2 text-sm" />
          <p className="mt-1 text-[11px] text-muted">Needed only on a public deployment. Stored in this browser.</p>
          <div className="mt-2 flex gap-2">
            <button className="rounded-xl bg-brand-700 px-3 py-1.5 text-sm font-semibold text-white">Save</button>
            <button type="button" className="rounded-xl border border-line px-3 py-1.5 text-sm"
                    onClick={() => { setOfficerToken(""); window.location.reload(); }}>Clear</button>
          </div>
        </form>
      )}
    </div>
  );
}
