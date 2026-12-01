import type { Metadata } from "next";
import { OfficerNav } from "@/components/officer/OfficerNav";
import { TokenBox } from "@/components/officer/TokenBox";
import { OFFICER_ID } from "@/lib/officer-api";

export const metadata: Metadata = { title: "Officer dashboard · PRATISAAD" };

export default function OfficerLayout({ children }: LayoutProps<"/officer">) {
  return (
    <div className="min-h-dvh bg-paper">
      <header className="bg-brand-800 text-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-4 px-4 py-3">
          <div className="mr-auto leading-tight">
            <p className="text-lg font-bold">प्रतिसाद · Officer dashboard</p>
            <p className="text-xs text-brand-100">Nanded district grievance cell · AI recommendations, human decisions</p>
          </div>
          <span className="rounded-full border border-white/30 px-3 py-1 text-xs">Signed in as {OFFICER_ID} (demo)</span>
          <TokenBox />
        </div>
        <OfficerNav />
      </header>
      <main className="mx-auto max-w-7xl px-4 py-5">{children}</main>
    </div>
  );
}
