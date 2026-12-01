"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const TABS = [
  { href: "/officer", label: "Queue" },
  { href: "/officer/incidents", label: "Incident groups" },
  { href: "/officer/alerts", label: "Alerts" },
  { href: "/officer/map", label: "Hotspot map" },
  { href: "/officer/ask", label: "Ask the district" },
  { href: "/officer/drill", label: "🌧 Monsoon Drill" },
  { href: "/officer/mission-control", label: "Mission Control" },
  { href: "/officer/kavach", label: "🛡 Kavach" },
  { href: "/officer/ledger", label: "Sakshi Ledger" },
  { href: "/officer/eval", label: "Eval" },
];

export function OfficerNav() {
  const path = usePathname();
  const active = (href: string) => (href === "/officer" ? path === "/officer" || path.startsWith("/officer/grievances") : path.startsWith(href));
  return (
    <nav aria-label="Dashboard sections" className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-3">
      {TABS.map((t) => (
        <Link
          key={t.href}
          href={t.href}
          aria-current={active(t.href) ? "page" : undefined}
          className={`whitespace-nowrap rounded-t-xl px-4 py-2.5 text-sm font-semibold ${
            active(t.href) ? "bg-paper text-brand-800" : "text-brand-100 hover:bg-white/10"
          }`}
        >
          {t.label}
        </Link>
      ))}
    </nav>
  );
}
