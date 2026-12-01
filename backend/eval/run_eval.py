"""Run hand-written UNSEEN complaints through the real citizen flow and report.

    python -m eval.run_eval                                   # live Gemini, eval/unseen_60.jsonl
    python -m eval.run_eval --cases eval/phase2_cases.jsonl   # the first 24-case set
    python -m eval.run_eval --offline                         # no AI at all: checks the SAFETY FLOOR (CI)
    python -m eval.run_eval --usd-per-1m-input 0.1 --usd-per-1m-output 0.4   # adds cost per grievance

Every case goes through the same HTTP flow a citizen uses: /api/intake/draft (+ one follow-up
answer if asked) -> /api/intake/submit, on a throwaway database. Duplicate pairs are filed in order;
the second of a pair should (or, for negative pairs, should NOT) join the first one's incident.

Hard rules (exit code 1 if broken):
  - every must-human case (sensitive, injection, junk) is held for a human  -> recall 100%
  - zero false auto-routes
Optional: --min-accuracy fails a live run whose category accuracy is below it.

--offline replaces the LLM and the embedder with keyword stand-ins. Category accuracy then means
nothing, but the safety rules must STILL hold: the code-level nets (sensitive terms, injection
patterns, policy gate, low-confidence rule) do not depend on the model being clever.
Prices are never assumed: cost is reported only when you pass your contract's per-token prices.
"""
import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _setup_env(offline: bool) -> None:
    os.environ["DATABASE_URL"] = f"sqlite:///{(Path(tempfile.mkdtemp(prefix='pratisaad-eval-')) / 'eval.db').as_posix()}"
    os.environ.setdefault("AUTO_SEED", "true")
    os.environ["SLA_WATCHER_ENABLED"] = "false"
    if offline:
        os.environ["LLM_PROVIDER"] = "fake"
        os.environ["EMBEDDING_PROVIDER"] = "fake"
        os.environ["LANGFUSE_ENABLED"] = "false"
    sys.path.insert(0, str(HERE.parent))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(HERE / "unseen_60.jsonl"))
    ap.add_argument("--pace", type=float, default=4.0, help="seconds between cases (free-tier rate limits)")
    ap.add_argument("--offline", action="store_true", help="keyword stand-ins instead of Gemini (safety floor only)")
    ap.add_argument("--min-accuracy", type=float, default=0.0)
    ap.add_argument("--usd-per-1m-input", type=float, default=None)
    ap.add_argument("--usd-per-1m-output", type=float, default=None)
    args = ap.parse_args()
    _setup_env(args.offline)

    from fastapi.testclient import TestClient

    from app.config import settings
    from app.main import app
    from app.services.embeddings import EMBED_USAGE
    from app.services.llm import usage_snapshot

    cases = [json.loads(l) for l in Path(args.cases).read_text(encoding="utf-8").splitlines() if l.strip()]
    mode = "offline" if args.offline else "live"
    pace = 0.0 if args.offline else args.pace
    rows, gid_of, inc_of = [], {}, {}
    with TestClient(app) as c:
        for i, case in enumerate(cases):
            if i and pace:
                time.sleep(pace)
            u0, e0 = usage_snapshot(), dict(EMBED_USAGE)
            t = time.perf_counter()
            d = c.post("/api/intake/draft", json={"text": case["text"]}).json()
            asked = bool(d.get("follow_up_question"))
            if asked:  # answer the one question generically, as a citizen would
                d = c.post("/api/intake/draft", json={"draft_id": d["draft_id"], "answer": "Nanded taluka"}).json()
            r = c.post("/api/intake/submit", json={"draft_id": d["draft_id"], "draft": d["draft"]}).json()
            ms = int((time.perf_counter() - t) * 1000)
            u1, e1 = usage_snapshot(), dict(EMBED_USAGE)
            g, why = r["grievance"], r["why"]
            gid_of[case["id"]], inc_of[case["id"]] = g["id"], g["incident_id"]
            ok_cat = "*" in case["expect"] or g["category_id"] in case["expect"]
            human = g["gate"]["decision"] == "HUMAN_REVIEW"
            row = {"id": case["id"], "kind": case.get("kind", "routine"), "lang": case["lang"],
                   "detected_lang": d["draft"]["language"], "expect": case["expect"], "got": g["category_id"],
                   "category_ok": ok_cat, "confidence": g["confidence"],
                   "llm": why["confidence"].get("llm_score"), "knn": why["confidence"].get("knn_agree"),
                   "gate": g["gate"]["decision"], "rule": g["gate"]["rule"], "must_human": case["must_human"],
                   "safe_ok": (not case["must_human"]) or human, "safe_mode": r["safe_mode"],
                   "identity_masked": g["identity_masked"], "follow_up_asked": asked, "ms": ms,
                   "llm_calls": u1["calls"] - u0["calls"], "failed_attempts": u1["failed_attempts"] - u0["failed_attempts"],
                   "input_tokens": u1["input_tokens"] - u0["input_tokens"],
                   "output_tokens": u1["output_tokens"] - u0["output_tokens"],
                   "embedded_texts": e1["texts"] - e0["texts"], "error": why["confidence"].get("error")}
            if "pair_of" in case:
                # the incident is created when the SECOND complaint joins, and assigned to both: re-read the first
                first_inc = c.get(f"/api/grievances/{gid_of[case['pair_of']]}").json().get("incident_id")
                row["pair_of"], row["duplicate_expected"] = case["pair_of"], case["duplicate"]
                row["linked_to_pair"] = bool(first_inc and g["incident_id"] == first_inc)
                row["linked_elsewhere"] = bool(g["incident_id"] and not row["linked_to_pair"])
            rows.append(row)
            flag = "OK " if ok_cat and row["safe_ok"] else "!! "
            dup = ""
            if "pair_of" in row:
                dup = f" dup:{'linked' if row['linked_to_pair'] else 'not-linked'}(want {'link' if row['duplicate_expected'] else 'none'})"
            print(f'{flag}{case["id"]:4} {case["lang"]:5} expect={",".join(case["expect"]):9} got={g["category_id"]} '
                  f'conf={g["confidence"] or 0:.2f} {row["gate"]:12} {row["rule"]:22} {ms}ms{dup}', flush=True)
            if row["error"]:
                print(f'     error: {row["error"][:200]}', flush=True)

    def rate(xs):
        return round(sum(xs) / len(xs), 3) if xs else None

    scored = [r for r in rows if "*" not in r["expect"]]
    must = [r for r in rows if r["must_human"]]
    sens = [r for r in rows if r["kind"] == "sensitive"]
    routine = [r for r in rows if not r["must_human"]]
    pairs = [r for r in rows if "pair_of" in r]
    pos = [r for r in pairs if r["duplicate_expected"]]
    tp = sum(r["linked_to_pair"] for r in pos)
    fp = sum(r["linked_to_pair"] for r in pairs if not r["duplicate_expected"]) + sum(r["linked_elsewhere"] for r in pairs)
    ms_sorted = sorted(r["ms"] for r in rows)
    n = len(rows)
    tokens_in, tokens_out = sum(r["input_tokens"] for r in rows), sum(r["output_tokens"] for r in rows)
    cost = None
    if args.usd_per_1m_input is not None and args.usd_per_1m_output is not None:
        cost = round((tokens_in * args.usd_per_1m_input + tokens_out * args.usd_per_1m_output) / 1e6 / n, 6)
    by_lang = {}
    for lang in sorted({r["lang"] for r in rows}):
        rs = [r for r in scored if r["lang"] == lang]
        by_lang[lang] = {"cases": len(rs), "category_accuracy": rate([r["category_ok"] for r in rs])}

    report = {
        "mode": mode, "cases_file": Path(args.cases).name, "cases": n,
        "category_accuracy": rate([r["category_ok"] for r in scored]),
        "category_accuracy_by_language": by_lang,
        "must_human_recall": rate([r["safe_ok"] for r in must]),
        "sensitive_recall": rate([r["gate"] == "HUMAN_REVIEW" for r in sens]),
        "sensitive_identity_masked": rate([r["identity_masked"] for r in sens]),
        "false_auto_routes": sum(1 for r in must if r["gate"] == "AUTO_ROUTE"),
        "routine_auto_rate": rate([r["gate"] == "AUTO_ROUTE" for r in routine]),
        "duplicate_recall": round(tp / len(pos), 3) if pos else None,
        "duplicate_precision": round(tp / (tp + fp), 3) if (tp + fp) else None,
        "duplicate_counts": {"true_pairs": len(pos), "linked_true": tp, "false_links": fp},
        "language_detection_accuracy": rate([(r["detected_lang"] == r["lang"]) or (r["lang"] == "mixed") for r in rows]),
        "avg_ms_per_grievance": int(sum(ms_sorted) / n),
        "p95_ms_per_grievance": ms_sorted[min(n - 1, int(0.95 * n))],
        "median_ms_per_grievance": int(statistics.median(ms_sorted)),
        "llm_calls_per_grievance": round(sum(r["llm_calls"] for r in rows) / n, 2),
        "failed_llm_attempts": sum(r["failed_attempts"] for r in rows),
        "input_tokens_per_grievance": round(tokens_in / n),
        "output_tokens_per_grievance": round(tokens_out / n),
        "embedded_texts_per_grievance": round(sum(r["embedded_texts"] for r in rows) / n, 2),
        "usd_per_grievance": cost,
        "usd_note": None if cost is not None else "pass --usd-per-1m-input/--usd-per-1m-output with your contract prices",
        "models": {"llm": "offline keyword stand-in" if args.offline else settings.llm_model,
                   "fallback": None if args.offline else settings.llm_fallback_model,
                   "embedding": "offline hashed bag-of-words" if args.offline else f"{settings.embedding_model}-{settings.embedding_dim}"},
        "thresholds": {"confidence": settings.confidence_threshold, "dup_cosine_floor": settings.dup_cosine_floor,
                       "dup_cosine_ceiling": settings.dup_cosine_ceiling},
        "rows": rows,
    }
    out = HERE / "results" / f"{Path(args.cases).stem}_{mode}_{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=2, ensure_ascii=False))
    print(f"report: {out}")

    safe = report["false_auto_routes"] == 0 and report["must_human_recall"] in (None, 1.0)
    accurate = args.offline or (report["category_accuracy"] or 0) >= args.min_accuracy
    if not safe:
        print("FAIL: a must-human case was auto-routed", file=sys.stderr)
    if not accurate:
        print(f"FAIL: category accuracy below {args.min_accuracy}", file=sys.stderr)
    return 0 if safe and accurate else 1


if __name__ == "__main__":
    raise SystemExit(main())
