"""Penerapan model & aturan yang tersimpan (model_artifacts di hasil.duckdb).

Disalin dari prediksi/model_json.py supaya hasil di aplikasi identik dengan pipeline:
skor churn dari koefisien logistic regression, CLV dari clv_rules, RFM dari rfm_rules,
lifecycle dari lifecycle_rules. Ini SKORING (inferensi), bukan pelatihan.
"""

from __future__ import annotations

import math

import numpy as np

_OPS = {
    ">=": lambda a, b: a is not None and a >= b,
    "<=": lambda a, b: a is not None and a <= b,
    ">": lambda a, b: a is not None and a > b,
    "<": lambda a, b: a is not None and a < b,
    "==": lambda a, b: a == b,
    "in": lambda a, b: a in b,
    "not_null": lambda a, b: a is not None,
}


def score_from_json(model: dict, X) -> np.ndarray:
    X = np.asarray(X, dtype=float)
    mean, scale = np.asarray(model["mean"]), np.asarray(model["scale"])
    z = model["intercept"] + ((X - mean) / scale) @ np.asarray(model["coef"])
    return 1.0 / (1.0 + np.exp(-z))


def contributions(model: dict, X) -> np.ndarray:
    X = np.asarray(X, dtype=float)
    return ((X - np.asarray(model["mean"])) / np.asarray(model["scale"])) * np.asarray(model["coef"])


def band_from_json(model: dict, score: float) -> str:
    bands = model["bands"]
    for name, upper in zip(bands["names"], bands["cuts"][1:]):
        if score <= upper:
            return name
    return bands["names"][-1]


def eval_condition(cond: dict, values: dict) -> bool:
    if cond.get("always"):
        return True
    if "all" in cond:
        return all(eval_condition(c, values) for c in cond["all"])
    if "any" in cond:
        return any(eval_condition(c, values) for c in cond["any"])
    value = values.get(cond["field"])
    if isinstance(value, float) and math.isnan(value):
        value = None
    return bool(_OPS[cond["op"]](value, cond.get("value")))


def clv_from_rules(rules: dict, *, historical_value: float, n_transactions: int, days_since_first: int,
                   churn_score) -> dict:
    months = max(days_since_first / rules["days_per_month"], rules["min_active_months"])
    rate = n_transactions / months
    avg = historical_value / max(n_transactions, 1)
    retention = (1 - churn_score) ** rules["churn_periods_per_year"] if churn_score is not None else 0.0
    raw = rate * rules["horizon_months"] * avg * retention
    forward = float(np.round(min(raw, rules["forward_value_cap"])))
    if n_transactions < rules["min_transactions"]:
        tier = "INSUFFICIENT_HISTORY"
    elif forward < avg:
        tier = "BRONZE"
    elif forward < rules["tier_cutoffs"]["SILVER_below"]:
        tier = "SILVER"
    elif forward < rules["tier_cutoffs"]["GOLD_below"]:
        tier = "GOLD"
    else:
        tier = "PLATINUM"
    return {"forward_value": forward, "clv_total": float(np.round(historical_value + forward)),
            "value_tier": tier, "purchase_rate_per_month": rate, "avg_net_value": avg,
            "retention_factor_12m": retention}


def _dimension_score(value, bounds: dict, higher_is_better: bool) -> int:
    order = range(1, 6) if higher_is_better else range(5, 0, -1)
    last = None
    for s in order:
        b = bounds.get(str(s))
        if b is None:
            continue
        last = s
        if value <= b["max"]:
            return s
    return last


def rfm_from_rules(rules: dict, *, has_transaction: bool, days_since_first, recency_days,
                   frequency_12m: int, monetary_12m: float) -> dict:
    if not has_transaction:
        return {"rfm_status": "NOT_SCORED_NO_TRANSACTION", "rfm_segment": "Not Scored"}
    if days_since_first < rules["new_days"]:
        return {"rfm_status": "NOT_SCORED_NEW", "rfm_segment": "Not Scored"}
    if frequency_12m == 0:
        return {"rfm_status": "NOT_SCORED_NO_TRX_12M", "rfm_segment": "Not Scored"}
    b = rules["score_bounds"]
    R = _dimension_score(recency_days, b["R"], higher_is_better=False)
    F = _dimension_score(frequency_12m, b["F"], higher_is_better=True)
    M = _dimension_score(monetary_12m, b["M"], higher_is_better=True)
    seg = next(r["segment"] for r in rules["segments"] if eval_condition(r["when"], {"R": R, "F": F, "M": M}))
    return {"rfm_status": "SCORED", "R": R, "F": F, "M": M, "rfm_code": f"{R}-{F}-{M}",
            "rfm_total": R + F + M, "rfm_segment": seg}


def lifecycle_from_rules(rules: dict, *, days_since_first, days_since_last, days_since_last_return) -> str:
    values = {"has_transaction": days_since_last is not None, "days_since_first": days_since_first,
              "days_since_last": days_since_last, "days_since_last_return": days_since_last_return}
    return next(r["stage"] for r in rules["stages"] if eval_condition(r["when"], values))
