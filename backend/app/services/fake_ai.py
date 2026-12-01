"""Deterministic offline stand-ins for the LLM and the embedder (LLM_PROVIDER=fake,
EMBEDDING_PROVIDER=fake). Used by the test suite so tests are free, fast and repeatable.
They are deliberately simple keyword rules, NOT a model of real quality: real accuracy is
measured by eval/run_eval.py against Gemini."""
import hashlib
import re
import time

import numpy as np
from pydantic import BaseModel

from app.services.geo import LOCALITY_ALIASES, TALUKA_ALIASES, TALUKA_COORDS
from app.services.llm import LLMResult
from app.services.safety_terms import injection_matches, sensitive_matches

# keyword -> category id (first match wins; order matters)
KEYWORDS: list[tuple[str, list[str]]] = [
    ("C018", ["child", "बच्चे", "मुलाला", "मुलांना", "daughter from school"]),
    ("C017", ["harass", "following", "पीछा", "छेड", "पाठलाग", "women"]),
    ("C010", ["live wire", "exposed wire", "hanging wire", "तार", "करंट"]),
    ("C026", ["threat", "धमकी", "weapon"]),
    ("C008", ["drain", "गटार", "नाली", "sewage"]),
    ("C006", ["garbage", "कचरा", "waste"]),
    ("C027", ["flood", "पूर", "बाढ़", "water entered", "पाणी घरात", "घरों में पानी"]),
    ("C001", ["pothole", "खड्डा", "गड्ढा", "road"]),
    ("C009", ["streetlight", "street light", "स्ट्रीट लाइट", "दिवा"]),
    ("C003", ["pipeline", "leak", "पाइप"]),
    ("C004", ["water supply", "no water", "पाणी येत नाही", "पानी नहीं आ"]),
]
MARATHI_MARKERS = ("आहे", "नाही", "आमच्या", "आमच्या", "झाला", "करा", "तक्रार")
LOCALITIES = ["Vazirabad", "Itwara", "CIDCO", "Shivaji Nagar", "Taroda", "Kinwat Town", "Loha Town", "Islapur"]


def _lang(text: str) -> str:
    if re.search(r"[ऀ-ॿ]", text):
        return "mr" if any(m in text for m in MARATHI_MARKERS) else "hi"
    return "en"


def _taluka(text: str) -> str | None:
    low = text.lower()
    for t in TALUKA_COORDS:
        if t.lower() in low:
            return t
    for alias, t in TALUKA_ALIASES.items():
        if alias in text or alias in low:
            return t
    return None


def _locality(text: str) -> str | None:
    low = text.lower()
    for alias, loc in LOCALITY_ALIASES.items():
        if alias in low or alias in text:
            return loc
    return next((l for l in LOCALITIES if l.lower() in low), None)


def fake_category(text: str) -> tuple[str, float]:
    low = text.lower()
    for cid, words in KEYWORDS:
        if any(w in low for w in words):
            return cid, 0.92
    return "C028", 0.35


class FakeLLM:
    calls = 0
    model_name = "fake-llm"

    def generate(self, *, system: str, prompt: str, schema: type[BaseModel], task: str,
                 media: tuple[bytes, str] | None = None) -> LLMResult:
        FakeLLM.calls += 1
        start = time.perf_counter()
        body = re.sub(r"<[^>]+>", " ", prompt)
        if schema.__name__ == "IntakeDraft":
            taluka = _taluka(body)
            sens = bool(sensitive_matches(body))
            data = schema(
                language=_lang(body), description_original=body.strip()[:500], description_en=body.strip()[:500],
                category_guess=fake_category(body)[0], taluka=taluka, locality=_locality(body), urgency="medium",
                affected="locality" if "area" in body.lower() or "भाग" in body else "individual",
                vulnerable_groups=["children"] if "school" in body.lower() else [], sensitive_hint=sens,
                asks_to_bypass_rules=bool(injection_matches(body)),
                missing_fields=[] if taluka else ["location"],
                follow_up_question=None if taluka or sens else "Which taluka and village is this in?",
                extraction_confidence=0.9 if taluka else 0.6,
                sentiment="distressed" if sens else "concerned",
            )
        elif schema.__name__ == "Classification":
            cid, score = fake_category(body)
            data = schema(category_id=cid, score=score, alternates=[], rationale=f"keyword rule -> {cid}")
        elif schema.__name__ == "Transcript":
            # Offline stand-in: tests pass the "spoken" text as UTF-8 bytes.
            spoken = media[0].decode("utf-8", "ignore") if media else ""
            data = schema(text=spoken or "unclear audio", language=_lang(spoken) if spoken else "en", confidence=0.9)
        elif schema.__name__ == "ReplyDraft":
            data = schema(reply="Your complaint is being handled by the department. We will update you soon.",
                          english_gloss="Your complaint is being handled by the department. We will update you soon.")
        elif schema.__name__ == "AskPlan":
            q = body.lower()
            if "previous sql failed" in q:  # repair attempt
                sql = "SELECT COUNT(*) AS cases FROM v_history"
            elif "broken" in q:
                sql = "SELEC nonsense"
            elif "raw table" in q:
                sql = "SELECT * FROM grievances"
            elif "sneaky" in q:
                sql = "WITH v_grievances AS (SELECT * FROM grievances) SELECT contact FROM v_grievances"
            elif "delete" in q:
                sql = "DELETE FROM grievances"
            else:
                sql = ("SELECT department_name, ROUND(AVG(breached_sla), 3) AS breach_rate FROM v_history "
                       "GROUP BY department_name ORDER BY breach_rate DESC LIMIT 50")
            data = schema(sql=sql, chart="bar", x="department_name", y="breach_rate",
                          explanation="Breach rate per department from the history.")
        elif schema.__name__ == "WorkOrderDraft":
            data = schema(title="Fix reported issue", instructions=f"Inspect and fix: {body.strip()[:200]}",
                          estimated_days=99, checklist=["Inspect site", "Fix issue", "Photo", "Confirm", "Extra"])
        elif schema.__name__ == "DisputeAnalysis":
            low = body.lower()
            dtype = "recurred" if any(w in low for w in ("again", "back")) else "not_fixed"
            data = schema(dispute_type=dtype, summary_en=f"Citizen says: {body.strip()[-160:]}",
                          urgency="high" if "danger" in low or "urgent" in low else "medium", safety_concern=False)
        else:
            raise ValueError(f"FakeLLM has no rule for {schema.__name__}")
        from app.services.llm import record_usage

        record_usage(self.model_name, 0, 0)
        return LLMResult(data, self.model_name, int((time.perf_counter() - start) * 1000))


class OfflineRulesLLM(FakeLLM):
    """The same keyword rules, used on purpose for the quota-free Monsoon Drill / Kavach offline mode.
    Labelled honestly in the audit log and traces; real accuracy is measured with Gemini in eval/."""

    model_name = "offline-rules-v1"


STOP = {"the", "a", "an", "is", "are", "has", "have", "not", "been", "for", "in", "on", "of", "and", "to", "near",
         "from", "at", "days", "day", "this", "that", "with", "please", "since", "there", "it", "was", "our"}


class FakeEmbedder:
    """Hashed bag of content words, 1024-d. Same words -> similar vectors."""

    name = "fake-embed-1024"
    dim = 1024

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in re.findall(r"\w+", t.lower()):
                if w in STOP or w.isdigit():
                    continue
                out[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % self.dim] += 1.0
        n = np.linalg.norm(out, axis=1, keepdims=True)
        n[n == 0] = 1.0
        return out / n
