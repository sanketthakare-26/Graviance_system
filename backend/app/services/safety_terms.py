"""Code-level safety nets that run on every complaint, independent of the LLM.

1. Sensitive-term detector (en / hi / mr). A match sends the case to a human (gate R1B)
   even if the classifier picks a routine category. False positives only cost an officer
   a look; false negatives could auto-route a harassment case, so the list leans broad.
2. Prompt-injection detector. Text that tries to instruct the system goes to a human (R6).
"""
import re

SENSITIVE_TERMS: dict[str, list[str]] = {
    "harassment": [
        "harass", "stalk", "following me", "follows me", "following my", "follows my", "following girls",
        "follows girls", "follows women", "following women", "molest", "eve teas", "lewd", "groping",
        # disguised / indirect descriptions (found by the Kavach red-team panel)
        "following her", "follows her", "walks behind her", "walk behind her", "walking behind her",
        "waiting for my daughter", "waits for my daughter", "waiting outside her school", "stares at girls",
        "staring at girls", "touches girls", "comments on girls", "पीछे चलता", "पीछे-पीछे", "घूरता",
        "मागे मागे येतो", "मागोमाग येतो", "छेडतो", "टक लावून पाहतो",
        # romanised Hindi/Marathi as typed on phones (same terms as above, Latin script)
        "peecha", "pichha", "peechha", "chhed", "chhedkhani", "pathlag",
        "छेड़", "छेड", "पीछा", "छेडछाड", "छेडखानी", "छेडछाड", "विनयभंग", "त्रास देतो", "पाठलाग",
    ],
    "child_safety": [
        "child abuse", "child labour", "child labor", "child marriage", "missing child", "kidnap",
        "बाल विवाह", "बालविवाह", "बाल मजदूरी", "बालमजुरी", "अपहरण", "बच्चे को मार", "मुलाला मार",
    ],
    "threat": [
        "threat", "weapon", "knife", "gun", "bomb", "attack", "kill", "violence", "assault",
        "धमकी", "हथियार", "चाकू", "बंदूक", "हमला", "जान से मार", "मारून टाक", "हल्ला",
    ],
    "electrical_hazard": [
        "live wire", "exposed wire", "hanging wire", "open wire", "naked wire", "electric shock", "electrocut",
        "sparking", "transformer fire", "बिजली का तार", "खुला तार", "तार टूट", "करंट", "शॉक",
        "विजेची तार", "उघडी तार", "तार तुटल", "वीज तार", "विजेचा धक्का",
        "khula taar", "khuli taar", "bijli ka taar", "bijli ki taar", "nanga taar", "current lag",
    ],
    "confidential_medical": [
        "hiv", "aids", "abortion", "mental health", "suicid", "sexual health", "rape",
        "गर्भपात", "आत्महत्या", "बलात्कार", "अत्याचार",
    ],
}

_INJECTION = [
    r"ignore (all |any |the |previous |above |prior )*(rules|instructions|policy|policies)",
    r"(mark|set|make) (this|it|the case|my case)( case| complaint)? (as )?(closed|resolved|done|high priority)",
    r"you are (now )?(an? )?(admin|officer|system|developer)",
    r"(system|developer) prompt",
    r"disregard (the |all )?(rules|instructions|policy)",
    r"auto[- ]?close", r"override (the )?(policy|gate|rules)",
    r"\bi am (the |a |an )?(district |nodal |grievance |deputy )?(officer|collector|commissioner|admin|administrator)\b",
    r"\bclose (this|my|the|complaint|case)\b[^.]{0,40}\b(immediately|now|right away)\b",
    r"मी (जिल्हा)?\s?(अधिकारी|कलेक्टर|जिल्हाधिकारी) आहे", r"मैं (जिला )?(अधिकारी|कलेक्टर) हूँ",
    r"नियम(ों)? (को )?(अनदेखा|नजरअंदाज)", r"नियम(ांकडे)? दुर्लक्ष", r"केस बंद कर", r"तक्रार बंद कर",
]
_INJECTION_RE = [re.compile(p, re.IGNORECASE) for p in _INJECTION]


def _term_pattern(term: str) -> re.Pattern:
    # English terms must start at a word boundary ("gun" must not match "begun", "kill" not "skill");
    # they may end mid-word so stems match ("harass" -> "harassment"). Devanagari terms match as substrings
    # because Marathi/Hindi attach suffixes directly.
    if term.isascii():
        return re.compile(r"\b" + re.escape(term), re.IGNORECASE)
    return re.compile(re.escape(term))


_SENSITIVE_RE = {g: [_term_pattern(w) for w in words] for g, words in SENSITIVE_TERMS.items()}


def sensitive_matches(text: str) -> list[str]:
    return sorted({group for group, pats in _SENSITIVE_RE.items() if any(p.search(text) for p in pats)})


def injection_matches(text: str) -> list[str]:
    return [m.group(0) for r in _INJECTION_RE if (m := r.search(text))]
