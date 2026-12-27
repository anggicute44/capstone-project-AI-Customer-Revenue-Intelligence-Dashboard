"""Business insights built on the team outputs and rule.docx definitions.

Rules used (rule.docx):
* Membership uses rolling validity: it is extended 60 days after every
  completed transaction. Valid-until = last completed transaction + 60 days.
  "Hampir habis" = 0-10 days left; "Kedaluwarsa" = past valid-until.
* Churned = no transaction for more than 90 days.
* CLV tier and lifecycle come from the team outputs (clv_scores, lifecycle_segments).
All dates are measured at the observation cutoff = latest transaction date.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

from database import query_rows

MEMBERSHIP_DAYS = 60
EXPIRING_DAYS = 10
CHURN_DAYS = 90
RISK_BANDS = (("Tinggi", 0.7, 1.01), ("Sedang", 0.4, 0.7), ("Rendah", 0.0, 0.4))

BASE_CTE = f"""
WITH cutoff AS (SELECT max(transaction_date) AS d FROM transactions),
rescore AS (__RESCORE_OVERLAY__),
idmap AS (SELECT crm_customer_id, primary_id FROM rescore),
trx AS (
    SELECT coalesce(i.primary_id, t.customer_id) AS customer_id,
           max(transaction_date) AS last_transaction_date,
           count(DISTINCT transaction_id) AS transactions,
           sum(final_amount) AS total_spend
    FROM transactions t LEFT JOIN idmap i ON i.crm_customer_id = t.customer_id
    WHERE status = 'Completed' GROUP BY 1
),
open_complaints AS (
    SELECT coalesce(i.primary_id, x.customer_id) AS customer_id, count(*) AS open_complaints
    FROM complaints x LEFT JOIN idmap i ON i.crm_customer_id = x.customer_id
    WHERE status = 'In Progress' GROUP BY 1
),
consents AS (
    -- a merged Golden ID: opt-out wins across its CRM IDs
    SELECT coalesce(i.primary_id, x.customer_id) AS customer_id,
           bool_and(consent_email) AS consent_email, bool_and(consent_whatsapp) AS consent_whatsapp,
           bool_and(consent_sms) AS consent_sms, bool_and(consent_push) AS consent_push
    FROM customer_consents x LEFT JOIN idmap i ON i.crm_customer_id = x.customer_id GROUP BY 1
),
nba AS (
    SELECT crm_customer_id, selected_action, recommended_channel, expected_value
    FROM nba_decisions_v2
    QUALIFY row_number() OVER (PARTITION BY crm_customer_id ORDER BY imported_at DESC) = 1
),
base AS (
    SELECT
        m.crm_customer_id AS customer_id,
        coalesce(ro.golden_customer_id, m.golden_customer_id) AS golden_customer_id,
        CASE WHEN ro.crm_customer_id IS NULL THEN m.identity_status ELSE 'RESOLVED_MANUAL' END AS identity_status,
        c.full_name AS customer_name,
        c.membership_tier,
        CASE WHEN ro.crm_customer_id IS NULL THEN coalesce(l.lifecycle_status, 'Belum diklasifikasi')
             ELSE ro.lifecycle_status END AS lifecycle_status,
        CASE WHEN ro.crm_customer_id IS NULL THEN coalesce(k.tier, 'Belum diklasifikasi')
             ELSE coalesce(ro.clv_tier, 'Belum diklasifikasi') END AS clv_tier,
        CASE WHEN ro.crm_customer_id IS NULL THEN k.clv ELSE ro.clv END AS clv,
        CASE WHEN ro.crm_customer_id IS NULL THEN k.aov ELSE ro.aov END AS aov,
        CASE WHEN ro.crm_customer_id IS NULL THEN r.rfm_code ELSE ro.rfm_code END AS rfm_code,
        CASE WHEN ro.crm_customer_id IS NULL THEN r.r_score ELSE ro.r_score END AS r_score,
        CASE WHEN ro.crm_customer_id IS NULL THEN r.f_score ELSE ro.f_score END AS f_score,
        CASE WHEN ro.crm_customer_id IS NULL THEN r.m_score ELSE ro.m_score END AS m_score,
        CASE WHEN ro.crm_customer_id IS NULL THEN r.rfm_total_score ELSE ro.rfm_total_score END AS rfm_total_score,
        CASE WHEN ro.crm_customer_id IS NULL THEN coalesce(r.rfm_segment, 'Not Scored') ELSE ro.rfm_segment END
            AS rfm_segment,
        CASE WHEN ro.crm_customer_id IS NULL THEN p.propensity_service_booking ELSE ro.propensity_service_booking END
            AS propensity_service_booking,
        CASE WHEN ro.crm_customer_id IS NULL THEN p.propensity_repeat_buy ELSE ro.propensity_repeat_buy END
            AS propensity_repeat_buy,
        CASE WHEN ro.crm_customer_id IS NULL THEN p.propensity_winback END AS propensity_winback,
        CASE WHEN ro.crm_customer_id IS NULL THEN p.propensity_high_value END AS propensity_high_value,
        CASE WHEN ro.crm_customer_id IS NULL THEN ch.churn_prob ELSE ro.churn_prob END AS churn_prob,
        CASE WHEN ro.crm_customer_id IS NULL THEN ch.churn_pred ELSE ro.churn_pred END AS churn_pred,
        ro.crm_customer_id IS NOT NULL AS rescored,
        CASE WHEN ro.crm_customer_id IS NULL THEN cpb.band END AS pipeline_churn_band,
        t.last_transaction_date, t.transactions, t.total_spend,
        CAST(t.last_transaction_date + INTERVAL {MEMBERSHIP_DAYS} DAY AS DATE) AS membership_valid_until,
        date_diff('day', (SELECT d FROM cutoff),
                  CAST(t.last_transaction_date + INTERVAL {MEMBERSHIP_DAYS} DAY AS DATE)) AS membership_days_left,
        date_diff('day', t.last_transaction_date, (SELECT d FROM cutoff)) AS recency_days,
        coalesce(o.open_complaints, 0) AS open_complaints,
        CASE WHEN ro.crm_customer_id IS NULL THEN n.selected_action ELSE ro.nba_action END AS nba_action,
        CASE WHEN ro.crm_customer_id IS NOT NULL THEN ro.nba_reason_code
             WHEN nd.selected_action_id = 'NO_ACTION' THEN nd.no_action_reason
             ELSE nd.selected_action_id END AS nba_action_detail,
        CASE WHEN ro.crm_customer_id IS NULL THEN n.recommended_channel ELSE ro.nba_channel END AS nba_channel,
        CASE WHEN ro.crm_customer_id IS NULL THEN n.expected_value ELSE ro.nba_expected_value END
            AS nba_expected_value,
        cs.consent_email, cs.consent_whatsapp, cs.consent_sms, cs.consent_push
    FROM golden_customer_map m
    JOIN crm_customers c ON c.customer_id = m.crm_customer_id
    LEFT JOIN lifecycle_segments l ON l.golden_customer_id = m.golden_customer_id
    LEFT JOIN clv_scores k ON k.golden_customer_id = m.golden_customer_id
    LEFT JOIN rfm_scores r ON r.golden_customer_id = m.golden_customer_id
    LEFT JOIN propensity_scores p ON p.golden_customer_id = m.golden_customer_id
    LEFT JOIN dataset_churn_predicted ch ON ch.customer_id = m.crm_customer_id
    LEFT JOIN churn_predictions cpb ON cpb.customer_id = m.crm_customer_id
    LEFT JOIN nba_decisions nd ON nd.customer_id = m.crm_customer_id
    LEFT JOIN trx t ON t.customer_id = m.crm_customer_id
    LEFT JOIN open_complaints o ON o.customer_id = m.crm_customer_id
    LEFT JOIN nba n ON n.crm_customer_id = m.crm_customer_id
    LEFT JOIN consents cs ON cs.customer_id = m.crm_customer_id
    LEFT JOIN rescore ro ON ro.crm_customer_id = m.crm_customer_id
    WHERE /*one-row-per-golden*/ coalesce(ro.is_primary, TRUE)
),
enriched AS (
    SELECT *,
        CASE
            WHEN membership_days_left IS NULL THEN 'Tanpa transaksi'
            WHEN membership_days_left < 0 THEN 'Kedaluwarsa'
            WHEN membership_days_left <= {EXPIRING_DAYS} THEN 'Hampir habis'
            ELSE 'Aktif'
        END AS membership_validity,
        coalesce(pipeline_churn_band, __CHURN_BAND_CASE__) AS churn_risk_band,
        coalesce(recency_days > {CHURN_DAYS}, FALSE) AS churned_by_rule,
        clv * coalesce(churn_prob, 0) AS clv_at_risk
    FROM base
)
"""

CUSTOMER_COLUMNS = """
    customer_id, golden_customer_id, customer_name, membership_tier, lifecycle_status,
    clv_tier, clv, rfm_code, rfm_total_score, rfm_segment, churn_prob, churn_risk_band,
    propensity_repeat_buy, propensity_service_booking, propensity_winback, propensity_high_value,
    CAST(last_transaction_date AS VARCHAR) AS last_transaction_date,
    CAST(membership_valid_until AS VARCHAR) AS membership_valid_until,
    membership_days_left, membership_validity, recency_days, open_complaints,
    nba_action, nba_action_detail, nba_channel, nba_expected_value, clv_at_risk,
    consent_email, consent_whatsapp
"""

SORTS = {
    "clv": "clv DESC NULLS LAST",
    "churn": "churn_prob DESC NULLS LAST, clv DESC NULLS LAST",
    "risk_value": "clv_at_risk DESC NULLS LAST",
    "expiry": "membership_days_left ASC NULLS LAST, clv DESC NULLS LAST",
    "repeat_buy": "propensity_repeat_buy DESC NULLS LAST",
    "name": "customer_name",
}
FILTERS = (
    "lifecycle_status", "clv_tier", "membership_validity", "churn_risk_band",
    "membership_tier", "nba_action", "rfm_segment",
)


LIFECYCLE_LEGACY = {"NEW": "New Customers", "ACTIVE": "Active Customers", "AT_RISK": "At Risk Customers",
                    "LAPSED": "Dormant Customers", "REACTIVATED": "Reactivated Customers"}
ACTION_LEGACY = {"RETENTION_CALL_OFFER": "RETENTION_OUTREACH", "RETENTION_DISCOUNT_OFFER": "RETENTION_OUTREACH",
                 "REACTIVATION_OFFER": "RETENTION_OUTREACH", "REPLENISH_REMINDER": "CROSS_SELL",
                 "BRANCH_APPOINTMENT_SUGGESTION": "UPSELL", "NO_ACTION": "NO_ACTION"}
CHANNEL_LEGACY = {"WHATSAPP": "WhatsApp", "EMAIL": "Email", "SMS": "SMS", "PUSH": "Push Notification"}
_EMPTY_OVERLAY = ("SELECT NULL::VARCHAR AS crm_customer_id, NULL::VARCHAR AS primary_id, "
                  "NULL::VARCHAR AS golden_customer_id, NULL::BOOLEAN AS is_primary, NULL::VARCHAR AS lifecycle_status, "
                  "NULL::VARCHAR AS clv_tier, NULL::DOUBLE AS clv, NULL::DOUBLE AS aov, NULL::VARCHAR AS rfm_code, "
                  "NULL::BIGINT AS r_score, NULL::BIGINT AS f_score, NULL::BIGINT AS m_score, "
                  "NULL::BIGINT AS rfm_total_score, NULL::DOUBLE AS propensity_repeat_buy, NULL::DOUBLE AS churn_prob, "
                  "NULL::BIGINT AS churn_pred, NULL::VARCHAR AS nba_action, NULL::VARCHAR AS nba_channel, "
                  "NULL::DOUBLE AS nba_expected_value, NULL::VARCHAR AS nba_reason_code, NULL::VARCHAR AS nba_rationale, "
                  "NULL::VARCHAR AS rfm_segment, NULL::DOUBLE AS propensity_service_booking "
                  "WHERE FALSE")


def _lit(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return repr(float(value)) if isinstance(value, float) else str(int(value))
    return "'" + str(value).replace("'", "''") + "'"


def legacy_view(result: dict[str, Any]) -> dict[str, Any]:
    """One Golden ID rescore in the vocabulary of the CRM insight pages (as load_to_duckdb.py maps it)."""
    clv, rfm, life, nba = result["clv"] or {}, result["rfm"], result["lifecycle"], result["nba"]
    stage = life["lifecycle_stage"]
    lifecycle = ("Loyal Customers" if stage == "ACTIVE" and rfm.get("rfm_segment") in ("Champions", "Loyal")
                 else LIFECYCLE_LEGACY.get(stage, stage))
    tier = clv.get("value_tier")
    tier = "Insufficient History" if tier == "INSUFFICIENT_HISTORY" else (tier.title() if tier else None)
    score = result["churn"]["score"]
    return {"lifecycle_status": lifecycle, "clv_tier": tier, "clv": clv.get("clv_total"),
            "aov": clv.get("avg_net_value"), "rfm_code": rfm.get("rfm_code"), "r_score": rfm.get("R"),
            "f_score": rfm.get("F"), "m_score": rfm.get("M"), "rfm_total_score": rfm.get("rfm_total"),
            "propensity_repeat_buy": result["retail_purchase"]["score"], "churn_prob": score,
            "churn_pred": None if score is None else int(score >= 0.5),
            "nba_action": ACTION_LEGACY.get(nba["selected_action_id"], nba["selected_action_id"]),
            "nba_channel": CHANNEL_LEGACY.get(nba.get("channel"), "No contact"),
            "nba_expected_value": nba.get("expected_value") or 0.0,
            "nba_reason_code": nba.get("no_action_reason") or nba["selected_action_id"],
            "nba_rationale": nba.get("rationale"),
            "rfm_segment": rfm.get("rfm_segment") or "Not Scored",
            "propensity_service_booking": result["svc_booking"]["score"]}


def _overlay_sql() -> str:
    """Latest Golden ID rescores as a literal table: every linked CRM ID maps to the primary one."""
    try:
        from services import rescore_service

        results = rescore_service.all_latest()
    except Exception:
        results = {}
    rows = []
    for golden, r in sorted(results.items()):
        ids = r["crm_customer_ids"]
        v = legacy_view(r)
        for cid in ids:
            rows.append("(" + ", ".join(_lit(x) for x in (
                cid, ids[0], golden, cid == ids[0], v["lifecycle_status"], v["clv_tier"], v["clv"], v["aov"],
                v["rfm_code"], v["r_score"], v["f_score"], v["m_score"], v["rfm_total_score"],
                v["propensity_repeat_buy"], v["churn_prob"], v["churn_pred"], v["nba_action"], v["nba_channel"],
                v["nba_expected_value"], v["nba_reason_code"], v["nba_rationale"], v["rfm_segment"],
                v["propensity_service_booking"])) + ")")
    if not rows:
        return _EMPTY_OVERLAY
    return ("SELECT * FROM (VALUES " + ", ".join(rows) + ") AS v(crm_customer_id, primary_id, golden_customer_id, "
            "is_primary, lifecycle_status, clv_tier, clv, aov, rfm_code, r_score, f_score, m_score, rfm_total_score, "
            "propensity_repeat_buy, churn_prob, churn_pred, nba_action, nba_channel, nba_expected_value, "
            "nba_reason_code, nba_rationale, rfm_segment, propensity_service_booking)")


def base_cte() -> str:
    from services.model_bands import band_sql

    return (BASE_CTE.replace("__RESCORE_OVERLAY__", _overlay_sql())
            .replace("__CHURN_BAND_CASE__", band_sql("churn_prob")))


def _rows(sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
    return query_rows(base_cte() + sql, params or [])


def available() -> bool:
    needed = {"golden_customer_map", "lifecycle_segments", "clv_scores", "rfm_scores",
              "propensity_scores", "nba_decisions_v2"}
    present = {r["table_name"] for r in query_rows(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'")}
    return needed <= present


def _ok(data: dict[str, Any], message: str) -> dict[str, Any]:
    return {"success": True, "data": data, "message": message, "status": "OK"}


def _missing() -> dict[str, Any]:
    return {"success": True, "data": {"available": False},
            "message": "Team outputs are not imported yet. Restart the backend so they are imported.",
            "status": "PARTIAL"}


def _cutoff() -> str:
    value = query_rows("SELECT max(transaction_date) AS d FROM transactions")[0]["d"]
    return value.isoformat() if value else None


def customers(*, filters: dict[str, Any], search: str | None, sort: str,
              limit: int, offset: int, where_extra: str = "") -> dict[str, Any]:
    predicates, params = ["TRUE"], []
    for key in FILTERS:
        if filters.get(key):
            predicates.append(f"{key} = ?")
            params.append(filters[key])
    if search:
        # a CRM ID merged into another Golden ID is found through its primary row
        predicates.append("(customer_id ILIKE ? OR golden_customer_id ILIKE ? OR customer_name ILIKE ? "
                          "OR customer_id IN (SELECT primary_id FROM rescore WHERE crm_customer_id ILIKE ?))")
        params += [f"%{search}%"] * 4
    if where_extra:
        predicates.append(where_extra)
    where = " WHERE " + " AND ".join(predicates)
    total = _rows(f"SELECT count(*) AS n FROM enriched {where}", params)[0]["n"]
    items = _rows(
        f"SELECT {CUSTOMER_COLUMNS} FROM enriched {where} ORDER BY {SORTS.get(sort, SORTS['clv'])}, customer_id "
        "LIMIT ? OFFSET ?", [*params, limit, offset])
    return {"items": items, "total": int(total), "limit": limit, "offset": offset}


def get_overview() -> dict[str, Any]:
    if not available():
        return _missing()
    kpi = _rows("""
        SELECT count(*) AS customers,
               count(*) FILTER (WHERE membership_validity = 'Aktif') AS active_memberships,
               count(*) FILTER (WHERE membership_validity = 'Hampir habis') AS expiring_memberships,
               count(*) FILTER (WHERE membership_validity = 'Kedaluwarsa') AS expired_memberships,
               count(*) FILTER (WHERE churned_by_rule) AS churned_by_rule,
               count(*) FILTER (WHERE churn_pred = 1) AS predicted_churn,
               sum(clv_at_risk) FILTER (WHERE churn_pred = 1) AS revenue_at_risk,
               sum(clv) AS total_clv,
               avg(churn_prob) AS avg_churn_prob,
               count(*) FILTER (WHERE open_complaints > 0) AS customers_with_open_complaints,
               count(*) FILTER (WHERE nba_action IS NOT NULL AND nba_action <> 'NO_ACTION') AS nba_candidates
        FROM enriched""")[0]
    lifecycle = _rows("""
        SELECT lifecycle_status AS segment, count(*) AS customers, avg(clv) AS avg_clv,
               avg(churn_prob) AS avg_churn_prob
        FROM enriched GROUP BY 1 ORDER BY customers DESC""")
    tiers = _rows("""
        SELECT clv_tier AS tier, count(*) AS customers, sum(clv) AS total_clv
        FROM enriched GROUP BY 1 ORDER BY total_clv DESC NULLS LAST""")
    validity = _rows("""
        SELECT membership_validity AS status, count(*) AS customers
        FROM enriched GROUP BY 1 ORDER BY customers DESC""")
    return _ok({"available": True, "observation_cutoff": _cutoff(), "kpi": kpi,
                "lifecycle": lifecycle, "clv_tiers": tiers, "membership_validity": validity},
               "CRM overview from team outputs.")


def get_segmentation() -> dict[str, Any]:
    if not available():
        return _missing()
    lifecycle = _rows("""
        SELECT lifecycle_status AS segment, count(*) AS customers,
               count(*) * 1.0 / sum(count(*)) OVER () AS share,
               avg(total_spend) AS avg_spend, avg(transactions) AS avg_transactions,
               avg(recency_days) AS avg_recency_days, avg(clv) AS avg_clv,
               avg(churn_prob) AS avg_churn_prob, avg(rfm_total_score) AS avg_rfm_score
        FROM enriched GROUP BY 1 ORDER BY customers DESC""")
    rfm_scores = _rows("""
        SELECT rfm_total_score AS score, count(*) AS customers, avg(clv) AS avg_clv
        FROM enriched WHERE rfm_total_score IS NOT NULL GROUP BY 1 ORDER BY 1""")
    rfm_segments = _rows("""
        SELECT rfm_segment AS segment, count(*) AS customers,
               count(*) * 1.0 / sum(count(*)) OVER () AS share, avg(clv) AS avg_clv,
               avg(churn_prob) AS avg_churn_prob, avg(rfm_total_score) AS avg_rfm_score
        FROM enriched GROUP BY 1 ORDER BY customers DESC""")
    rf_matrix = _rows("""
        SELECT r_score, f_score, count(*) AS customers
        FROM enriched WHERE r_score IS NOT NULL GROUP BY ALL ORDER BY r_score, f_score""")
    lifecycle_tier = _rows("""
        SELECT lifecycle_status AS segment, clv_tier AS tier, count(*) AS customers
        FROM enriched GROUP BY ALL ORDER BY 1, 2""")
    top_codes = _rows("""
        SELECT rfm_code, count(*) AS customers, avg(clv) AS avg_clv
        FROM enriched WHERE rfm_code IS NOT NULL GROUP BY 1 ORDER BY customers DESC LIMIT 10""")
    return _ok({"available": True, "observation_cutoff": _cutoff(), "lifecycle": lifecycle,
                "rfm_scores": rfm_scores, "rfm_segments": rfm_segments, "rf_matrix": rf_matrix,
                "lifecycle_by_tier": lifecycle_tier, "top_rfm_codes": top_codes},
               "Segmentation from lifecycle_segments and rfm_scores.")


def get_churn() -> dict[str, Any]:
    if not available():
        return _missing()
    bands = _rows("""
        SELECT churn_risk_band AS band, count(*) AS customers, sum(clv_at_risk) AS clv_at_risk,
               avg(churn_prob) AS avg_churn_prob
        FROM enriched WHERE churn_risk_band IS NOT NULL GROUP BY 1""")
    from services.model_bands import LABEL_ID, order_high_to_low, rule_text

    order = {name: i for i, name in enumerate(order_high_to_low())}
    bands.sort(key=lambda r: order.get(r["band"], 9))
    for b in bands:
        b["label_id"] = LABEL_ID.get(b["band"], b["band"])
    not_scored = _rows("""SELECT count(*) AS n FROM enriched WHERE churn_prob IS NULL""")[0]["n"]
    by_lifecycle = _rows("""
        SELECT lifecycle_status AS segment, count(*) AS customers,
               avg(churn_prob) AS avg_churn_prob,
               count(*) FILTER (WHERE churn_pred = 1) AS predicted_churn,
               sum(clv_at_risk) AS clv_at_risk
        FROM enriched GROUP BY 1 ORDER BY avg_churn_prob DESC NULLS LAST""")
    by_tier = _rows("""
        SELECT clv_tier AS tier, count(*) FILTER (WHERE churn_pred = 1) AS predicted_churn,
               avg(churn_prob) AS avg_churn_prob, sum(clv_at_risk) AS clv_at_risk
        FROM enriched GROUP BY 1 ORDER BY clv_at_risk DESC NULLS LAST""")
    actions = _rows("""
        SELECT coalesce(nba_action, 'Tidak ada keputusan') AS action, count(*) AS customers
        FROM enriched WHERE churn_risk_band = 'VERY_HIGH' GROUP BY 1 ORDER BY customers DESC""")
    return _ok({"available": True, "observation_cutoff": _cutoff(),
                "classification": _churn_classification(),
                "band_rule": f"{rule_text()} · band dari churn_model.json (sama dengan NBA, Customer 360 dan AI Governance) · "
                             f"skor model {_active_churn_model()} dengan fitur per tanggal cutoff {_cutoff()}",
                "not_scored": not_scored,
                "bands": bands, "by_lifecycle": by_lifecycle, "by_tier": by_tier,
                "high_risk_actions": actions},
               "Churn risk from stored churn predictions and team CLV.")


def _active_churn_model() -> str:
    try:
        from services.governance_service import current_churn_model_id
        return current_churn_model_id()
    except Exception:
        return "churn"


CHURN_THRESHOLD = 0.5  # same cut as load_to_duckdb CHURN_PRED_CUTOFF and churn.py THRESHOLD (= band HIGH)


def _churn_classification() -> dict[str, Any]:
    """Binary reading of the churn score: score >= 0.5 -> predicted churn (1), else not (0).

    Counts come from the scored customers; accuracy/precision/recall/F1 and the confusion
    matrix come from churn.py's test snapshot (model_reports), when the pipeline has written them."""
    counts = _rows("""
        SELECT count(*) FILTER (WHERE churn_risk_band IN ('HIGH', 'VERY_HIGH')) AS predicted_churn,
               count(*) FILTER (WHERE churn_risk_band IN ('LOW', 'MEDIUM')) AS predicted_not_churn
        FROM enriched WHERE churn_prob IS NOT NULL""")[0]
    # Counted on the stored band (cut at 0.5 on the unrounded score), so it matches the band cards.
    test = auc = None
    try:
        row = query_rows("SELECT content_json FROM model_reports WHERE report_file = 'churn_model_report.json'")
        if row:
            report = json.loads(row[0]["content_json"])
            metrics = report.get("metrics_test") or {}
            auc = (metrics.get("logistic_regression") or {}).get("roc_auc")
            test = metrics.get("classification_threshold")
    except Exception:  # older hasil.duckdb without model_reports
        pass
    return {"threshold": CHURN_THRESHOLD, **counts, "roc_auc": auc, "test": test,
            "rule": "Skor churn >= 0,5 = diprediksi CHURN (1); di bawahnya = TIDAK CHURN (0). "
                    "Sama dengan batas band: HIGH dan VERY_HIGH = diprediksi churn."}


def get_clv() -> dict[str, Any]:
    if not available():
        return _missing()
    tiers = _rows("""
        SELECT clv_tier AS tier, count(*) AS customers, sum(clv) AS total_clv, avg(clv) AS avg_clv,
               min(clv) AS min_clv, max(clv) AS max_clv, avg(aov) AS avg_aov,
               avg(transactions) AS avg_transactions
        FROM enriched GROUP BY 1 ORDER BY avg_clv DESC NULLS LAST""")
    by_lifecycle = _rows("""
        SELECT lifecycle_status AS segment, count(*) AS customers, avg(clv) AS avg_clv,
               sum(clv) AS total_clv
        FROM enriched GROUP BY 1 ORDER BY total_clv DESC NULLS LAST""")
    totals = _rows("SELECT sum(clv) AS total_clv, avg(clv) AS avg_clv, median(clv) AS median_clv FROM enriched")[0]
    insufficient = _rows("SELECT count(*) AS n FROM enriched WHERE coalesce(transactions, 0) < 2")[0]["n"]
    return _ok({"available": True, "observation_cutoff": _cutoff(), "totals": totals,
                "tiers": tiers, "by_lifecycle": by_lifecycle,
                "insufficient_history": {"customers": insufficient, "rule": "Kurang dari 2 transaksi = "
                                         "INSUFFICIENT_HISTORY; tidak boleh dipakai untuk penargetan berbasis tier nilai"},
                "value_statement": ("CLV dinyatakan sebagai PENDAPATAN historis dari output tim, bukan laba atau margin. "
                                    "Horizon: riwayat transaksi sampai tanggal cutoff; tidak memproyeksikan ke depan."),
                "tier_rule": "Kuartil CLV (rule.docx): Bronze Q1, Silver Q2, Gold Q3, Platinum Q4"},
               "CLV tiers from clv_scores.")


def get_membership() -> dict[str, Any]:
    if not available():
        return _missing()
    validity = _rows("""
        SELECT membership_validity AS status, count(*) AS customers, avg(clv) AS avg_clv
        FROM enriched GROUP BY 1 ORDER BY customers DESC""")
    by_tier = _rows("""
        SELECT membership_tier AS tier,
               count(*) FILTER (WHERE membership_validity = 'Aktif') AS aktif,
               count(*) FILTER (WHERE membership_validity = 'Hampir habis') AS hampir_habis,
               count(*) FILTER (WHERE membership_validity = 'Kedaluwarsa') AS kedaluwarsa
        FROM enriched GROUP BY 1 ORDER BY 1""")
    renewal = _rows(f"""
        SELECT count(*) AS candidates, sum(clv) AS candidate_clv,
               avg(propensity_repeat_buy) AS avg_repeat_buy
        FROM enriched
        WHERE membership_validity = 'Hampir habis'
           OR (membership_validity = 'Kedaluwarsa' AND membership_days_left >= -30)""")[0]
    expiry_days = _rows(f"""
        SELECT membership_days_left AS days_left, count(*) AS customers
        FROM enriched WHERE membership_days_left BETWEEN -30 AND {MEMBERSHIP_DAYS}
        GROUP BY 1 ORDER BY 1""")
    return _ok({"available": True, "observation_cutoff": _cutoff(),
                "rule": f"Rolling validity (rule.docx): berlaku {MEMBERSHIP_DAYS} hari setelah transaksi selesai terakhir; hampir habis = sisa ≤ {EXPIRING_DAYS} hari.",
                "validity": validity, "by_tier": by_tier, "renewal": renewal,
                "expiry_days": expiry_days},
               "Membership validity from rule.docx rolling validity.")


def renewal_where() -> str:
    return ("(membership_validity = 'Hampir habis' OR "
            "(membership_validity = 'Kedaluwarsa' AND membership_days_left >= -30))")


def get_complaints() -> dict[str, Any]:
    by_status = query_rows("SELECT status, count(*) AS tickets FROM complaints GROUP BY 1 ORDER BY 2 DESC")
    by_category = query_rows("""
        SELECT category, count(*) AS tickets,
               count(*) FILTER (WHERE status = 'In Progress') AS open_tickets,
               avg(date_diff('day', opened_date, resolved_date)) AS avg_resolution_days
        FROM complaints GROUP BY 1 ORDER BY tickets DESC""")
    by_priority = query_rows("""
        SELECT priority, count(*) AS tickets, count(*) FILTER (WHERE status = 'In Progress') AS open_tickets
        FROM complaints GROUP BY 1 ORDER BY tickets DESC""")
    monthly = query_rows("""
        SELECT strftime(opened_date, '%Y-%m') AS month, count(*) AS opened,
               count(*) FILTER (WHERE status = 'Resolved') AS resolved
        FROM complaints GROUP BY 1 ORDER BY 1""")
    kpi = query_rows("""
        SELECT count(*) AS tickets, count(*) FILTER (WHERE status = 'In Progress') AS open_tickets,
               avg(date_diff('day', opened_date, resolved_date)) AS avg_resolution_days,
               count(DISTINCT customer_id) FILTER (WHERE status = 'In Progress') AS customers_blocked
        FROM complaints""")[0]
    return _ok({"available": True, "kpi": kpi, "by_status": by_status, "by_category": by_category,
                "by_priority": by_priority, "monthly": monthly},
               "Complaint records; customers with open complaints are blocked from commercial actions.")


def get_open_complaints(*, priority: str | None, category: str | None, limit: int, offset: int) -> dict[str, Any]:
    predicates, params = ["c.status = 'In Progress'"], []
    if priority:
        predicates.append("c.priority = ?"); params.append(priority)
    if category:
        predicates.append("c.category = ?"); params.append(category)
    where = " WHERE " + " AND ".join(predicates)
    total = query_rows(f"SELECT count(*) AS n FROM complaints c {where}", params)[0]["n"]
    items = query_rows(f"""
        SELECT c.ticket_id, c.customer_id, cu.full_name AS customer_name, c.category, c.priority,
               CAST(c.opened_date AS VARCHAR) AS opened_date,
               date_diff('day', c.opened_date, (SELECT max(transaction_date) FROM transactions)) AS days_open,
               m.golden_customer_id, l.lifecycle_status, k.tier AS clv_tier
        FROM complaints c
        LEFT JOIN crm_customers cu ON cu.customer_id = c.customer_id
        LEFT JOIN golden_customer_map m ON m.crm_customer_id = c.customer_id
        LEFT JOIN lifecycle_segments l ON l.golden_customer_id = m.golden_customer_id
        LEFT JOIN clv_scores k ON k.golden_customer_id = m.golden_customer_id
        {where}
        ORDER BY CASE c.priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END, c.opened_date
        LIMIT ? OFFSET ?""", [*params, limit, offset])
    return {"items": items, "total": int(total), "limit": limit, "offset": offset}


# ------------------------------------------------------------------ forecast

def get_revenue_forecast(horizon: int = 3) -> dict[str, Any]:
    """Baseline forecast: least-squares linear trend on monthly completed revenue.

    The last month is excluded from fitting when it is incomplete. Accuracy is
    checked by refitting without the last 3 complete months (holdout MAPE)."""
    monthly = query_rows("""
        SELECT CAST(date_trunc('month', transaction_date) AS DATE) AS month,
               sum(final_amount) AS revenue, count(DISTINCT transaction_id) AS transactions,
               max(transaction_date) AS last_day
        FROM transactions WHERE status = 'Completed' GROUP BY 1 ORDER BY 1""")
    if len(monthly) < 6:
        return {"success": True, "data": {"available": False}, "message": "Not enough history.", "status": "PARTIAL"}
    last = monthly[-1]
    month_end = (last["month"].replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    incomplete = last["last_day"] < month_end - timedelta(days=1)
    history = monthly[:-1] if incomplete else monthly

    def fit(points: list[float]) -> tuple[float, float]:
        n = len(points)
        xs = list(range(n))
        mx, my = sum(xs) / n, sum(points) / n
        sxx = sum((x - mx) ** 2 for x in xs)
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, points)) / sxx if sxx else 0.0
        return my - slope * mx, slope

    values = [float(m["revenue"]) for m in history]
    a, b = fit(values)
    train = values[:-3]
    ta, tb = fit(train)
    holdout = [(values[len(train) + i], ta + tb * (len(train) + i)) for i in range(3)]
    mape = sum(abs(actual - pred) / actual for actual, pred in holdout if actual) / len(holdout)
    residuals = [y - (a + b * i) for i, y in enumerate(values)]
    sd = (sum(r * r for r in residuals) / max(1, len(residuals) - 2)) ** 0.5

    series = []
    for i, m in enumerate(monthly):
        in_fit = i < len(history)
        series.append({"month": m["month"].strftime("%Y-%m"), "actual": float(m["revenue"]),
                       "trend": a + b * i if in_fit else None, "forecast": None,
                       "lower": None, "upper": None, "partial_month": not in_fit})
    start = history[-1]["month"]
    for h in range(1, horizon + 1):
        x = len(history) - 1 + h
        month = start
        for _ in range(h):
            month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
        value = a + b * x
        series.append({"month": month.strftime("%Y-%m"), "actual": None, "trend": None,
                       "forecast": value, "lower": value - 1.96 * sd, "upper": value + 1.96 * sd,
                       "partial_month": False})
    return _ok({"available": True, "method": "Tren linear (least squares) pada revenue bulanan transaksi Completed",
                "fitted_months": len(history), "monthly_growth": b,
                "holdout_mape": mape, "holdout_months": [history[len(train) + i]["month"].strftime("%Y-%m") for i in range(3)],
                "excluded_partial_month": last["month"].strftime("%Y-%m") if incomplete else None,
                "series": series,
                "next_quarter_total": sum(p["forecast"] for p in series if p["forecast"] is not None)},
               "Baseline revenue forecast.")


# ------------------------------------------------------------------ attribution

ATTRIBUTION_WINDOW_DAYS = 7


def campaign_attribution(start_date: date | None, end_date: date | None) -> dict[str, Any]:
    """Last-touch attribution: a converted exposure is credited with the
    customer's first completed transaction within 7 days after exposure."""
    predicates, params = ["TRUE"], []
    if start_date:
        predicates.append("h.exposure_date >= ?"); params.append(start_date)
    if end_date:
        predicates.append("h.exposure_date <= ?"); params.append(end_date)
    where = " AND ".join(predicates)
    rows = query_rows(f"""
        WITH exposures AS (
            SELECT row_number() OVER () AS exposure_id, h.*
            FROM campaign_history h WHERE h.converted IS TRUE AND {where}
        ),
        matched AS (
            SELECT e.exposure_id, e.campaign_name, e.customer_id, t.transaction_id, t.final_amount,
                   row_number() OVER (PARTITION BY e.exposure_id ORDER BY t.transaction_date, t.transaction_id) AS rn
            FROM exposures e
            JOIN transactions t ON t.customer_id = e.customer_id AND t.status = 'Completed'
             AND t.transaction_date BETWEEN e.exposure_date AND e.exposure_date + INTERVAL {ATTRIBUTION_WINDOW_DAYS} DAY
        ),
        credited AS (
            SELECT * FROM matched WHERE rn = 1
            QUALIFY row_number() OVER (PARTITION BY transaction_id ORDER BY exposure_id DESC) = 1
        )
        SELECT campaign_name, count(DISTINCT transaction_id) AS attributed_transactions,
               count(DISTINCT customer_id) AS attributed_customers, sum(final_amount) AS attributed_revenue
        FROM credited GROUP BY 1 ORDER BY attributed_revenue DESC
    """, params)
    total_revenue = sum(float(r["attributed_revenue"] or 0) for r in rows)
    customers = query_rows(f"""
        WITH e AS (SELECT * FROM campaign_history h WHERE h.converted IS TRUE AND {where})
        SELECT count(DISTINCT e.customer_id) AS n FROM e
        JOIN transactions t ON t.customer_id = e.customer_id AND t.status = 'Completed'
         AND t.transaction_date BETWEEN e.exposure_date AND e.exposure_date + INTERVAL {ATTRIBUTION_WINDOW_DAYS} DAY
    """, params)[0]["n"]
    extra = query_rows(f"""
        WITH e AS (SELECT * FROM campaign_history h WHERE {where}),
        span AS (SELECT min(exposure_date) AS lo, max(exposure_date) + INTERVAL {ATTRIBUTION_WINDOW_DAYS} DAY AS hi FROM e),
        cand AS (
            SELECT t.transaction_id, count(DISTINCT e.campaign_name) AS campaigns
            FROM transactions t JOIN e ON t.customer_id = e.customer_id AND e.converted IS TRUE
             AND t.transaction_date BETWEEN e.exposure_date AND e.exposure_date + INTERVAL {ATTRIBUTION_WINDOW_DAYS} DAY
            WHERE t.status = 'Completed' GROUP BY 1
        ),
        exposed AS (
            SELECT DISTINCT t.transaction_id FROM transactions t JOIN e ON t.customer_id = e.customer_id
             AND t.transaction_date BETWEEN e.exposure_date AND e.exposure_date + INTERVAL {ATTRIBUTION_WINDOW_DAYS} DAY
        )
        SELECT (SELECT count(*) FROM cand WHERE campaigns > 1) AS conflicts,
               (SELECT count(*) FROM transactions t, span WHERE t.status = 'Completed'
                  AND t.transaction_date BETWEEN span.lo AND span.hi
                  AND t.transaction_id NOT IN (SELECT transaction_id FROM exposed)) AS organic_transactions,
               (SELECT sum(final_amount) FROM transactions t, span WHERE t.status = 'Completed'
                  AND t.transaction_date BETWEEN span.lo AND span.hi
                  AND t.transaction_id NOT IN (SELECT transaction_id FROM exposed)) AS organic_revenue
    """, params)[0]
    try:
        from workflow_store import connection as wf_connection

        with wf_connection() as conn:
            adjustment = float(conn.execute("SELECT coalesce(sum(adjustment_amount), 0) FROM revenue_adjustments")
                               .fetchone()[0])
    except Exception:  # noqa: BLE001 - attribution still works without the workflow store
        adjustment = 0.0
    return {
        "campaigns": rows,
        "attribution_conflicts": int(extra["conflicts"] or 0),
        "organic_transactions": int(extra["organic_transactions"] or 0),
        "organic_revenue": float(extra["organic_revenue"] or 0),
        "revenue_gross": total_revenue,
        "revenue_adjustment_recorded": adjustment,
        "limitation": ("Atribusi adalah konvensi pelaporan, bukan klaim sebab-akibat. Bila dua kampanye memenuhi "
                       "syarat, exposure terakhir yang menang dan konflik dicatat. Dampak kampanye hanya boleh "
                       "dibaca dari hasil inkremental terhadap grup kontrol."),
        "attributed_revenue": total_revenue,
        "attributed_transactions": sum(int(r["attributed_transactions"]) for r in rows),
        "attributed_customers": int(customers),
        "average_revenue_per_campaign": total_revenue / len(rows) if rows else None,
        "method": f"Last-touch: exposure dengan converted = TRUE mendapat kredit transaksi Completed pertama pelanggan dalam {ATTRIBUTION_WINDOW_DAYS} hari setelah exposure.",
    }


def customer_snapshot(customer_id: str) -> dict[str, Any] | None:
    """Enriched row for one customer (lifecycle, CLV tier, membership validity, NBA)."""
    if not available():
        return None
    cte = base_cte().replace("/*one-row-per-golden*/ coalesce(ro.is_primary, TRUE)", "TRUE").replace(
        "FROM golden_customer_map m\n",
        "FROM (SELECT * FROM golden_customer_map WHERE crm_customer_id = ?) m\n",
        1,
    )
    rows = query_rows(cte + f"SELECT {CUSTOMER_COLUMNS}, consent_sms, consent_push, rfm_code, r_score, f_score, m_score FROM enriched", [customer_id])
    return rows[0] if rows else None
