"""Monsoon Day drill: replay ~150 new complaints through the REAL pipeline, then a compressed
"next day" so early warnings, fixes and breaches all happen in a few minutes.

Timeline
  1. arrival   complaints arrive at `rate` per second (confirmed drafts: the citizen already pressed
               Submit) -> memory, classifier, duplicate agent, policy gate, action agent, notifications
  2. +18 h     SLA watcher run "18 hours later": early warnings (SLA_RISK) + recurrence alerts
  3. fixes     ~2/3 of the warned cases are fixed before their deadline: departments complete the AI's
               work orders (AUTO path) and a duty officer resolves warned cases from the human queue
  4. +40 h     SLA watcher run "40 hours later": remaining overdue cases -> SLA_BREACH + escalation

AI modes
  offline  quota-free: keyword rules ("offline-rules-v1") + an offline embedder. Labelled as such in
           the audit log. Classification quality is NOT the point of the drill; it is measured with
           real Gemini in eval/ (100% on 24 unseen cases).
  live     the configured models (Gemini). 150 complaints x 3 calls needs a paid key.

All drill complaints have channel="simulator", so they can be told apart everywhere.
Run it on a demo database (python -m app.db.seed --reset) - the audit log is append-only by design.
"""
import json
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select

from app.agents.graph import run_pipeline
from app.api.schemas import GrievanceCreate
from app.config import BACKEND_DIR
from app.db.models import Alert, Category, Grievance, WebhookEvent, WorkOrder
from app.db.session import SessionLocal
from app.jobs.sla_watcher import run_sla_check
from app.services.actions import (Actor, ActionError, PolicyBlocked, assign_department, complete_work_order,
                                  set_status)
from app.services.embeddings import use_embedder
from app.services.events import emit
from app.services.grievance_service import create_grievance_record
from app.services.llm import get_llm, use_llm
from app.services.privacy import is_protected
from app.services.safety_terms import injection_matches, sensitive_matches
from app.utils import iso, utcnow

SCENARIOS = BACKEND_DIR.parent / "simulator" / "scenarios"


class DrillBusy(RuntimeError):
    pass


class Drill:
    def __init__(self):
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.state: dict = {"status": "idle"}

    # ---------- control ----------
    def start(self, scenario: str = "monsoon_day", rate: float = 1.5, limit: int | None = None,
              ai: str = "offline") -> dict:
        path = SCENARIOS / f"{scenario}.jsonl"
        if not path.exists():
            raise FileNotFoundError(f"Scenario {scenario} not found (run simulator/generator.py)")
        items = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        items = items[:limit] if limit else items
        with self._lock:
            if self._thread and self._thread.is_alive():
                raise DrillBusy("A drill is already running")
            self._stop.clear()
            self.state = {"status": "running", "phase": "arrival", "run_id": uuid.uuid4().hex[:8], "scenario": scenario,
                          "ai": ai, "rate": rate, "total": len(items), "processed": 0, "errors": 0,
                          "started_at": utcnow(), "finished_at": None, "timeline": []}
            self._thread = threading.Thread(target=self._run, args=(items,), daemon=True, name="monsoon-drill")
            self._thread.start()
        return self.status()

    def stop(self) -> dict:
        self._stop.set()
        return self.status()

    # ---------- the run ----------
    def _note(self, text: str) -> None:
        self.state["timeline"].append({"at": iso(utcnow()), "text": text})
        emit("drill", run_id=self.state["run_id"], phase=self.state.get("phase"), text=text)

    def _run(self, items: list[dict]) -> None:
        if self.state["ai"] == "offline":
            from app.services.fake_ai import FakeEmbedder, OfflineRulesLLM

            llm, embedder = OfflineRulesLLM(), FakeEmbedder()
        else:
            llm, embedder = get_llm(), None
        try:
            with use_llm(llm):
                if embedder is not None:
                    with use_embedder(embedder):
                        self._arrivals(items, llm)
                else:
                    self._arrivals(items, llm)
                if not self._stop.is_set():
                    self._next_day()
            self.state["status"] = "stopped" if self._stop.is_set() else "done"
        except Exception as e:  # never leave the drill "running" forever
            self.state["status"] = "error"
            self._note(f"Drill error: {type(e).__name__}: {str(e)[:200]}")
        finally:
            self.state["finished_at"] = utcnow()
            self.state["phase"] = "finished"
            self._note(f"Drill {self.state['status']}.")

    def _arrivals(self, items: list[dict], llm) -> None:
        self._note(f"Monsoon Day begins: {len(items)} complaints incoming (AI: {self.state['ai']}).")
        gap = 1.0 / max(self.state["rate"], 0.1)
        for item in items:
            if self._stop.is_set():
                self._note("Stopped by the operator.")
                return
            t0 = time.monotonic()
            try:
                with SessionLocal() as db:
                    g = create_grievance_record(db, GrievanceCreate(
                        raw_text=item["text"], language=item["language"], channel="simulator", taluka=item["taluka"],
                        locality=item.get("locality"), description=item.get("text_en"), urgency=item["urgency"],
                        affected=item["affected"]), run_gate=False)
                    text = f"{item['text']} {item.get('text_en', '')}"
                    run_pipeline(db, llm, g.id, {
                        "description_en": item.get("text_en") or item["text"], "category_guess": "",
                        "affected": item["affected"], "vulnerable_groups": [],
                        "sensitive_hint": bool(sensitive_matches(text)), "sensitive_terms": sensitive_matches(text),
                        "asks_to_bypass_rules": bool(injection_matches(text)), "injection_terms": injection_matches(text),
                        "pii_masked": []})
            except Exception:
                self.state["errors"] += 1
            self.state["processed"] += 1
            time.sleep(max(0.0, gap - (time.monotonic() - t0)))
        self._note("All complaints received and processed.")

    def _drill_ids(self, db) -> list[str]:
        return list(db.scalars(select(Grievance.id).where(Grievance.channel == "simulator",
                                                          Grievance.created_at >= self.state["started_at"])))

    def _next_day(self) -> None:
        self.state["phase"] = "early_warning"
        with SessionLocal() as db:
            s = run_sla_check(db, utcnow() + timedelta(hours=18))
        self._note(f"+18 h: SLA watcher raised {s['sla_risk_alerts']} early warnings and "
                   f"{s['recurring_alerts']} recurring-issue alerts.")
        time.sleep(2)

        self.state["phase"] = "fixes"
        by_dept = by_officer = 0
        with SessionLocal() as db:
            ids = set(self._drill_ids(db))
            warned = sorted(set(db.scalars(select(Alert.grievance_id).where(
                Alert.type == "SLA_RISK", Alert.grievance_id.in_(ids)))))
            for i, gid in enumerate(warned):
                if i % 3 == 2:  # a third of the warned cases stays undone -> those become real breaches
                    continue
                g = db.get(Grievance, gid)
                if g.status in ("RESOLVED", "CLOSED"):
                    continue
                wo = db.scalar(select(WorkOrder).where(WorkOrder.grievance_id == gid, WorkOrder.status == "SENT"))
                try:
                    if wo is not None and g.gate_decision == "AUTO_ROUTE":
                        # the department reports back on the AI's work order -> Action agent resolves (AUTO path)
                        complete_work_order(db, wo, success=True, note="Cleared by the field team after the early warning",
                                            actor=Actor(actor="AI_SYSTEM", agent="ActionAgent", model="policy-gate-rules-v2",
                                                        confidence=g.confidence or 0.0, trace_id=g.trace_id,
                                                        reason="Drill: department completed"))
                        by_dept += 1
                    else:
                        # a duty officer works the warned case from the human queue
                        cat = db.get(Category, g.category_id) if g.category_id else None
                        officer = Actor(actor="HUMAN_OFFICER", officer_id="DRILL-DUTY-OFFICER", trace_id=g.trace_id,
                                        reason="Drill: acted on the early warning")
                        if g.status in ("SUBMITTED", "IN_REVIEW", "REOPENED"):
                            assign_department(db, g, cat.responsible_department_id if cat else "D020", officer, notify=False)
                        set_status(db, g, "RESOLVED", officer, note="Resolved by the duty officer after the early warning")
                        by_officer += 1
                except (ActionError, PolicyBlocked):
                    pass
        self._note(f"Acted on the warnings: {by_dept} fixed by departments (work orders), {by_officer} by duty officers, "
                   f"all before their deadline.")
        time.sleep(2)

        self.state["phase"] = "breaches"
        with SessionLocal() as db:
            s = run_sla_check(db, utcnow() + timedelta(hours=40))
        self._note(f"+40 h: {s['sla_breach_alerts']} cases still overdue -> SLA_BREACH, escalated to D020.")

    # ---------- live numbers ----------
    def status(self) -> dict:
        st = dict(self.state)
        if st.get("status") == "idle":
            return st
        with SessionLocal() as db:
            ids = self._drill_ids(db)
            q = select(Grievance).where(Grievance.id.in_(ids)) if ids else None
            rows = list(db.scalars(q)) if q is not None else []
            cats = {c.category_id: c for c in db.scalars(select(Category))}
            alerts = dict(db.execute(select(Alert.type, func.count()).where(Alert.grievance_id.in_(ids))
                                     .group_by(Alert.type)).all()) if ids else {}
            recurring = db.scalar(select(func.count()).select_from(Alert).where(
                Alert.type == "RECURRING", Alert.created_at >= st["started_at"])) or 0
            warned = set(db.scalars(select(Alert.grievance_id).where(Alert.type == "SLA_RISK", Alert.grievance_id.in_(ids)))) if ids else set()
            d020 = db.scalar(select(func.count()).select_from(WebhookEvent).where(
                WebhookEvent.webhook_id == "MOCK-WEBHOOK-D020", WebhookEvent.received_at >= st["started_at"])) or 0
        auto = sum(g.gate_decision == "AUTO_ROUTE" for g in rows)
        st["counters"] = {
            "filed": len(rows),
            "auto_routed": auto,
            "human_review": sum(g.gate_decision == "HUMAN_REVIEW" for g in rows),
            "sensitive_held": sum(is_protected(g, cats.get(g.category_id)) for g in rows),
            "duplicates_grouped": sum(g.incident_id is not None for g in rows),
            "incidents": len({g.incident_id for g in rows if g.incident_id}),
            "early_warnings": alerts.get("SLA_RISK", 0),
            "breaches_prevented": sum(1 for g in rows if g.id in warned and g.resolved_at and g.due_at and g.resolved_at <= g.due_at),
            "breaches": alerts.get("SLA_BREACH", 0),
            "recurring_alerts": recurring,
            "escalations_to_d020": d020,
        }
        for k in ("started_at", "finished_at"):
            st[k] = iso(st[k]) if isinstance(st.get(k), datetime) else st.get(k)
        st["timeline"] = st.get("timeline", [])[-20:]
        return st


drill = Drill()
