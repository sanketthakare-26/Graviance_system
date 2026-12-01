"""Taluka names, spelling normalisation and approximate map coordinates.

Coordinates are approximate taluka centres, for the hotspot map only. They are not used
for any decision. Locality aliases fix spelling variants found in the data
(the history has both "Vazirabad" and "Wazirabad" in Nanded).
"""

import re

TALUKA_COORDS: dict[str, tuple[float, float]] = {
    "Nanded": (19.15, 77.31), "Ardhapur": (19.28, 77.38), "Mudkhed": (19.15, 77.51),
    "Bhokar": (19.21, 77.67), "Biloli": (18.78, 77.73), "Degloor": (18.55, 77.58),
    "Kandhar": (18.87, 77.20), "Loha": (18.95, 77.12), "Naigaon": (18.95, 77.55),
    "Hadgaon": (19.50, 77.66), "Kinwat": (19.62, 78.20), "Mahur": (19.82, 77.93),
    "Dharmabad": (18.90, 77.85), "Umri": (19.03, 77.65), "Himayatnagar": (19.43, 77.87),
    "Mukhed": (18.70, 77.37),
}

TALUKA_ALIASES = {"degulur": "Degloor", "naigaon bazar": "Naigaon", "nanded city": "Nanded",
                  "नांदेड": "Nanded", "किनवट": "Kinwat", "लोहा": "Loha", "भोकर": "Bhokar",
                  "हदगाव": "Hadgaon", "माहूर": "Mahur", "मुखेड": "Mukhed", "देगलूर": "Degloor",
                  "बिलोली": "Biloli", "कंधार": "Kandhar", "उमरी": "Umri", "धर्माबाद": "Dharmabad",
                  "अर्धापूर": "Ardhapur", "मुदखेड": "Mudkhed", "नायगाव": "Naigaon",
                  "हिमायतनगर": "Himayatnagar",
                  # common Hindi spellings
                  "नायगांव": "Naigaon", "अर्धापुर": "Ardhapur", "हदगांव": "Hadgaon", "देगलुर": "Degloor",
                  "धरमाबाद": "Dharmabad", "मुखेड़": "Mukhed", "कन्धार": "Kandhar"}

LOCALITY_ALIASES = {"wazirabad": "Vazirabad", "वजीराबाद": "Vazirabad", "cidco": "CIDCO"}

_TALUKA_LOWER = {t.lower(): t for t in TALUKA_COORDS}


_SUFFIXES = re.compile(r"\b(town|city|taluka|taluk|tq|tal|district|dist|village|gaon)\b\.?|शहर|तालुका|तालुक्यात|गाव", re.IGNORECASE)


def normalize_taluka(name: str | None) -> str | None:
    """'Mukhed Town', 'mukhed taluka', 'मुखेड शहर' -> 'Mukhed'. Unknown names are returned as given."""
    if not name:
        return None
    raw = name.strip()
    for candidate in (raw, _SUFFIXES.sub(" ", raw)):
        key = " ".join(candidate.split()).lower()
        hit = _TALUKA_LOWER.get(key) or TALUKA_ALIASES.get(key) or TALUKA_ALIASES.get(" ".join(candidate.split()))
        if hit:
            return hit
    return find_taluka_in_text(raw) or raw


def find_taluka_in_text(text: str | None) -> str | None:
    """Code-level fallback when the LLM gave no taluka (or failed): look for a taluka name in the
    complaint itself (English or Devanagari). Returns the first match, or None."""
    if not text:
        return None
    low = text.lower()
    for t in TALUKA_COORDS:  # whole-word English match ("Loha" must not match "Lohar")
        if re.search(rf"\b{re.escape(t.lower())}\b", low):
            return t
    for alias, t in TALUKA_ALIASES.items():
        if not alias.isascii() and alias in text:  # Devanagari: suffixes attach directly (मुखेडच्या)
            return t
    return None


def normalize_locality(name: str | None) -> str | None:
    if not name:
        return None
    s = name.strip()
    return LOCALITY_ALIASES.get(s.lower()) or LOCALITY_ALIASES.get(s) or s


def coords_for(taluka: str | None) -> tuple[float, float] | None:
    return TALUKA_COORDS.get(taluka) if taluka else None
