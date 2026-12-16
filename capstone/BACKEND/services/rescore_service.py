"""Re-score one Golden ID with the stored models (scoring, never training).

After a CRM reviewer links CRM IDs to one Golden ID, that customer's churn,
propensity, CLV, RFM, lifecycle and NBA must come from the COMBINED history.
The models were trained by the scripts in "data baru/prediksi"; they saved the
fitted numbers and rules as JSON, which load_to_duckdb.py puts in the
`model_artifacts` table. This module:

1. reads every linked CRM ID's transactions, items, refunds, consent,
   preferences, complaints and contacts from DuckDB (read-only),
2. computes the features exactly as the scripts do, on the model's
   prediction date (point-in-time),
3. applies the stored logistic-regression numbers and rules,
4. returns one result per Golden ID with every model version it used.

It is pure Python (no pandas/numpy/scikit-learn). Each function names the
script it mirrors; test_rescore_parity.py checks that single-ID customers get
exactly the pipeline's values.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import date, datetime, timedelta
from functools import lru_cache
from statistics import median
from typing import Any

from database import query_rows

ARTIFACTS = ("churn_model", "svc_booking_model", "retail_purchase_model",
             "clv_rules", "rfm_rules", "lifecycle_rules", "nba_rules")
SERVICE_FEATURES = ["days_since_last_service", "services_365d", "service_share",
                    "unique_services", "never_booked_service"]
PRODUCT_FEATURES_ALL = ["days_since_last_product", "products_365d", "product_share",
                        "unique_retail_products", "never_bought_product",
                        "avg_days_between_product", "replenish_ratio"]


# ----------------------------------------------------------------- artifacts
def artifacts_available() -> bool:
    try:
        found = {r["artifact"] for r in query_rows("SELECT artifact FROM model_artifacts")}
        if not set(ARTIFACTS) <= found:
            return False
        # nba_rules.json from before the basket medians were stored cannot reproduce nba.py
        return "basket_value_median" in artifacts()["nba_rules"]
    except Exception:  # table missing in an older hasil.duckdb
        return False


@lru_cache(maxsize=4)
def _artifacts(_key: str) -> dict[str, dict[str, Any]]:
    rows = query_rows("SELECT artifact, content_json FROM model_artifacts")
    return {r["artifact"]: json.loads(r["content_json"]) for r in rows}


def artifacts() -> dict[str, dict[str, Any]]:
    key = query_rows("SELECT string_agg(sha256, ',' ORDER BY artifact) AS k FROM model_artifacts")[0]["k"]
    return _artifacts(key)


def model_versions(a: dict[str, dict[str, Any]]) -> dict[str, str]:
    return {name: a[name].get("model_version") or a[name].get("method_version") or a[name].get("rule_version")
            for name in ARTIFACTS}


# ----------------------------------------------------------------- scoring helpers (= model_json.py)
def _sigmoid_score(model: dict[str, Any], features: dict[str, float]) -> float:
    z = model["intercept"]
    for name, mean, scale, coef in zip(model["features"], model["mean"], model["scale"], model["coef"]):
        z += coef * (features[name] - mean) / scale
    return 1.0 / (1.0 + math.exp(-z))


def _band(model: dict[str, Any], score: float) -> str:
    bands = model["bands"]
    if bands["method"] == "fixed_cuts":
        for name, upper in zip(bands["names"], bands["cuts"][1:]):
            if score <= upper:
                return name
        return bands["names"][-1]
    for name in bands["order_high_to_low"]:
        if name in bands["min_score"] and score >= bands["min_score"][name]:
            return name
    return bands["lowest"]


def _reasons(model: dict[str, Any], features: dict[str, float], text: dict[str, str], up: str, down: str) -> list[str]:
    contrib = [(coef * (features[n] - m) / s, n) for n, m, s, coef in
               zip(model["features"], model["mean"], model["scale"], model["coef"])]
    contrib.sort(key=lambda c: -c[0])
    return [f"{n.upper()}: {text.get(n, n + ' {v}').format(v=features[n])} — {up if c > 0 else down}"
            for c, n in contrib[:3]]


_OPS = {
    ">=": lambda a, b: a is not None and a >= b,
    "<=": lambda a, b: a is not None and a <= b,
    ">": lambda a, b: a is not None and a > b,
    "<": lambda a, b: a is not None and a < b,
    "==": lambda a, b: a == b,
    "in": lambda a, b: a in b,
    "not_null": lambda a, b: a is not None,
}


def _cond(cond: dict[str, Any], values: dict[str, Any]) -> bool:
    if cond.get("always"):
        return True
    if "all" in cond:
        return all(_cond(c, values) for c in cond["all"])
    if "any" in cond:
        return any(_cond(c, values) for c in cond["any"])
    return bool(_OPS[cond["op"]](values.get(cond["field"]), cond.get("value")))


def _round_half_even(x: float, digits: int = 0) -> float:
    """Same as numpy/pandas .round(): scale, round half to even, scale back."""
    if digits >= 0:
        factor = 10 ** digits
        return round(x * factor) / factor
    factor = 10 ** (-digits)
    return round(x / factor) * factor


# ----------------------------------------------------------------- data
def _load(crm_ids: list[str], T: date) -> dict[str, Any]:
    trx = query_rows("""
        SELECT t.transaction_id, t.customer_id, t.transaction_date, t.final_amount,
               r.refund_date, coalesce(r.refund_amount, 0) AS refund_amount, r.refund_type
        FROM transactions t LEFT JOIN refunds r USING (transaction_id)
        WHERE list_contains(?::VARCHAR[], t.customer_id) AND lower(t.status) = 'completed'
        ORDER BY t.transaction_date, t.transaction_id""", [crm_ids])
    items = query_rows("""
        SELECT i.transaction_id, i.item_type, i.item_code, i.subtotal
        FROM transaction_items i JOIN transactions t USING (transaction_id)
        WHERE list_contains(?::VARCHAR[], t.customer_id) AND lower(t.status) = 'completed'""", [crm_ids])
    reg = query_rows("SELECT customer_id, registration_date FROM crm_customers "
                     "WHERE list_contains(?::VARCHAR[], customer_id)", [crm_ids])
    consent = query_rows("""
        SELECT customer_id, channel, state, captured_at, expires_at, event_id FROM consent_events
        WHERE list_contains(?::VARCHAR[], customer_id) AND purpose = 'MARKETING' AND captured_at <= ?
        ORDER BY customer_id, channel, captured_at, event_id""", [crm_ids, T])
    prefs = query_rows("SELECT * FROM communication_preferences WHERE list_contains(?::VARCHAR[], customer_id)",
                       [crm_ids])
    complaints = query_rows("SELECT * FROM complaints WHERE list_contains(?::VARCHAR[], customer_id)", [crm_ids])
    contacts = query_rows("SELECT customer_id, exposure_date, channel FROM campaign_history "
                          "WHERE list_contains(?::VARCHAR[], customer_id)", [crm_ids])
    return {"trx": trx, "items": items, "registration": {r["customer_id"]: r["registration_date"] for r in reg},
            "consent": consent, "prefs": prefs, "complaints": complaints, "contacts": contacts}


def _days(a: date, b: date) -> int:
    return (a - b).days


# ----------------------------------------------------------------- features (= churn.py, propensity_*.py)
def _valid_as_of(trx: list[dict], T: date) -> list[dict]:
    """churn.valid_as_of: on/before T and not fully refunded by T."""
    return [t for t in trx if t["transaction_date"] <= T
            and not (t["refund_type"] == "FULL" and t["refund_date"] is not None and t["refund_date"] <= T)]


def churn_features(data: dict[str, Any], T: date, window_days: int) -> dict[str, float] | None:
    t = _valid_as_of(data["trx"], T)
    if not t:
        return None
    first, last = min(x["transaction_date"] for x in t), max(x["transaction_date"] for x in t)
    start = T - timedelta(days=window_days)
    win = [x for x in t if x["transaction_date"] > start]
    monetary = sum(x["final_amount"] - (x["refund_amount"] if x["refund_date"] is not None and x["refund_date"] <= T
                                        else 0) for x in win)
    frequency = len(win)
    reg = min((d for d in data["registration"].values() if d is not None), default=None)
    tenure = _days(T, reg) if reg is not None else None
    ids = {x["transaction_id"] for x in t}
    unique_products = len({i["item_code"] for i in data["items"] if i["transaction_id"] in ids})
    n_all, span = len(t), _days(last, first)
    avg_gap = span / max(n_all - 1, 1) if n_all > 1 else tenure
    avg_gap = max(avg_gap, 1) if avg_gap is not None else None
    recency = _days(T, last)
    return {
        "first_trx": first, "last_trx": last, "n_all": n_all,
        "recency": recency, "frequency": frequency, "monetary": monetary,
        "avg_order_value": monetary / max(frequency, 1) if frequency > 0 else 0,
        "tenure_days": tenure, "unique_products": unique_products,
        "avg_days_between_trx": avg_gap,
        "recency_to_avg_gap": recency / avg_gap if avg_gap else None,
        "_valid": t,
    }


def _typed_features(base: dict[str, Any], items: list[dict], T: date, window_days: int, item_type: str) -> dict:
    t = base["_valid"]
    by_trx = defaultdict(set)
    for i in items:
        if i["item_type"] == item_type:
            by_trx[i["transaction_id"]].add(i["item_code"])
    typed = [x for x in t if x["transaction_id"] in by_trx]
    start = T - timedelta(days=window_days)
    n_win = sum(1 for x in typed if x["transaction_date"] > start)
    share = n_win / max(base["frequency"], 1) if base["frequency"] > 0 else 0
    unique = len(set().union(*[by_trx[x["transaction_id"]] for x in typed])) if typed else 0
    if typed:
        last, first = max(x["transaction_date"] for x in typed), min(x["transaction_date"] for x in typed)
        since = _days(T, last)
    else:
        last = first = None
        since = base["tenure_days"] + 1
    return {"since": since, "n_win": n_win, "share": share, "unique": unique, "never": 0 if typed else 1,
            "n": len(typed), "first": first, "last": last}


def propensity_features(base: dict[str, Any], items: list[dict], T: date, window_days: int) -> tuple[dict, dict]:
    s = _typed_features(base, items, T, window_days, "SERVICE")
    svc = {"days_since_last_service": s["since"], "services_365d": s["n_win"], "service_share": s["share"],
           "unique_services": s["unique"], "never_booked_service": s["never"]}
    p = _typed_features(base, items, T, window_days, "PRODUCT")
    cycle = (_days(p["last"], p["first"]) / max(p["n"] - 1, 1)) if p["n"] > 1 else base["tenure_days"]
    cycle = max(cycle, 1)
    retail = {"days_since_last_product": p["since"], "products_365d": p["n_win"], "product_share": p["share"],
              "unique_retail_products": p["unique"], "never_bought_product": p["never"],
              "avg_days_between_product": cycle, "replenish_ratio": min(p["since"] / cycle, 50)}
    return svc, retail


# ----------------------------------------------------------------- CLV, RFM, lifecycle
def clv(data: dict[str, Any], T: date, rules: dict[str, Any], churn_score: float | None) -> dict | None:
    """clv.base_values + clv_from_rules."""
    t = [x for x in data["trx"] if x["transaction_date"] <= T]
    if not t:
        return None
    hist = sum(x["final_amount"] - (x["refund_amount"] if x["refund_date"] is not None and x["refund_date"] <= T else 0)
               for x in t)
    n = sum(1 for x in t if not (x["refund_type"] == "FULL" and x["refund_date"] is not None and x["refund_date"] <= T))
    first = min(x["transaction_date"] for x in t)
    months = max(_days(T, first) / rules["days_per_month"], rules["min_active_months"])
    rate = n / months
    avg = hist / max(n, 1)
    retention = (1 - churn_score) ** rules["churn_periods_per_year"] if churn_score is not None else 0.0
    raw = rate * rules["horizon_months"] * avg * retention
    forward = _round_half_even(min(raw, rules["forward_value_cap"]))
    if n < rules["min_transactions"]:
        tier = "INSUFFICIENT_HISTORY"
    elif forward < avg:
        tier = "BRONZE"
    elif forward < rules["tier_cutoffs"]["SILVER_below"]:
        tier = "SILVER"
    elif forward < rules["tier_cutoffs"]["GOLD_below"]:
        tier = "GOLD"
    else:
        tier = "PLATINUM"
    return {"historical_value": _round_half_even(hist), "forward_value": forward,
            "clv_total": _round_half_even(hist + forward), "value_tier": tier, "n_transactions": n,
            "purchase_rate_per_month": _round_half_even(rate, 3), "avg_net_value": _round_half_even(avg),
            "retention_factor_12m": _round_half_even(retention, 4), "capped_flag": raw > rules["forward_value_cap"],
            "method_version": rules["method_version"]}


def _dim(value: float, bounds: dict, higher_is_better: bool) -> int:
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


def rfm(data: dict[str, Any], T: date, rules: dict[str, Any]) -> dict:
    t = [x for x in data["trx"] if x["transaction_date"] <= T and x["refund_type"] != "FULL"]
    if not t:
        return {"rfm_status": "NOT_SCORED_NO_TRANSACTION", "rfm_segment": "Not Scored"}
    first, last = min(x["transaction_date"] for x in t), max(x["transaction_date"] for x in t)
    start = T - timedelta(days=rules["window_days"])
    win = [x for x in t if x["transaction_date"] > start]
    f12, m12 = len(win), sum(x["final_amount"] - x["refund_amount"] for x in win)
    out = {"recency_days": _days(T, last), "frequency_12m": f12, "monetary_12m": _round_half_even(m12)}
    if _days(T, first) < rules["new_days"]:
        return {**out, "rfm_status": "NOT_SCORED_NEW", "rfm_segment": "Not Scored"}
    if f12 == 0:
        return {**out, "rfm_status": "NOT_SCORED_NO_TRX_12M", "rfm_segment": "Not Scored"}
    b = rules["score_bounds"]
    R, F, M = _dim(out["recency_days"], b["R"], False), _dim(f12, b["F"], True), _dim(m12, b["M"], True)
    seg = next(r["segment"] for r in rules["segments"] if _cond(r["when"], {"R": R, "F": F, "M": M}))
    return {**out, "rfm_status": "SCORED", "R": R, "F": F, "M": M, "rfm_code": f"{R}{F}{M}",
            "rfm_total": R + F + M, "rfm_segment": seg, "method_version": rules["method_version"]}


def lifecycle(data: dict[str, Any], T: date, rules: dict[str, Any]) -> dict:
    dates = sorted({x["transaction_date"] for x in _valid_as_of(data["trx"], T)})
    lapsed = rules["lapsed_days"]
    returns = [d2 for d1, d2 in zip(dates, dates[1:]) if _days(d2, d1) > lapsed]
    values = {"has_transaction": bool(dates),
              "days_since_first": _days(T, dates[0]) if dates else None,
              "days_since_last": _days(T, dates[-1]) if dates else None,
              "days_since_last_return": _days(T, max(returns)) if returns else None}
    rule = next(r for r in rules["stages"] if _cond(r["when"], values))
    return {"lifecycle_stage": rule["stage"], "stage_reason": rule["reason"], "transactions": len(dates),
            "days_since_last": values["days_since_last"], "rule_version": rules["rule_version"]}


# ----------------------------------------------------------------- NBA (= nba.py)
CH_MAP = {"email": "EMAIL", "push_notification": "PUSH", "whatsapp": "WHATSAPP", "sms": "SMS"}


def _nba_context(data: dict[str, Any], T: date, rules: dict[str, Any]) -> dict[str, Any]:
    """Consent (opt-out wins across linked IDs), complaints, contacts, channel and send window."""
    ids = sorted({*data["registration"]} | {c["customer_id"] for c in data["consent"]})
    latest: dict[tuple[str, str], dict] = {}
    for ev in data["consent"]:                           # ordered by captured_at, event_id
        latest[(ev["customer_id"], ev["channel"])] = ev
    consent = {}
    for ch in rules["channels"]:
        consent[ch] = all(
            (ev := latest.get((cid, ch))) is not None and ev["state"] == "OPT_IN"
            and (ev["expires_at"] is None or ev["expires_at"] > T) for cid in ids) if ids else False
    prefs = sorted(data["prefs"], key=lambda p: p["customer_id"])
    preferred = prefs[0]["preferred_channel"] if prefs else None
    no_contact = any(p["preferred_channel"] == "NONE" for p in prefs)
    caps = [p["max_contact_per_14d"] for p in prefs if p["max_contact_per_14d"] is not None]
    cap = rules["freq_cap_global"]
    if rules["respect_customer_cap"] and caps:
        cap = min(cap, min(caps))
    win_start = T - timedelta(days=rules["freq_window_days"])
    contacts = sum(1 for c in data["contacts"] if win_start < c["exposure_date"] <= T)
    last_used = None
    if data["contacts"]:
        last_used = CH_MAP.get(max(data["contacts"], key=lambda c: c["exposure_date"])["channel"])
    severe_open = any(c["opened_date"] <= T and c["priority"] == "High"
                      and not ((c["resolved_date"] is not None and c["resolved_date"] <= T) or c["status"] == "Resolved")
                      for c in data["complaints"])
    slot = rules["time_slots"].get(prefs[0]["preferred_time"]) if prefs and prefs[0]["preferred_time"] else None
    start, end = (slot or rules["default_slot"])
    lo, hi = rules["contact_hours"]
    q_end = int(str(prefs[0]["quiet_hours_end"])[:2]) if prefs and prefs[0]["quiet_hours_end"] is not None else lo
    q_start = int(str(prefs[0]["quiet_hours_start"])[:2]) if prefs and prefs[0]["quiet_hours_start"] is not None else hi
    start, end = max(start, max(lo, q_end)), min(end, min(hi, q_start))
    return {"consent": consent, "consent_any": any(consent.values()), "no_contact_requested": no_contact,
            "preferred_channel": preferred, "last_used_channel": last_used, "contacts_14d": contacts,
            "freq_cap": int(cap), "open_severe_complaint": severe_open, "send_window": f"{start:02d}:00-{end:02d}:00"}


def _basket(data: dict[str, Any], T: date, item_type: str) -> tuple[float | None, int]:
    start = T - timedelta(days=365)
    ok = {x["transaction_id"] for x in data["trx"]
          if start < x["transaction_date"] <= T and x["refund_type"] != "FULL"}
    per = defaultdict(float)
    for i in data["items"]:
        if i["transaction_id"] in ok and i["item_type"] == item_type:
            per[i["transaction_id"]] += i["subtotal"]
    return (sum(per.values()) / len(per) if per else None), len(per)


def nba(inputs: dict[str, Any], ctx: dict[str, Any], rules: dict[str, Any]) -> dict[str, Any]:
    stages = rules["check_order"]
    hv = rules["high_value"]["monetary_12m_cut"]
    values = {**inputs, "high_value": inputs.get("monetary_12m") is not None and inputs["monetary_12m"] >= hv}
    rev_90d = (inputs["purchase_rate_per_month"] or 0) * 3 * (inputs["avg_net_value"] or 0)
    react = None
    days = inputs.get("days_since_last")
    if days is not None:
        for lo, hi, label in rules["reactivation_base_rate"]["buckets"]:
            if lo <= days <= hi:
                react = rules["reactivation_base_rate"]["rate"].get(label, rules["reactivation_base_rate"]["overall"])
    candidates = []
    for a in (a for a in rules["catalog"] if a["status"] == "ACTIVE"):
        aid, ar = a["action_id"], rules["action_rules"][a["action_id"]]
        chosen = None
        for pick in (ctx["preferred_channel"], ctx["last_used_channel"]):
            for ch in a["allowed_channels"]:
                if chosen is None and pick == ch and ctx["consent"][ch]:
                    chosen = ch
        for ch in a["allowed_channels"]:
            if chosen is None and ctx["consent"][ch]:
                chosen = ch
        passed = {
            "CONSENT": ctx["consent_any"] and not ctx["no_contact_requested"],
            "RESTRICTED_ATTR": True,
            "SUITABILITY": _cond(ar["suitability"], values),
            "ELIGIBILITY": _cond(ar["eligibility"], values),
            "EXCLUSION": not ctx["open_severe_complaint"],
            "FREQUENCY": ctx["contacts_14d"] < ctx["freq_cap"],
            "CHANNEL": chosen is not None,
        }
        codes = {"CONSENT": "CONSENT_BLOCKED" if not ctx["consent_any"] else "CUSTOMER_REQUESTED_NO_CONTACT",
                 "SUITABILITY": "NOT_SUITABLE", "ELIGIBILITY": "NOT_ELIGIBLE",
                 "EXCLUSION": "OPEN_SEVERE_COMPLAINT", "FREQUENCY": "FREQ_CAP_SUPPRESSED",
                 "CHANNEL": "NO_ELIGIBLE_CHANNEL", "RESTRICTED_ATTR": "RESTRICTED_ATTRIBUTE"}
        blocked = next((s for s in stages[:-1] if not passed[s]), None)
        src = a["propensity_source"]
        p = {"churn_score": inputs["churn_score"], "retail_purchase_score": inputs["retail_score"],
             "service_booking_score": inputs["svc_score"], "reactivation_base_rate": react}[src] or 0
        rev = {"churn_score": rev_90d, "retail_purchase_score": inputs["avg_product_value"],
               "service_booking_score": inputs["avg_service_value"],
               "reactivation_base_rate": inputs["avg_net_value"] or 0}[src] or 0
        band_max = min(rules["incentive_bands"][a["incentive_band"]], rules["global_max_incentive"])
        incentive = _round_half_even(min(a["incentive_pct"] * (inputs["avg_net_value"] or 0), band_max), -3)
        ev = p * rev * a["action_weight"] - incentive * p * a["action_weight"]
        if blocked is None and ev < rules["min_ev_threshold"]:
            blocked = "MIN_EV"
        candidates.append({"action_id": aid, "category": a["category"], "channel": chosen,
                           "blocked_stage": blocked, "blocked_by": "BELOW_MIN_EV" if blocked == "MIN_EV"
                           else codes.get(blocked), "expected_value": _round_half_even(ev),
                           "propensity_used": _round_half_even(p, 4), "propensity_source": src,
                           "incentive_value": incentive, "incentive_band": a["incentive_band"]})
    survivors = [c for c in candidates if c["blocked_stage"] is None]
    survivors.sort(key=lambda c: (-(c["expected_value"] // rules["epsilon"]), c["incentive_value"], -c["expected_value"]))
    if survivors:
        top = survivors[0]
        return {"selected_action_id": top["action_id"], "action_category": top["category"],
                "channel": top["channel"], "expected_value": top["expected_value"],
                "incentive_value": top["incentive_value"], "incentive_band": top["incentive_band"],
                "propensity_used": top["propensity_used"], "send_window": ctx["send_window"],
                "second_action_id": survivors[1]["action_id"] if len(survivors) > 1 else None,
                "no_action_reason": "", "candidates": candidates}
    order = {s: i for i, s in enumerate(stages)}
    furthest = max(candidates, key=lambda c: order.get(c["blocked_stage"], len(stages)))
    reason = ("ALL_CANDIDATES_BLOCKED" if furthest["blocked_stage"] in ("SUITABILITY", "ELIGIBILITY")
              else furthest["blocked_by"])
    return {"selected_action_id": "NO_ACTION", "action_category": "NO_ACTION", "channel": None,
            "expected_value": None, "send_window": "", "no_action_reason": reason, "candidates": candidates}


def _rationale(r: dict[str, Any], ctx: dict[str, Any], s: dict[str, Any], rules: dict[str, Any]) -> str:
    rupiah = lambda x: "Rp{:,.0f}".format(x).replace(",", ".")
    if r["selected_action_id"] == "NO_ACTION":
        reason = r["no_action_reason"]
        text = f"NO_ACTION ({reason}): {rules['reason_text'].get(reason, reason)}."
        if reason == "FREQ_CAP_SUPPRESSED":
            text += f" Sudah {ctx['contacts_14d']} dari {ctx['freq_cap']} kontak dalam 14 hari."
        if reason in ("CONSENT_BLOCKED", "FREQ_CAP_SUPPRESSED", "OPEN_SEVERE_COMPLAINT") and s["churn_score"] is not None:
            text += (f" Skor tetap dicatat: churn {s['churn_score']:.2f}, produk {s['retail_score']:.2f}, "
                     f"layanan {s['svc_score']:.2f}.")
        return text
    a = r["selected_action_id"]
    head = f"Terpilih {a} (nilai harapan {rupiah(r['expected_value'])})."
    if a.startswith("RETENTION"):
        ctxt = (f"Pelanggan {s['lifecycle_stage']} dengan risiko churn {s['churn_band']} "
                f"({s['churn_score']:.2f}); belanja terakhir {s['days_since_last']:.0f} hari lalu.")
    elif a == "REPLENISH_REMINDER":
        ctxt = f"Peluang belanja produk 30 hari {s['retail_score']:.2f} ({s['retail_band']})."
    elif a == "BRANCH_APPOINTMENT_SUGGESTION":
        ctxt = f"Peluang booking layanan 30 hari {s['svc_score']:.2f} ({s['svc_band']})."
    else:
        ctxt = (f"Pelanggan LAPSED, {s['days_since_last']:.0f} hari tanpa transaksi; "
                f"peluang kembali historis {r['propensity_used']:.1%}.")
    inc = ("tanpa insentif" if r["incentive_value"] == 0
           else f"insentif {rupiah(r['incentive_value'])} dalam band {r['incentive_band']}")
    return (f"{head} {ctxt} Consent: opt-in {r['channel']}. "
            f"Frekuensi: {ctx['contacts_14d']} dari {ctx['freq_cap']} kontak terpakai dalam 14 hari. "
            f"Kirim {r['send_window']}, {inc}.")


# ----------------------------------------------------------------- one Golden ID
def score_customer(crm_ids: list[str]) -> dict[str, Any]:
    """Every model for the customer behind these CRM IDs, as of the model's prediction date."""
    a = artifacts()
    cm, sm, rm = a["churn_model"], a["svc_booking_model"], a["retail_purchase_model"]
    T = date.fromisoformat(cm["prediction_date"])
    window = cm["feature_rules"]["frequency_monetary_window_days"]
    data = _load(crm_ids, T)
    out: dict[str, Any] = {"crm_customer_ids": crm_ids, "prediction_date": T.isoformat(),
                           "model_versions": model_versions(a)}

    base = churn_features(data, T, window)
    pop = cm["population"]
    scored = (base is not None and base["tenure_days"] is not None and base["tenure_days"] >= 0
              and base["recency"] <= pop["max_days_since_last_transaction"])
    out["features"] = None if base is None else {k: v for k, v in base.items() if not k.startswith("_")}
    if scored:
        churn = _sigmoid_score(cm, base)
        svc_f, ret_f = propensity_features(base, data["items"], T, window)
        svc = _sigmoid_score(sm, {**base, **svc_f})
        ret = _sigmoid_score(rm, {**base, **ret_f})
        defs = cm["feature_rules"]["definitions"]
        out["churn"] = {"score": _round_half_even(churn, 4), "band": _band(cm, churn),
                        "reasons": _reasons(cm, base, defs, "meningkatkan risiko", "menurunkan risiko"),
                        "model_version": cm["model_version"],
                        "valid_until": (T + timedelta(days=cm["valid_days"])).isoformat()}
        out["svc_booking"] = {"score": _round_half_even(svc, 4), "band": _band(sm, svc),
                              "reasons": _reasons(sm, {**base, **svc_f}, sm["feature_definitions"],
                                                  "menaikkan peluang", "menurunkan peluang"),
                              "model_version": sm["model_version"], "features": svc_f}
        out["retail_purchase"] = {"score": _round_half_even(ret, 4), "band": _band(rm, ret),
                                  "reasons": _reasons(rm, {**base, **ret_f}, rm["feature_definitions"],
                                                      "menaikkan peluang", "menurunkan peluang"),
                                  "model_version": rm["model_version"], "features": ret_f}
    else:
        reason = ("NO_TRANSACTION" if base is None else
                  "LAPSED: tidak bertransaksi > {} hari".format(pop["max_days_since_last_transaction"])
                  if base["recency"] > pop["max_days_since_last_transaction"] else "NOT_REGISTERED")
        out["churn"] = out["svc_booking"] = out["retail_purchase"] = {"score": None, "band": None,
                                                                      "not_scored_reason": reason}
    churn_score = out["churn"]["score"]
    out["clv"] = clv(data, T, a["clv_rules"], churn_score)
    out["rfm"] = rfm(data, T, a["rfm_rules"])
    out["lifecycle"] = lifecycle(data, T, a["lifecycle_rules"])

    nr = a["nba_rules"]
    ctx = _nba_context(data, T, nr)
    prod_avg, prod_n = _basket(data, T, "PRODUCT")
    svc_avg, svc_n = _basket(data, T, "SERVICE")
    inputs = {
        "churn_score": churn_score, "churn_band": out["churn"]["band"],
        "svc_score": out["svc_booking"]["score"], "svc_band": out["svc_booking"]["band"],
        "retail_score": out["retail_purchase"]["score"], "retail_band": out["retail_purchase"]["band"],
        "lifecycle_stage": out["lifecycle"]["lifecycle_stage"], "days_since_last": out["lifecycle"]["days_since_last"],
        "monetary_12m": out["rfm"].get("monetary_12m"),
        "purchase_rate_per_month": out["clv"]["purchase_rate_per_month"] if out["clv"] else None,
        "avg_net_value": out["clv"]["avg_net_value"] if out["clv"] else None,
        "product_trx_12m": prod_n, "service_trx_12m": svc_n,
        "avg_product_value": prod_avg if prod_avg is not None else nr["basket_value_median"]["product"],
        "avg_service_value": svc_avg if svc_avg is not None else nr["basket_value_median"]["service"],
    }
    decision = nba(inputs, ctx, nr)
    decision["rationale"] = _rationale(decision, ctx, {**inputs}, nr)
    decision["contacts_14d"], decision["freq_cap"] = ctx["contacts_14d"], ctx["freq_cap"]
    decision["consent_opt_out_wins"] = ctx["consent"]
    decision["rule_version"] = nr["rule_version"]
    out["nba"] = decision
    return out


# ----------------------------------------------------------------- stored results (workflow SQLite)
def rescore_golden(golden_customer_id: str, *, trigger: str, actor: str, role: str,
                   review_id: str | None = None) -> dict[str, Any]:
    """Score one Golden ID now and keep the result (with versions) plus an audit event."""
    from golden_ids import crm_customers_for_golden_id
    from workflow_store import audit, connection, new_id, now_iso

    crm_ids = crm_customers_for_golden_id(golden_customer_id)
    if not crm_ids:
        raise LookupError(f"Golden ID {golden_customer_id} has no linked CRM ID.")
    result = score_customer(crm_ids)
    result["golden_customer_id"] = golden_customer_id
    rescore_id, at = new_id(), now_iso()
    result.update({"rescore_id": rescore_id, "rescored_at": at, "trigger": trigger, "review_id": review_id})
    with connection() as conn:
        conn.execute("INSERT INTO customer_rescores VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (rescore_id, golden_customer_id, json.dumps(crm_ids), result["prediction_date"],
                      json.dumps(result["model_versions"]), json.dumps(result, default=str),
                      trigger, review_id, actor, role, at))
        audit(conn, entity_type="customer_rescore", entity_id=golden_customer_id, action="RESCORE",
              actor_user_id=actor, actor_role=role,
              detail={"rescore_id": rescore_id, "trigger": trigger, "review_id": review_id,
                      "crm_customer_ids": crm_ids, "model_versions": result["model_versions"],
                      "churn_score": result["churn"]["score"], "nba": result["nba"]["selected_action_id"]})
    return result


def latest(golden_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Latest stored rescore per Golden ID, only if it still covers the current linked CRM IDs."""
    from golden_ids import crm_customers_for_golden_id
    from workflow_store import connection, rows

    if not golden_ids:
        return {}
    marks = ",".join("?" * len(golden_ids))
    with connection() as conn:
        found = rows(conn, f"""
            SELECT golden_customer_id, crm_customer_ids, result_json FROM customer_rescores r
            WHERE golden_customer_id IN ({marks}) AND created_at = (
                SELECT max(created_at) FROM customer_rescores x WHERE x.golden_customer_id = r.golden_customer_id)""",
                     list(golden_ids))
    out = {}
    for r in found:
        current = crm_customers_for_golden_id(r["golden_customer_id"])
        if sorted(json.loads(r["crm_customer_ids"])) == sorted(current):
            out[r["golden_customer_id"]] = json.loads(r["result_json"])
    return out


def all_latest() -> dict[str, dict[str, Any]]:
    """Latest valid rescore of every Golden ID that has one."""
    from workflow_store import connection, rows

    with connection() as conn:
        goldens = [r["g"] for r in rows(conn, "SELECT DISTINCT golden_customer_id AS g FROM customer_rescores")]
    return latest(goldens)


def rescore_after_decision(goldens: set[str], *, actor: str, role: str, review_id: str) -> list[dict[str, Any]]:
    """Called after an identity review decision: rescore every Golden ID the decision touched."""
    if not artifacts_available():
        return []
    done = []
    for g in sorted(goldens):
        try:
            r = rescore_golden(g, trigger="IDENTITY_DECISION", actor=actor, role=role, review_id=review_id)
            done.append({"golden_customer_id": g, "churn_score": r["churn"]["score"],
                         "nba": r["nba"]["selected_action_id"]})
        except LookupError:
            continue  # golden no longer has CRM IDs (e.g. a source record only)
    return done
