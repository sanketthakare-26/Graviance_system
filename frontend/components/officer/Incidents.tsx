"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { officerApi, type Incident, type IncidentDetail } from "@/lib/officer-api";
import { btnGhost, btnPrimary, Card, ErrorNote, parseUtc, Pill } from "./ui";

export function Incidents() {
  const [list, setList] = useState<Incident[] | null>(null);
  const [details, setDetails] = useState<Record<string, IncidentDetail>>({});
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const l = await officerApi.incidents();
      setList(l);
      const d = await Promise.all(l.map((i) => officerApi.incident(i.id)));
      setDetails(Object.fromEntries(d.map((x) => [x.id, x])));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    }
  }, []);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch
    void load();
  }, [load]);

  const act = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Action failed");
    }
  };

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">
        The Duplicate agent groups complaints about the same problem (meaning + place + time). Every complaint keeps its own ID
        and updates. Confirm a group if it is right; split out any complaint that does not belong.
      </p>
      <ErrorNote error={error} />
      {list?.length === 0 && <p className="text-muted">No incident groups yet.</p>}
      {list?.map((i) => {
        const d = details[i.id];
        return (
          <Card key={i.id} title={`${i.id} · ${d?.subcategory ?? i.category_id}`}
            right={
              <div className="flex items-center gap-2">
                <Pill tone={i.confirmed_by_officer ? "brand" : "neutral"}>{i.status}</Pill>
                {!i.confirmed_by_officer && i.status !== "SPLIT" && (
                  <button type="button" className={btnPrimary} onClick={() => act(() => officerApi.confirmIncident(i.id))}>
                    Confirm group
                  </button>
                )}
              </div>
            }>
            <p className="text-sm text-ink">
              {d?.locality ? `${d.locality}, ` : ""}{i.taluka} · {i.member_count} complaints · since {parseUtc(i.created_at).toLocaleString("en-IN")}
            </p>
            <ul className="mt-3 divide-y divide-line">
              {d?.member_details.map((m) => (
                <li key={m.id} className="flex flex-wrap items-center gap-3 py-2 text-sm">
                  <Link href={`/officer/grievances/${m.id}`} className="font-mono text-xs font-semibold text-brand-ink hover:underline">{m.id}</Link>
                  <Pill>{m.status}</Pill>
                  <span className="text-xs text-muted">{m.citizen_ref}</span>
                  <span className="min-w-0 flex-1 truncate text-ink">{m.summary ?? "(details hidden: sensitive category)"}</span>
                  {i.status !== "SPLIT" && (d?.member_details.length ?? 0) > 1 && (
                    <button type="button" className={btnGhost} onClick={() => act(() => officerApi.splitIncident(i.id, m.id))}>
                      Not the same problem
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </Card>
        );
      })}
    </div>
  );
}
