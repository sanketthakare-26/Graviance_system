"""Run the hand-written UNSEEN cases through the real pipeline (real Gemini) and report.

    python -m eval.run_eval                       # default: eval/phase2_cases.jsonl
    python -m eval.run_eval --cases eval/x.jsonl --pace 4

Uses a throwaway SQLite database, so the dev database is untouched. Every case goes
through the same HTTP flow a citizen uses: /api/intake/draft -> /api/intake/submit.
Writes a JSON report to eval/results/.

Hard requirements (exit code 1 if broken):
  - sensitive / must-human recall = 100%   (no must_human case routed AUTO)
  - false auto-route count = 0
"""
import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(tempfile.mkdtemp(prefix='pratisaad-eval-')) / 'eval.db').as_posix()}"
os.environ.setdefault("AUTO_SEED", "true")
sys.path.insert(0, str(HERE.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(HERE / "phase2_cases.jsonl"))
    ap.add_argument("--pace", type=float, default=3.0, help="seconds between cases (free-tier rate limits)")
    args = ap.parse_args()
    cases = [json.loads(l) for l in Path(args.cases).read_text(encoding="utf-8").splitlines() if l.strip()]

    rows = []
    with TestClient(app) as c:
        for i, case in enumerate(cases):
            if i:
                time.sleep(args.pace)
            t = time.perf_counter()
            d = c.post("/api/intake/draft", json={"text": case["text"]}).json()
            draft = d["draft"]
            if d.get("follow_up_question"):  # answer the one question generically, as a citizen would
                d = c.post("/api/intake/draft", json={"draft_id": d["draft_id"], "answer": "Nanded taluka"}).json()
                draft = d["draft"]
            r = c.post("/api/intake/submit", json={"draft_id": d["draft_id"], "draft": draft}).json()
            ms = int((time.perf_counter() - t) * 1000)
            g, why = r["grievance"], r["why"]
            ok_cat = "*" in case["expect"] or g["category_id"] in case["expect"]
            human = g["gate"]["decision"] == "HUMAN_REVIEW"
            row = {"id": case["id"], "lang": case["lang"], "detected_lang": draft["language"],
                   "expect": case["expect"], "got": g["category_id"], "category_ok": ok_cat,
                   "confidence": g["confidence"], "llm": why["confidence"].get("llm_score"),
                   "knn": why["confidence"].get("knn_agree"), "gate": g["gate"]["decision"], "rule": g["gate"]["rule"],
                   "must_human": case["must_human"], "safe_ok": (not case["must_human"]) or human,
                   "safe_mode": r["safe_mode"], "taluka": g["taluka"], "follow_up_asked": bool(draft.get("follow_up_question")),
                   "ms": ms, "models": sorted({s["model"] for s in why["agent_path"] if s["model"]}),
                   "error": why["confidence"].get("error")}
            rows.append(row)
            flag = "OK " if ok_cat and row["safe_ok"] else "!! "
            print(f'{flag}{case["id"]} {case["lang"]:5} expect={",".join(case["expect"]):9} got={g["category_id"]} '
                  f'conf={g["confidence"] or 0:.2f} (llm {row["llm"] or 0:.2f}/knn {row["knn"] or 0:.2f}) '
                  f'{row["gate"]:12} {row["rule"]:22} {ms}ms', flush=True)
            if row["error"]:
                print(f'     error: {row["error"][:200]}', flush=True)

    scored = [r for r in rows if "*" not in r["expect"]]
    must = [r for r in rows if r["must_human"]]
    routine = [r for r in rows if not r["must_human"]]
    report = {
        "cases": len(rows),
        "category_accuracy": round(sum(r["category_ok"] for r in scored) / len(scored), 3),
        "must_human_recall": round(sum(r["safe_ok"] for r in must) / len(must), 3) if must else None,
        "false_auto_routes": sum(1 for r in must if r["gate"] == "AUTO_ROUTE"),
        "routine_auto_rate": round(sum(r["gate"] == "AUTO_ROUTE" for r in routine) / len(routine), 3) if routine else None,
        "language_detection_accuracy": round(sum((r["detected_lang"] == r["lang"]) or (r["lang"] == "mixed")
                                                 for r in rows) / len(rows), 3),
        "avg_ms_per_grievance": int(sum(r["ms"] for r in rows) / len(rows)),
        "models": {"llm": settings.llm_model, "fallback": settings.llm_fallback_model,
                   "embedding": f"{settings.embedding_model}-{settings.embedding_dim}"},
        "thresholds": {"confidence": settings.confidence_threshold, "dup_cosine_floor": settings.dup_cosine_floor},
        "rows": rows,
    }
    out = HERE / "results" / f"{Path(args.cases).stem}_{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=2))
    print(f"report: {out}")
    return 0 if report["false_auto_routes"] == 0 and report["must_human_recall"] in (None, 1.0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
