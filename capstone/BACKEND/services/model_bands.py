"""One churn risk band rule for the whole app: the one stored with the churn model.

churn.py saves its bands in churn_model.json (model_artifacts): pd.cut with fixed cuts, upper
bound inclusive, e.g. (0, 0.3] LOW, (0.3, 0.5] MEDIUM, (0.5, 0.7] HIGH, (0.7, 1] VERY_HIGH.
Every page (Churn, Customer 360, drift, audiences) reads the bands from here, so a customer has
the same band everywhere and the same band the NBA rules used.
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from database import query_rows

DEFAULT = {"cuts": [0.0, 0.3, 0.5, 0.7, 1.0], "names": ["LOW", "MEDIUM", "HIGH", "VERY_HIGH"]}
LABEL_ID = {"VERY_HIGH": "Sangat tinggi", "HIGH": "Tinggi", "MEDIUM": "Sedang", "LOW": "Rendah"}


@lru_cache(maxsize=4)
def _load(_key: str) -> dict[str, Any]:
    try:
        row = query_rows("SELECT content_json FROM model_artifacts WHERE artifact = 'churn_model'")
        if row:
            model = json.loads(row[0]["content_json"])
            bands = model.get("bands") or {}
            if bands.get("method") == "fixed_cuts":
                return {"cuts": bands["cuts"], "names": bands["names"],
                        "version": model.get("model_version"), "source": "churn_model.json"}
    except Exception:
        pass
    return {**DEFAULT, "version": None, "source": "default (churn.py)"}


def churn_bands() -> dict[str, Any]:
    try:
        key = query_rows("SELECT coalesce(max(sha256), '') AS k FROM model_artifacts WHERE artifact = 'churn_model'")[0]["k"]
    except Exception:
        key = ""
    return _load(key)


def band_of(score: float | None) -> str | None:
    if score is None:
        return None
    b = churn_bands()
    for name, upper in zip(b["names"], b["cuts"][1:]):
        if score <= upper:
            return name
    return b["names"][-1]


def band_sql(column: str) -> str:
    b = churn_bands()
    parts = [f"WHEN {column} <= {upper!r} THEN '{name}'" for name, upper in zip(b["names"][:-1], b["cuts"][1:-1])]
    return f"CASE WHEN {column} IS NULL THEN NULL {' '.join(parts)} ELSE '{b['names'][-1]}' END"


def order_high_to_low() -> list[str]:
    return list(reversed(churn_bands()["names"]))


def rule_text() -> str:
    b = churn_bands()
    cuts, names = b["cuts"], b["names"]
    pieces = [f"{names[0]} ≤ {cuts[1]}"] + [f"{n} {cuts[i]}–{cuts[i + 1]}" for i, n in enumerate(names) if 0 < i < len(names) - 1] \
        + [f"{names[-1]} > {cuts[-2]}"]
    return " · ".join(pieces)
