import Link from "next/link";

export default function Home() {
  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-2xl flex-col justify-center gap-6 px-5 py-10">
      <div>
        <p className="text-sm font-semibold uppercase tracking-widest text-brand-700">Nanded district · HackFusion 4.0</p>
        <h1 className="mt-1 text-4xl font-bold text-ink">
          प्रतिसाद <span className="text-brand-700">PRATISAAD</span>
        </h1>
        <p className="mt-2 text-lg text-muted">प्रत्येक तक्रारीला प्रतिसाद · Not just heard. Answered.</p>
      </div>

      <Link
        href="/citizen"
        className="group rounded-3xl bg-brand-800 p-6 text-white shadow-sm transition hover:bg-brand-700"
      >
        <span className="text-3xl" aria-hidden>
          🗣️
        </span>
        <span className="mt-2 block text-2xl font-bold">तक्रार नोंदवा · शिकायत करें · File a complaint</span>
        <span className="mt-1 block text-brand-100">
          मराठी, हिंदी किंवा English मध्ये लिहा किंवा बोला · Type or speak in Marathi, Hindi or English
        </span>
      </Link>

      <Link href="/officer" className="rounded-3xl border border-line bg-white p-6 transition hover:bg-brand-50">
        <span className="text-3xl" aria-hidden>
          🧑‍💼
        </span>
        <span className="mt-2 block text-xl font-bold text-ink">Officer dashboard</span>
        <span className="mt-1 block text-muted">
          Priority queue, Why? cards, incident groups, SLA alerts, hotspot map and “Ask the district”.
        </span>
      </Link>
    </main>
  );
}
