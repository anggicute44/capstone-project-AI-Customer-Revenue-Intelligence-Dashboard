"""Restricted attributes: never ingested, stored, used as a feature, used in a
rule or referenced in a message (FRD FR-PCA-002). The governance registry in
SQLite can extend this list; these defaults always apply."""

from __future__ import annotations

import re

DEFAULT_RESTRICTED: dict[str, str] = {
    "agama": "Agama", "religion": "Agama",
    "etnis": "Etnis / ras", "ethnicity": "Etnis / ras", "suku": "Etnis / ras", "ras": "Etnis / ras",
    "race": "Etnis / ras",
    "diagnosis": "Kesehatan / medis", "diagnosa": "Kesehatan / medis", "penyakit": "Kesehatan / medis",
    "medical_condition": "Kesehatan / medis", "kondisi_medis": "Kesehatan / medis",
    "kehamilan": "Kesehatan / medis", "pregnancy": "Kesehatan / medis",
    "politik": "Preferensi politik", "political": "Preferensi politik", "partai": "Preferensi politik",
    "orientasi_seksual": "Orientasi seksual", "sexual_orientation": "Orientasi seksual",
    "disabilitas": "Disabilitas", "disability": "Disabilitas",
}


def _normalise(text: str) -> str:
    return re.sub(r"[\s\-]+", "_", text.casefold())


def find_restricted(text: str, terms: dict[str, str] | None = None) -> list[str]:
    """Restricted terms that appear as whole words in text, column names or expressions."""
    terms = terms or DEFAULT_RESTRICTED
    normalised = _normalise(text or "")
    found = []
    for term in terms:
        if re.search(rf"(?<![a-z0-9]){re.escape(_normalise(term))}(?![a-z0-9])", normalised):
            found.append(term)
    return sorted(set(found))
