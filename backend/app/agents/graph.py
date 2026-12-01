"""The agent pipeline, wired with LangGraph. Runs after the citizen confirms the intake draft.

    memory -> classifier -> duplicate -> policy_gate -> (AUTO) auto_route  -> END   (Action agent: assign,
                                                    -> (HUMAN) human_queue -> END    work order, webhook, notify)

Why memory runs first: the classifier's confidence needs the nearest-neighbour vote.
The LLM itself never sees those neighbours, so the two signals stay independent.

Every node: writes one audit row (actor AI_SYSTEM, model, confidence, reason), emits a
start/end event for Mission Control, and records itself in agent_path.
Fail-safe: any agent error sends the case to HUMAN_REVIEW. A complaint is never lost.
"""
import time
from typing import Any, TypedDict

import numpy as np
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.agents import action as action_agent
from app.agents import duplicate as dup_agent
from app.agents.classifier import classify
from app.agents.memory import evidence_summary, recall
from app.agents.policy_gate import GATE_VERSION, policy_gate
from app.config import settings
from app.db.models import Category, Grievance
from app.services.audit_chain import append_audit
from app.services.embeddings import embed_one, get_embedder
from app.services.events import emit
from app.services.grievance_service import apply_category
from app.services.lifecycle import change_status
from app.services.llm import LLM, LLMError
from app.services.tracing import flush as flush_traces
from app.services.tracing import observe, trace_root


class PipelineState(TypedDict, total=False):
    grievance_id: str
    trace_id: str
    intake: dict          # description_en, original, category_guess, affected, vulnerable_groups, flags
    similar_cases: list
    classification: dict
    duplicate: dict
    gate: dict
    route: dict
    agent_path: list
    errors: list


SIMILAR_FIELDS = ("grievance_id", "complaint_text", "category_id", "taluka", "locality", "status",
                  "resolution_text", "days_taken", "sla_days", "breached_sla", "similarity")


TRACE_OUTPUT_KEYS = ("similar_cases", "classification", "duplicate", "gate", "route", "errors")


def _node(name: str, as_type: str = "span"):
    """Decorator: Langfuse observation, timing, live events and agent_path around a node."""
    def wrap(fn):
        def run(state: PipelineState) -> dict:
            emit("agent_start", agent=name, grievance_id=state["grievance_id"], trace_id=state["trace_id"])
            t = time.perf_counter()
            with observe(name, as_type=as_type, input={"grievance_id": state["grievance_id"]}) as obs:
                out = fn(state) or {}
                obs.update(output={k: v for k, v in out.items() if k in TRACE_OUTPUT_KEYS})
            ms = int((time.perf_counter() - t) * 1000)
            out["agent_path"] = state.get("agent_path", []) + [{"agent": name, "ms": ms}]
            emit("agent_end", agent=name, grievance_id=state["grievance_id"], trace_id=state["trace_id"], ms=ms,
                 output={k: v for k, v in out.items() if k in ("classification", "gate", "duplicate", "route")})
            return out
        return run
    return wrap


def build_graph(db: Session, llm: LLM):
    def g_of(state) -> Grievance:
        return db.get(Grievance, state["grievance_id"])

    @_node("Memory", "retriever")
    def memory(state: PipelineState) -> dict:
        g, intake = g_of(state), state["intake"]
        text = intake.get("description_en") or g.description or g.raw_text
        try:
            with observe("embed", as_type="embedding", model=get_embedder().name, input=text) as emb:
                vec = embed_one(text)
                emb.update(output={"dims": int(vec.shape[0])})
        except Exception as e:
            append_audit(db, actor="AI_SYSTEM", agent="MemoryAgent", model=get_embedder().name, confidence=0.0,
                         tool="recall_similar", record_id=g.id, outcome="ERROR", trace_id=g.trace_id,
                         summary=f"Embedding failed ({type(e).__name__}); continuing without evidence")
            return {"similar_cases": [], "errors": state.get("errors", []) + [f"memory: {e}"]}
        g.embedding = [round(float(x), 6) for x in vec]
        cases = [{k: c[k] for k in SIMILAR_FIELDS} for c in recall(db, vec)]
        append_audit(db, actor="AI_SYSTEM", agent="MemoryAgent", model=get_embedder().name,
                     confidence=cases[0]["similarity"] if cases else 0.0, tool="recall_similar", record_id=g.id,
                     trace_id=g.trace_id, summary=f"Top-{len(cases)} similar: "
                     + ", ".join(f'{c["grievance_id"]}({c["category_id"]},{c["similarity"]:.2f})' for c in cases))
        return {"similar_cases": cases}

    @_node("Classifier", "agent")
    def classifier(state: PipelineState) -> dict:
        g, intake = g_of(state), state["intake"]
        try:
            result, llm_res = classify(llm, db, description_en=intake.get("description_en") or g.raw_text,
                                       original=g.raw_text, category_guess=intake.get("category_guess"),
                                       neighbours=state.get("similar_cases", []))
            model = llm_res.model
        except LLMError as e:
            result, model = {"category_id": None, "confidence": 0.0, "error": str(e)[:300]}, settings.llm_model
        cat = db.get(Category, result["category_id"]) if result["category_id"] else None
        g.category_id, g.confidence = result["category_id"], result["confidence"]
        if cat:
            apply_category(g, cat, affected=intake.get("affected", "individual"),
                           vulnerable_groups=intake.get("vulnerable_groups"))
        append_audit(db, actor="AI_SYSTEM", agent="ClassifierAgent", model=model, confidence=result["confidence"],
                     tool="classify", record_id=g.id, trace_id=g.trace_id, outcome="ERROR" if "error" in result else "OK",
                     summary=(f"{result['category_id']} conf={result['confidence']:.2f} "
                              f"(llm={result.get('llm_score', 0):.2f}, knn={result.get('knn_agree', 0):.2f}). "
                              f"{result.get('rationale') or result.get('error', '')}")[:500])
        return {"classification": result}

    @_node("Duplicate", "tool")
    def duplicate(state: PipelineState) -> dict:
        g = g_of(state)
        cat = db.get(Category, g.category_id) if g.category_id else None
        if not cat or g.embedding is None:
            return {"duplicate": {"action": "skipped", "reason": "no category or embedding"}}
        cands = dup_agent.find_duplicates(db, g, np.asarray(g.embedding, dtype=np.float32))
        res = dup_agent.link_or_suggest(db, g, cat, cands)
        if res["action"] == "linked":  # reporter count lightly raises priority (log-scaled, capped)
            apply_category(g, cat, affected=state["intake"].get("affected", "individual"),
                           vulnerable_groups=state["intake"].get("vulnerable_groups"),
                           report_count=res["member_count"])
        best = res.get("best") or {}
        append_audit(db, actor="AI_SYSTEM", agent="DuplicateAgent", model=f"{get_embedder().name}+dup-score-v1",
                     confidence=best.get("score", 0.0), tool="group_duplicates", record_id=g.id, trace_id=g.trace_id,
                     summary=(f"{res['action']}: incident={res.get('incident_id')}, best={best.get('grievance_id')} "
                              f"score={best.get('score', 0):.2f}, candidates={len(cands)}"))
        return {"duplicate": {**res, "candidates": cands[:5]}}

    @_node("PolicyGate", "guardrail")
    def gate(state: PipelineState) -> dict:
        g, intake = g_of(state), state["intake"]
        cat = db.get(Category, g.category_id) if g.category_id else None
        cls = state.get("classification", {})
        sens = []
        if intake.get("sensitive_hint"):
            sens.append("intake flagged sensitive")
        if intake.get("sensitive_terms"):
            sens.append("terms: " + ", ".join(intake["sensitive_terms"]))
        if cls.get("sensitive_alternates"):
            sens.append("sensitive alternate " + ", ".join(f'{a["category_id"]}@{a["score"]:.2f}'
                                                            for a in cls["sensitive_alternates"]))
        susp = []
        if intake.get("asks_to_bypass_rules"):
            susp.append("intake flagged instruction attempt")
        if intake.get("injection_terms"):
            susp.append("matched: " + "; ".join(intake["injection_terms"]))
        if sens:
            g.sensitive_signal = True
        d = policy_gate(cat, g.confidence, sensitive_signal="; ".join(sens) or None,
                        suspicious_input="; ".join(susp) or None)
        g.gate_decision, g.gate_rule, g.gate_reason = d.decision, d.rule, d.reason
        if not d.is_auto:
            change_status(db, g, "IN_REVIEW", "AI_SYSTEM", note=f"Policy gate: {d.reason}")
        append_audit(db, actor="AI_SYSTEM", agent="PolicyGate", model=GATE_VERSION, confidence=g.confidence or 0.0,
                     tool="policy_gate", record_id=g.id, policy_rule=f"{d.rule}: {d.reason}", trace_id=g.trace_id,
                     summary=f"Gate decision {d.decision}; priority {g.priority_score}")
        return {"gate": {"decision": d.decision, "rule": d.rule, "reason": d.reason}}

    @_node("ActionAgent", "agent")
    def auto_route(state: PipelineState) -> dict:
        return {"route": action_agent.run_auto(db, llm, g_of(state), state.get("similar_cases", []))}

    @_node("HumanQueue", "tool")
    def human_queue(state: PipelineState) -> dict:
        return {"route": action_agent.run_human(db, g_of(state))}

    sg = StateGraph(PipelineState)
    for name, fn in (("memory", memory), ("classifier", classifier), ("duplicate", duplicate),
                     ("policy_gate", gate), ("auto_route", auto_route), ("human_queue", human_queue)):
        sg.add_node(name, fn)
    sg.add_edge(START, "memory")
    sg.add_edge("memory", "classifier")
    sg.add_edge("classifier", "duplicate")
    sg.add_edge("duplicate", "policy_gate")
    sg.add_conditional_edges("policy_gate", lambda s: "auto_route" if s["gate"]["decision"] == "AUTO_ROUTE"
                             else "human_queue", ["auto_route", "human_queue"])
    sg.add_edge("auto_route", END)
    sg.add_edge("human_queue", END)
    return sg.compile()


def run_pipeline(db: Session, llm: LLM, grievance_id: str, intake: dict[str, Any]) -> dict:
    g = db.get(Grievance, grievance_id)
    if intake.get("sensitive_hint") or intake.get("sensitive_terms"):
        g.sensitive_signal = True  # protect identity from the first agent on (privacy.is_protected)
        db.commit()
    state: PipelineState = {"grievance_id": grievance_id, "trace_id": g.trace_id, "intake": intake,
                            "agent_path": [], "errors": []}
    try:
        with trace_root("AgentPipeline", trace_id=g.trace_id, session_id=grievance_id,
                        tags=[f"lang:{g.language}", f"channel:{g.channel}"],
                        input={"grievance_id": grievance_id, "description_en": intake.get("description_en"),
                               "taluka": g.taluka}) as root:
            final = build_graph(db, llm).invoke(state)
            fg = db.get(Grievance, grievance_id)
            root.update(output={"category_id": fg.category_id, "confidence": fg.confidence,
                                "gate": fg.gate_decision, "rule": fg.gate_rule, "status": fg.status,
                                "incident_id": fg.incident_id})
    except Exception as e:  # fail safe: never lose a complaint, never auto-route on error
        db.rollback()
        g = db.get(Grievance, grievance_id)
        g.gate_decision, g.gate_rule = "HUMAN_REVIEW", "R0_PIPELINE_ERROR"
        g.gate_reason = f"Agent pipeline error ({type(e).__name__}); a human must handle this case."
        if g.status == "SUBMITTED":
            change_status(db, g, "IN_REVIEW", "SYSTEM", note=g.gate_reason)
        append_audit(db, actor="SYSTEM", tool="pipeline", record_id=grievance_id, outcome="ERROR",
                     trace_id=g.trace_id, summary=f"{g.gate_reason} {str(e)[:200]}")
        final = {**state, "errors": [str(e)[:300]]}

    g = db.get(Grievance, grievance_id)
    g.ai_details = {
        "classification": final.get("classification"),
        "similar_cases": final.get("similar_cases"),
        "evidence_summary": evidence_summary(final.get("similar_cases") or [], g.category_id),
        "duplicate": {k: v for k, v in (final.get("duplicate") or {}).items() if k != "candidates"} or None,
        "signals": {k: intake.get(k) for k in ("sensitive_hint", "sensitive_terms", "asks_to_bypass_rules",
                                               "injection_terms", "pii_masked")},
        "route": final.get("route"),
        "agent_path": final.get("agent_path"),
        "errors": final.get("errors") or None,
        "models": {"llm": settings.llm_model, "fallback": settings.llm_fallback_model,
                   "embedding": get_embedder().name, "gate": GATE_VERSION},
    }
    db.commit()
    emit("pipeline_done", grievance_id=grievance_id, trace_id=g.trace_id, gate=g.gate_decision, rule=g.gate_rule,
         category_id=g.category_id, confidence=g.confidence, incident_id=g.incident_id, taluka=g.taluka)
    flush_traces()
    return final
