"""Mask personal data before text reaches the LLM, the trace or the database.

Catches phone numbers, Aadhaar-style 12-digit numbers, emails and self-introduced names
("my name is ...", "मेरा नाम ...", "माझे नाव ..."). Regexes miss some names; the LLM intake
step (Phase 2) adds a second pass, and identity-hiding categories are masked again in views.
"""
import hashlib
import re
import secrets

from app.config import settings

AADHAAR = re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
NAME_EN = re.compile(r"\b(?:[Mm]y name is|I am|I'm)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})")
# Devanagari: mask the one or two words after the phrase, stopping at है / आहे.
NAME_DEV = re.compile(r"(मेरा नाम|मेरा नाम है|माझे नाव|माझं नाव)\s+((?!है|आहे)\S+(?:\s+(?!है|आहे)\S+)?)")


def mask_pii(text: str) -> tuple[str, list[str]]:
    found: list[str] = []

    def sub(pattern: re.Pattern, label: str, s: str, group: int = 0) -> str:
        def repl(m: re.Match) -> str:
            found.append(label)
            if group == 0:
                return f"[{label}]"
            return m.group(0).replace(m.group(group), f"[{label}]")
        return pattern.sub(repl, s)

    text = sub(EMAIL, "EMAIL", text)
    text = sub(AADHAAR, "ID_NUMBER", text)
    text = sub(PHONE, "PHONE", text)
    text = sub(NAME_EN, "NAME", text, group=1)
    text = sub(NAME_DEV, "NAME", text, group=2)
    return text, found


def citizen_ref(contact: str | None) -> str:
    """Stable masked reference shown to officers instead of a name, e.g. 'Citizen #A7F3C1'."""
    if contact:
        digest = hashlib.sha256((settings.citizen_ref_salt + contact.strip().lower()).encode()).hexdigest()
    else:
        digest = secrets.token_hex(3)
    return f"Citizen #{digest[:6].upper()}"
