"""Explainable priority score (0-100).

priority = severity x urgency x affected_population x vulnerability x reports_factor

- severity comes from the category master's default_priority
- urgency comes from intake (low/medium/high)
- affected_population is an estimate of how many people the problem touches
- vulnerability rises when children, women, patients or elderly people are involved
- reports_factor grows only logarithmically with the number of people who reported it,
  capped at x1.15: the rubric says priority must not depend directly on the count.

The full breakdown is stored so the "Why?" card can show every factor.
"""
import math
from dataclasses import dataclass, field

SEVERITY = {"LOW": 1.0, "MEDIUM": 2.0, "HIGH": 3.0, "CRITICAL": 4.0}
URGENCY = {"low": 1.0, "medium": 1.25, "high": 1.5}
AFFECTED = {"individual": 1.0, "household": 1.0, "street": 1.2, "locality": 1.4,
            "village": 1.6, "ward": 1.6, "taluka": 1.8}

VULNERABLE_KEYWORDS = {
    "children": ["child", "children", "school", "kid", "बच्चे", "बच्चा", "स्कूल", "मुल", "मुलं", "शाळा", "विद्यार्थी"],
    "women": ["woman", "women", "girl", "महिला", "लड़की", "औरत", "मुलगी", "स्त्री"],
    "health": ["hospital", "patient", "health", "pregnant", "अस्पताल", "मरीज", "रुग्ण", "दवाखाना", "आरोग्य", "गर्भवती"],
    "elderly": ["elderly", "old age", "senior", "बुजुर्ग", "वृद्ध", "आजी", "आजोबा", "ज्येष्ठ"],
    "disability": ["disabled", "wheelchair", "divyang", "दिव्यांग", "अपंग"],
}

MAX_RAW = SEVERITY["CRITICAL"] * URGENCY["high"] * AFFECTED["taluka"] * 1.45 * 1.15


@dataclass
class PriorityResult:
    score: float
    breakdown: dict = field(default_factory=dict)


def detect_vulnerable_groups(text: str) -> list[str]:
    t = text.lower()
    return [g for g, words in VULNERABLE_KEYWORDS.items() if any(w in t for w in words)]


def compute_priority(*, default_priority: str, urgency: str = "medium", affected: str = "individual",
                     text: str = "", vulnerable_groups: list[str] | None = None,
                     report_count: int = 1) -> PriorityResult:
    sev = SEVERITY.get(default_priority.upper(), 2.0)
    urg = URGENCY.get(urgency.lower(), 1.25)
    aff = AFFECTED.get(affected.lower(), 1.0)
    groups = sorted(set(vulnerable_groups if vulnerable_groups is not None else detect_vulnerable_groups(text)))
    vul = min(1.0 + 0.15 * len(groups), 1.45)
    rep = min(1.0 + 0.05 * math.log2(max(report_count, 1)), 1.15)
    raw = sev * urg * aff * vul * rep
    score = round(100 * raw / MAX_RAW, 1)
    return PriorityResult(score=score, breakdown={
        "severity": {"value": sev, "from": f"category default_priority={default_priority}"},
        "urgency": {"value": urg, "from": f"intake urgency={urgency}"},
        "affected_population": {"value": aff, "from": f"estimate={affected}"},
        "vulnerability": {"value": round(vul, 2), "groups": groups},
        "reports_factor": {"value": round(rep, 3), "reports": report_count, "note": "log-scaled, capped at 1.15"},
        "formula": "100 * severity*urgency*affected*vulnerability*reports_factor / max",
    })
