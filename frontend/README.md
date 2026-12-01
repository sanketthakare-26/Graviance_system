# PRATISAAD frontend

Next.js 16 (App Router) + React 19 + Tailwind CSS 4. The full project documentation, setup and
design decisions are in the [root README](../README.md).

```powershell
copy .env.local.example .env.local   # backend URL, default http://localhost:8000
npm install
npm run dev                          # http://localhost:3000/citizen
```

| Path | What |
|---|---|
| `app/citizen/page.tsx` | Citizen chat (Phase 5) |
| `components/citizen/` | `ChatApp` (flow), `cards` (draft, safe mode, known issue, registered, track), `MicButton`, `MyComplaints` |
| `app/officer/*` | Officer dashboard: queue, `grievances/[id]`, incidents, alerts, map, ask (Phase 6); drill, mission-control, kavach, ledger, eval (Phase 7) |
| `components/officer/` | `Queue`, `CaseDetail` (Why? card, actions, copilot), `Incidents`, `Alerts`, `MapPanel` + `HotspotMap` (Leaflet, client-only), `AskDistrict`, `Charts`, `DrillPanel`, `MissionControl` (SSE), `Kavach`, `Ledger`, `EvalPanel` |
| `lib/officer-api.ts` | Typed client for the officer endpoints |
| `lib/api.ts` | Typed backend client |
| `lib/i18n.ts` | Marathi / Hindi / English interface text |
| `lib/recorder.ts` | Microphone → 16 kHz mono WAV in the browser |
| `lib/speak.ts` | Text-to-speech with the browser's voices |

Read `AGENTS.md` before changing framework code: this Next.js version differs from older guides.
