"""One rule for "treat this grievance as sensitive": hide identity and locality, use neutral
messages, never auto-group, never surface it in a public notice.

A grievance is protected when its CATEGORY is sensitive / identity-hiding, OR when the complaint
itself showed a sensitive signal (intake hint, en/hi/mr sensitive terms, a sensitive alternate
category) even though it was filed under an ordinary category. The second half exists because the
offline evaluation showed such cases were held for a human (gate R1B) but NOT masked.
"""
from app.db.models import Category, Grievance


def is_protected(g: Grievance, cat: Category | None) -> bool:
    return bool(cat and (cat.sensitive or cat.identity_hiding)) or bool(g.sensitive_signal)
