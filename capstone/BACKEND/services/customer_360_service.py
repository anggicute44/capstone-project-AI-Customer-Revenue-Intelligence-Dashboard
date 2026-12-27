"""Read-only customer directory and Customer 360 queries."""

import json
import re
from typing import Any

from fastapi import HTTPException

from golden_ids import get_golden_customer_record
from database import (
    add_date_filter,
    append_pagination,
    load_query_section,
    query_rows,
)
from services.identity_resolution_service import add_golden_identity_fields
from services.common import DateRange, response, unavailable_metric
from services import nba_decisions_service


_DIRECTORY_FILTERS = {
    "membership_tier": "membership_tier",
    "membership_status": "membership_status",
    "branch_id": "last_transaction_branch_id",
    "churn_pred": "churn_pred",
    "rfm_score": "descriptive_rfm_score",
    "churn_risk_band": "churn_risk_band",
    "lifecycle_stage": "lifecycle_stage",
    "rfm_segment": "rfm_segment",
    "nba_action": "nba_action",
    "reco_type": "reco_type",
}
_DIRECTORY_SORTS = {
    "customer_name": "customer_name",
    "customer_since": "customer_since",
    "historical_spending": "historical_spending",
    "last_transaction_date": "last_transaction_date",
    "stored_clv": "stored_clv",
    "churn_prob": "churn_prob",
    "membership_tier": "membership_tier",
}


def _section(name: str) -> str:
    return load_query_section("customer_360.sql", f"KPI: {name}")


def _api_section(name: str) -> str:
    return load_query_section("customer_360.sql", f"API query: {name}")


def _ensure_customer(customer_id: str) -> None:
    rows = query_rows(
        "SELECT customer_id FROM crm_customers WHERE customer_id = ?",
        [customer_id],
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Customer not found.")


def _customer_id_for_golden_id(golden_customer_id: str) -> str:
    golden_record = get_golden_customer_record(golden_customer_id)
    if golden_record is None:
        raise HTTPException(status_code=404, detail="Customer not found.")
    customer_id = golden_record["customer_id"]
    _ensure_customer(customer_id)
    identity = add_golden_identity_fields([{"customer_id": customer_id}])[0]
    if identity["golden_customer_id"] != golden_customer_id:
        raise RuntimeError("Golden Customer ID mapping is inconsistent.")
    return customer_id


_CUSTOMER_FILTER = re.compile(r"\b((?:[A-Za-z_]+\.)?customer_id) = \?")


def _for_ids(sql: str) -> str:
    """Rewrite `customer_id = ?` to match a list of CRM IDs (pass the list as that parameter)."""
    return _CUSTOMER_FILTER.sub(r"list_contains(?::VARCHAR[], \1)", sql)


def _customer_ids_for_golden_id(golden_customer_id: str) -> list[str]:
    """All CRM customers behind one Golden ID: pipeline links plus manual review decisions.

    Customer 360 is keyed by Golden ID (FR-C360-001), so transactions, spending,
    complaints and interactions are summed over every linked CRM ID."""
    from golden_ids import crm_customers_for_golden_id

    primary = _customer_id_for_golden_id(golden_customer_id)
    ids = crm_customers_for_golden_id(golden_customer_id)
    return [primary] + [i for i in ids if i != primary]


def _linked_ids_for_customer(customer_id: str) -> list[str]:
    """The given CRM customer plus every other CRM customer sharing its Golden ID."""
    from golden_ids import crm_customers_for_golden_id

    golden = add_golden_identity_fields([{"customer_id": customer_id}])[0].get("golden_customer_id")
    ids = crm_customers_for_golden_id(golden) if golden else []
    return [customer_id] + [i for i in ids if i != customer_id]


def _require_customer(customer_id: str) -> dict[str, Any]:
    _ensure_customer(customer_id)
    return query_rows(_section("Customer profile summary"), [customer_id])[0]


def get_overview(date_range: DateRange) -> dict[str, Any]:
    summary = query_rows(_section("Customer overview summary"))[0]
    registration_query = _section("Customer new registration count")
    registration_query, parameters = add_date_filter(
        registration_query,
        column="crm_customers.registration_date",
        anchor="WHERE TRUE",
        start_date=date_range.start_date,
        end_date=date_range.end_date,
    )
    registrations = query_rows(registration_query, parameters)[0]
    membership = query_rows(_section("Customer membership distribution"))
    churn = query_rows(_section("Customer churn class distribution"))
    return response(
        {
            "summary": summary,
            "new_customers_in_period": registrations["new_customers_in_period"],
            "membership_distribution": membership,
            "stored_churn_class_distribution": churn,
            **_overview_team_metrics(),
        },
        "Customer totals, stored model outputs, membership attributes, and registration counts are sourced from DuckDB.",
        status="PARTIAL",
    )


def get_directory(
    *,
    search: str | None,
    membership_tier: str | None,
    membership_status: str | None,
    branch_id: str | None,
    churn_pred: int | None,
    rfm_score: int | None,
    sort_by: str,
    sort_order: str,
    limit: int,
    offset: int,
    identity_status: str | None = None,
    churn_risk_band: str | None = None,
    lifecycle_stage: str | None = None,
    rfm_segment: str | None = None,
    nba_action: str | None = None,
    reco_type: str | None = None,
) -> dict[str, Any]:
    from services.model_bands import band_of, band_sql, order_high_to_low
    from services.recommendation_sql import reco_source

    # Same labels as every CRM page: churn band from churn_model.json, lifecycle and RFM
    # segment from the pipeline tables (lifecycle_rules.json, rfm_rules.json).
    base_query = f"""
        SELECT d.*, coalesce(cpb.band, {band_sql('d.churn_prob')}) AS churn_risk_band,
               coalesce(l.lifecycle_status, 'Belum diklasifikasi') AS lifecycle_stage,
               coalesce(r.rfm_segment, CASE rs.rfm_status
                   WHEN 'NOT_SCORED_NEW' THEN 'Belum dinilai: pelanggan baru'
                   WHEN 'NOT_SCORED_NO_TRX_12M' THEN 'Belum dinilai: tidak belanja 12 bulan'
                   ELSE 'Belum dinilai: belum bertransaksi' END) AS rfm_segment,
               concat_ws('-', r.r_score, r.f_score, r.m_score) AS rfm_code,
               nb.nba_action, rc.reco_type, rc.recommended_product, rc.recommended_category,
               rc.reco_basis_product, rc.favorite_product
        FROM ({_section("Customer directory").rstrip().rstrip(";")}) d
        LEFT JOIN churn_predictions cpb ON cpb.customer_id = d.customer_id
        LEFT JOIN golden_customer_map gm ON gm.crm_customer_id = d.customer_id
        LEFT JOIN lifecycle_segments l ON l.golden_customer_id = gm.golden_customer_id
        LEFT JOIN rfm_scores r ON r.golden_customer_id = gm.golden_customer_id
        LEFT JOIN (SELECT golden_customer_id, min(rfm_status) AS rfm_status FROM rfm_results
                   GROUP BY golden_customer_id) rs ON rs.golden_customer_id = gm.golden_customer_id
        LEFT JOIN (SELECT customer_id, any_value(selected_action_id) AS nba_action FROM nba_decisions
                   GROUP BY customer_id) nb ON nb.customer_id = d.customer_id
        LEFT JOIN {reco_source()} rc ON rc.customer_id = d.customer_id"""
    filters: list[str] = []
    parameters: list[Any] = []
    if identity_status:
        from golden_ids import pending_customer_ids
        from workflow_store import manual_identity_resolutions

        ids = pending_customer_ids() if identity_status == "PENDING_REVIEW" else list(manual_identity_resolutions())
        filters.append("list_contains(?, customer_id)")
        parameters.append(ids)
    if search:
        filters.append(
            "(lower(customer_id) LIKE ? OR lower(customer_name) LIKE ?)"
        )
        search_pattern = f"%{search.casefold()}%"
        parameters.extend([search_pattern, search_pattern])
    for key, column in _DIRECTORY_FILTERS.items():
        value = {
            "membership_tier": membership_tier,
            "membership_status": membership_status,
            "branch_id": branch_id,
            "churn_pred": churn_pred,
            "rfm_score": rfm_score,
            "churn_risk_band": churn_risk_band,
            "lifecycle_stage": lifecycle_stage,
            "rfm_segment": rfm_segment,
            "nba_action": nba_action,
            "reco_type": reco_type,
        }[key]
        if value is not None:
            filters.append(f"{column} = ?")
            parameters.append(value)
    where_sql = f" WHERE {' AND '.join(filters)}" if filters else ""
    filtered_query = f"SELECT * FROM ({base_query}) AS directory{where_sql}"
    total = query_rows(
        f"SELECT count(*) AS total FROM ({base_query}) AS directory{where_sql}",
        parameters,
    )[0]["total"]
    column = _DIRECTORY_SORTS[sort_by]
    direction = "ASC" if sort_order == "asc" else "DESC"
    page_query, page_parameters = append_pagination(
        f"{filtered_query} ORDER BY {column} {direction} NULLS LAST, customer_id",
        limit=limit,
        offset=offset,
    )
    items = query_rows(page_query, [*parameters, *page_parameters])
    add_golden_identity_fields(items)
    try:
        from services import rescore_service

        rescored = rescore_service.latest(sorted({i["golden_customer_id"] for i in items
                                                  if i.get("golden_customer_id")}))
    except Exception:
        rescored = {}
    for item in items:
        r = rescored.get(item.get("golden_customer_id"))
        if r is not None:
            score = r["churn"]["score"]
            from services.insights_service import legacy_view

            view = legacy_view(r)
            item.update({"stored_clv": (r["clv"] or {}).get("clv_total"), "churn_prob": score,
                         "churn_pred": None if score is None else int(score >= 0.5), "rescored": True,
                         "churn_risk_band": band_of(score), "lifecycle_stage": view["lifecycle_status"],
                         "rfm_segment": view["rfm_segment"]})
    filter_options = {
        "membership_tiers": [
            row["membership_tier"]
            for row in query_rows(
                "SELECT DISTINCT membership_tier FROM crm_customers "
                "WHERE membership_tier IS NOT NULL ORDER BY membership_tier"
            )
        ],
        "membership_statuses": [
            row["membership_status"]
            for row in query_rows(
                "SELECT DISTINCT membership_status FROM crm_customers "
                "WHERE membership_status IS NOT NULL ORDER BY membership_status"
            )
        ],
        "branches": query_rows(
            "SELECT branch_id, branch_name FROM branches ORDER BY branch_name, branch_id"
        ),
        "churn_classes": [
            row["churn_pred"]
            for row in query_rows(
                "SELECT DISTINCT churn_pred FROM dataset_churn_predicted "
                "ORDER BY churn_pred"
            )
        ],
        "churn_risk_bands": order_high_to_low(),
        "lifecycle_stages": [r["s"] for r in query_rows(
            "SELECT DISTINCT lifecycle_status AS s FROM lifecycle_segments WHERE lifecycle_status IS NOT NULL ORDER BY 1")],
        "rfm_segments": [r["s"] for r in query_rows(
            "SELECT DISTINCT rfm_segment AS s FROM rfm_scores WHERE rfm_segment IS NOT NULL ORDER BY 1")]
        + ["Belum dinilai: pelanggan baru", "Belum dinilai: tidak belanja 12 bulan", "Belum dinilai: belum bertransaksi"],
        "nba_actions": [r["s"] for r in query_rows(
            "SELECT DISTINCT selected_action_id AS s FROM nba_decisions WHERE selected_action_id IS NOT NULL ORDER BY 1")],
        "reco_types": ["CROSS_SELL", "UPSELL", "BELI_ULANG"],
    }
    return response(
        {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "filter_options": filter_options,
            "definitions": {
                "churn_risk_band": "Band dari churn_model.json (sama dengan halaman Churn, NBA dan AI Governance).",
                "lifecycle_stage": "Stage dari lifecycle_rules.json (sama dengan halaman Customer Lifecycle).",
                "rfm_segment": "Segmen dari rfm_rules.json (sama dengan halaman Customer Segmentation).",
            },
        },
        "Customer directory with churn band, lifecycle stage and RFM segment from the pipeline outputs.",
    )


RFM_SEGMENT_RULE = ("FRD 6.5: Champions R>=4&F>=4; Loyal R>=3&F>=3; New R>=4&F=1; Potential Loyalist R>=4&F<=2; "
                    "At Risk R<=2&F>=3; Hibernating R<=2&F<=2; selain itu Needs Attention")


def _registry_versions() -> dict[str, dict[str, Any]]:
    """Active model per type from the AI Governance registry (the models in hasil.duckdb)."""
    try:
        from services.governance_service import list_models

        return {m["model_type"]: m for m in list_models()["data"]["items"] if m["status"] == "ACTIVE"}
    except Exception:
        return {}


def rfm_segment_name(r: int | None, f: int | None) -> str | None:
    if r is None or f is None:
        return None
    if r >= 4 and f >= 4:
        return "Champions"
    if r >= 3 and f >= 3:
        return "Loyal"
    if r >= 4 and f == 1:
        return "New"
    if r >= 4:
        return "Potential Loyalist"
    if r <= 2 and f >= 3:
        return "At Risk"
    if r <= 2:
        return "Hibernating"
    return "Needs Attention"


def _available_metric(name: str, value: Any, source: str) -> dict[str, Any]:
    return {"name": name, "available": True, "status": "AVAILABLE", "value": value,
            "reason": f"{value} ({source})", "source": source}


def _rescore_for(golden_customer_id: str) -> dict[str, Any] | None:
    from services import rescore_service

    try:
        return rescore_service.latest([golden_customer_id]).get(golden_customer_id)
    except Exception:  # an older workflow store or DB without model_artifacts
        return None


def _rescore_status(ids: list[str], rescore: dict[str, Any] | None) -> dict[str, Any]:
    from services import rescore_service

    if rescore is not None:
        return {"status": "RESCORED", "rescored_at": rescore["rescored_at"], "trigger": rescore["trigger"]}
    if len(ids) > 1:
        return {"status": "NOT_RESCORED", "can_rescore": rescore_service.artifacts_available(),
                "reason": "Golden ID ini menggabungkan beberapa ID CRM, tetapi belum diskor ulang."}
    return {"status": "PIPELINE", "reason": "Skor dari pipeline (satu ID CRM)."}


def _legacy(result: dict[str, Any]) -> dict[str, Any]:
    """Rescore labels in the vocabulary every page uses (e.g. ACTIVE + Loyal RFM -> 'Loyal Customers', BRONZE -> 'Bronze')."""
    from services.insights_service import legacy_view

    return legacy_view(result)

def _apply_rescore_to_detail(detail: dict[str, Any], r: dict[str, Any]) -> None:
    """Replace per-CRM-ID model outputs with the Golden ID rescore."""
    profile, f = detail["profile"], r.get("features") or {}
    churn, clv, rfm, life, nba = r["churn"], r["clv"] or {}, r["rfm"], r["lifecycle"], r["nba"]
    profile.update({
        "stored_clv": clv.get("clv_total"),
        "churn_prob": churn["score"],
        "churn_pred": None if churn["score"] is None else int(churn["score"] >= 0.5),
        "stored_recency": f.get("recency"), "stored_frequency": f.get("frequency"),
        "stored_monetary": f.get("monetary"),
    })
    snap = detail.get("snapshot")
    if snap is not None:
        snap.update({
            "lifecycle_status": _legacy(r)["lifecycle_status"], "clv_tier": _legacy(r)["clv_tier"],
            "clv": clv.get("clv_total"), "churn_prob": churn["score"], "churn_risk_band": churn["band"],
            "rfm_code": rfm.get("rfm_code"), "rfm_total_score": rfm.get("rfm_total"),
            "propensity_repeat_buy": r["retail_purchase"]["score"],
            "nba_action": nba["selected_action_id"], "nba_channel": nba.get("channel"),
            "nba_expected_value": nba.get("expected_value"),
        })
    intel = detail.get("intelligence") or {}
    src = "skor ulang Golden ID"
    intel["rfm_segments"] = _available_metric(
        "RFM Segments", f"RFM {rfm.get('rfm_code')} · {rfm.get('rfm_segment')}" if rfm.get("rfm_code")
        else rfm.get("rfm_segment"), src)
    intel["customer_lifecycle"] = _available_metric(
        "Customer Lifecycle", f"{_legacy(r)['lifecycle_status']} ({life['lifecycle_stage']})", src)
    action = nba["selected_action_id"]
    intel["recommended_action"] = _available_metric(
        "Recommended Action", f"Tidak ada aksi ({nba['no_action_reason']})" if action == "NO_ACTION"
        else f"{_legacy(r)['nba_action']} ({action}) via {_legacy(r)['nba_channel']}", src)


def get_customer_detail(customer_id: str) -> dict[str, Any]:
    customer = _require_customer(customer_id)
    add_golden_identity_fields([customer])
    from services.insights_service import customer_snapshot

    snapshot = customer_snapshot(customer_id)
    if snapshot is not None:
        action = snapshot["nba_action"]
        return response(
            {
                "profile": customer,
                "snapshot": snapshot,
                "intelligence": {
                    "rfm_segments": _available_metric(
                        "RFM Segments",
                        f"RFM {snapshot['rfm_code']} · {snapshot.get('rfm_segment') or 'Not Scored'}"
                        if snapshot.get("rfm_code") else (snapshot.get("rfm_segment") or "Not Scored"),
                        "rfm_rules.json"),
                    "customer_lifecycle": _available_metric(
                        "Customer Lifecycle", snapshot["lifecycle_status"], "lifecycle_segments.csv"),
                    "product_recommendation": _product_recommendation(customer_id),
                    "product_eligibility": _product_eligibility(customer_id),
                    "recommended_action": _available_metric(
                        "Recommended Action",
                        "Tidak ada aksi" if not action or action == "NO_ACTION"
                        else f"{action} via {snapshot['nba_channel']}",
                        "nba_decisions_v2"),
                },
            },
            "Customer profile with team lifecycle, RFM, CLV tier, membership validity and NBA action.",
        )
    return response(
        {
            "profile": customer,
            "intelligence": {
                "rfm_segments": unavailable_metric(
                    "RFM Segments",
                    "A descriptive RFM score is available, but validated business segment labels and cutoffs are not.",
                ),
                "customer_lifecycle": unavailable_metric(
                    "Customer Lifecycle",
                    "Lifecycle definitions, precedence, and time thresholds are unapproved.",
                ),
                "renewal_eligibility": unavailable_metric(
                    "Renewal Eligibility",
                    "No validated Renewal Engine rules or decision output exists.",
                ),
                "product_eligibility": unavailable_metric(
                    "Product Eligibility",
                    "No validated customer-product eligibility rules or output table exists.",
                ),
                "recommended_action": unavailable_metric(
                    "Recommended Action",
                    "No approved customer action engine or recommendation output exists.",
                ),
            },
        },
        "Non-contact customer profile and stored analytical outputs.",
        status="PARTIAL",
    )


_GOLDEN_ACTIVITY_SQL = """
WITH t AS (
    SELECT * FROM transactions
    WHERE list_contains(?::VARCHAR[], customer_id) AND status = 'Completed'
),
last_branch AS (
    SELECT t.branch_id, branches.branch_name
    FROM t LEFT JOIN branches USING (branch_id)
    ORDER BY t.transaction_date DESC, t.transaction_id DESC
    LIMIT 1
),
c AS (
    SELECT count(*) AS complaints, count(*) FILTER (WHERE status = 'In Progress') AS open_complaints
    FROM complaints WHERE list_contains(?::VARCHAR[], customer_id)
)
SELECT
    count(DISTINCT t.transaction_id) AS completed_transactions,
    sum(t.final_amount) AS historical_spending,
    avg(t.final_amount) AS average_transaction_value,
    max(t.transaction_date) AS last_transaction_date,
    (SELECT branch_id FROM last_branch) AS last_transaction_branch_id,
    (SELECT branch_name FROM last_branch) AS last_transaction_branch,
    sum(t.final_amount)::DOUBLE
        / NULLIF((SELECT sum(final_amount) FROM transactions WHERE status = 'Completed'), 0) AS revenue_contribution,
    (SELECT complaints FROM c) AS complaints,
    (SELECT open_complaints FROM c) AS open_complaints
FROM t
"""


def get_customer_profile_by_golden_id(
    golden_customer_id: str,
) -> dict[str, Any]:
    golden_record = get_golden_customer_record(golden_customer_id)
    if golden_record is None:
        raise HTTPException(status_code=404, detail="Customer profile not found.")

    customer_id = golden_record["customer_id"]
    detail = get_customer_detail(customer_id)["data"]
    profile = detail["profile"]
    if profile["golden_customer_id"] != golden_customer_id:
        raise RuntimeError("Golden Customer ID mapping is inconsistent.")

    # Customer 360 is keyed by Golden ID: sum activity over every linked CRM ID.
    from services import identity_frd_service

    ids = _customer_ids_for_golden_id(golden_customer_id)
    profile["linked_customer_ids"] = ids
    profile["primary_customer_id"] = customer_id
    profile["linked_sources"] = identity_frd_service.linked_sources(golden_customer_id, ids)
    profile.update(query_rows(_GOLDEN_ACTIVITY_SQL, [ids, ids])[0])
    rescore = _rescore_for(golden_customer_id)
    profile["rescore_status"] = _rescore_status(ids, rescore)
    if len(ids) > 1 and rescore is None:
        # Not rescored yet: model outputs still belong to the primary CRM ID.
        profile["model_scores_customer_id"] = customer_id
    if len(ids) > 1:
        if detail.get("snapshot"):
            consent = _consent_opt_out_wins(ids)
            detail["snapshot"] = {**detail["snapshot"],
                                  **{k: consent[k] for k in CONSENT_KEYS if k in detail["snapshot"]},
                                  "open_complaints": profile["open_complaints"]}

    identity_rows = [{"source_system": r["source_system"], "source_id": r["source_record_id"]}
                     for r in profile["linked_sources"]] or query_rows(
        "SELECT source_system, source_id FROM customer_identities "
        "WHERE list_contains(?::VARCHAR[], customer_id)",
        [ids],
    )
    identity_keys = {
        (row["source_system"], row["source_id"])
        for row in identity_rows
    }
    profile["linked_identities_count"] = len(identity_keys)
    profile["source_systems"] = sorted(
        {row["source_system"] for row in identity_rows}
    )
    profile["golden_customer_id_created_at"] = golden_record["created_at"]
    profile["canonical_customer_id"] = None
    profile["last_identity_resolution_date"] = None
    profile["customer_status"] = None
    profile["customer_type"] = None
    profile["last_updated"] = None
    profile["customer_segment"] = None
    profile["customer_lifecycle_stage"] = None
    profile["customer_value_tier"] = None
    profile["customer_acquisition_source"] = None
    profile["preferred_communication_channel"] = None
    profile["contactability_status"] = None
    profile["membership_id"] = None
    profile["last_renewal_date"] = None
    snapshot = detail.get("snapshot")
    if snapshot:
        channels = [name for name, key in (("WhatsApp", "consent_whatsapp"), ("Email", "consent_email"),
                                           ("SMS", "consent_sms"), ("Push", "consent_push")) if snapshot.get(key)]
        profile["canonical_customer_id"] = golden_customer_id
        profile["last_identity_resolution_date"] = golden_record.get("created_at")
        profile["customer_status"] = f"Membership {snapshot['membership_validity']}"
        profile["customer_segment"] = snapshot["lifecycle_status"]
        profile["customer_lifecycle_stage"] = snapshot["lifecycle_status"]
        profile["customer_value_tier"] = snapshot["clv_tier"]
        profile["preferred_communication_channel"] = (
            snapshot["nba_channel"] if snapshot["nba_channel"] not in (None, "No contact") else (channels[0] if channels else None)
        )
        profile["contactability_status"] = (
            ("Dapat dihubungi via " + ", ".join(channels)) if channels else "Tidak ada consent kanal"
        ) + (" · komplain terbuka" if snapshot["open_complaints"] else "")
        profile["last_renewal_date"] = snapshot["last_transaction_date"]
        profile["membership_valid_until"] = snapshot["membership_valid_until"]

    if rescore is not None:
        _apply_rescore_to_detail(detail, rescore)
        profile["customer_segment"] = rescore["rfm"].get("rfm_segment")
        profile["customer_lifecycle_stage"] = _legacy(rescore)["lifecycle_status"]
        profile["customer_value_tier"] = _legacy(rescore)["clv_tier"]
    detail["rescore"] = rescore
    from services.model_bands import band_of

    profile["churn_risk_band"] = band_of(profile.get("churn_prob"))
    if rescore is None:  # the band the pipeline stored (unrounded score)
        stored = query_rows("SELECT band FROM churn_predictions WHERE customer_id = ?", [customer_id]) \
            if query_rows("SELECT count(*) AS n FROM information_schema.tables "
                          "WHERE table_name = 'churn_predictions'")[0]["n"] else []
        if stored:
            profile["churn_risk_band"] = stored[0]["band"]

    locations = query_rows(
        _section("Customer profile location"),
        [customer_id],
    )
    profile["location"] = locations[0] if locations else None

    current_memberships = query_rows(
        """
        SELECT
            membership_tier,
            effective_date AS membership_start,
            end_date AS membership_end,
            is_current,
            change_reason
        FROM membership_history
        WHERE customer_id = ? AND is_current IS TRUE
        ORDER BY effective_date DESC NULLS LAST
        """,
        [customer_id],
    )
    profile["current_membership_record"] = (
        current_memberships[0] if len(current_memberships) == 1 else None
    )
    profile["current_membership_record_status"] = (
        "AVAILABLE"
        if len(current_memberships) == 1
        else "AMBIGUOUS"
        if len(current_memberships) > 1
        else "NOT_AVAILABLE"
    )

    return response(
        detail,
        "Profile fields are source-traceable. Identity remains provisional; unsupported attributes are not inferred.",
        status="PARTIAL",
    )


def get_customer_transactions(
    customer_id: str,
    *,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    _ensure_customer(customer_id)
    query = _section("Customer transactions").rstrip().rstrip(";")
    count = query_rows(
        f"SELECT count(*) AS total FROM ({query}) AS customer_transactions",
        [customer_id],
    )[0]["total"]
    query, pagination = append_pagination(
        query,
        limit=limit,
        offset=offset,
    )
    return response(
        {
            "items": query_rows(query, [customer_id, *pagination]),
            "total": count,
            "limit": limit,
            "offset": offset,
        },
        "Transaction headers and item counts for this customer.",
    )


def get_customer_transaction_items(
    customer_id: str,
    transaction_id: str,
) -> dict[str, Any]:
    _ensure_customer(customer_id)
    transaction = query_rows(
        "SELECT 1 AS found FROM transactions "
        "WHERE customer_id = ? AND transaction_id = ?",
        [customer_id, transaction_id],
    )
    if not transaction:
        raise HTTPException(
            status_code=404,
            detail="Transaction not found for this customer.",
        )
    items = query_rows(
        _section("Customer transaction items"),
        [customer_id, transaction_id],
    )
    return response(items, "Observed transaction line items with product/service mappings.")


def get_customer_transaction_history_summary(
    golden_customer_id: str,
) -> dict[str, Any]:
    customer_id = _customer_ids_for_golden_id(golden_customer_id)
    summary = query_rows(
        _for_ids(_api_section("Customer transaction history summary")),
        [customer_id],
    )[0]
    statuses = query_rows(
        _for_ids(_api_section("Customer transaction status options")),
        [customer_id],
    )
    branches = query_rows(
        _for_ids(_api_section("Customer transaction branch options")),
        [customer_id],
    )
    branch_frequency = query_rows(
        _for_ids(_api_section("Customer purchase branch frequency")),
        [customer_id],
    )
    product_distribution = query_rows(
        _for_ids(_api_section("Customer purchase behavior distribution")),
        [customer_id],
    )
    preferred_branch = None
    preferred_branch_status = "NOT_AVAILABLE"
    if branch_frequency:
        max_transactions = branch_frequency[0]["completed_transaction_count"]
        top_branches = [
            row for row in branch_frequency
            if row["completed_transaction_count"] == max_transactions
        ]
        if len(top_branches) == 1:
            preferred_branch = top_branches[0]
            preferred_branch_status = "AVAILABLE"
        else:
            preferred_branch_status = "AMBIGUOUS"
    return response(
        {
            "linked_customer_ids": customer_id,
            "golden_customer_id": golden_customer_id,
            "original_customer_id": customer_id[0],
            "summary": summary,
            "filter_options": {
                "statuses": [row["status"] for row in statuses],
                "branches": branches,
            },
            "purchase_behavior": {
                "preferred_branch": preferred_branch,
                "preferred_branch_status": preferred_branch_status,
                "branch_frequency": branch_frequency,
                "product_purchase_distribution": product_distribution,
            },
            "data_availability": {
                "payment_status": {
                    "available": False,
                    "reason": "The transactions source has payment_method but no payment_status column.",
                },
                "purchase_frequency": {
                    "available": True,
                    "definition": "Count of completed transaction headers; item-level frequency is reported separately.",
                },
            },
        },
        "Header-level spending uses transactions.final_amount for completed transactions. Item subtotals are separate measures.",
        status="PARTIAL",
    )


def get_customer_transaction_history(
    golden_customer_id: str,
    *,
    start_date: Any,
    end_date: Any,
    branch_id: str | None,
    transaction_status: str | None,
    search: str | None,
    sort_by: str,
    sort_order: str,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    customer_id = _customer_ids_for_golden_id(golden_customer_id)
    base_query = _for_ids(_api_section("Customer transaction history headers")).rstrip().rstrip(";")
    filters: list[str] = []
    parameters: list[Any] = [customer_id]
    if start_date is not None:
        filters.append("transaction_date >= CAST(? AS DATE)")
        parameters.append(start_date)
    if end_date is not None:
        filters.append("transaction_date <= CAST(? AS DATE)")
        parameters.append(end_date)
    if branch_id is not None:
        filters.append("branch_id = ?")
        parameters.append(branch_id)
    if transaction_status is not None:
        filters.append("status = ?")
        parameters.append(transaction_status)
    if search:
        filters.append("lower(transaction_id) LIKE ?")
        parameters.append(f"%{search.casefold()}%")
    if filters:
        base_query += "\n  AND " + "\n  AND ".join(filters)

    total = query_rows(
        f"SELECT count(*) AS total FROM ({base_query}) AS filtered_transactions",
        parameters,
    )[0]["total"]
    sort_columns = {
        "transaction_date": "transaction_date",
        "amount": "net_amount",
    }
    direction = "ASC" if sort_order == "asc" else "DESC"
    page_query = f"""
        WITH filtered_transactions AS (
            {base_query}
        ),
        page_transactions AS (
            SELECT *
            FROM filtered_transactions
            ORDER BY {sort_columns[sort_by]} {direction} NULLS LAST,
                     transaction_id {direction}
            LIMIT ? OFFSET ?
        ),
        item_summaries AS (
            SELECT
                transaction_items.transaction_id,
                string_agg(
                    DISTINCT upper(transaction_items.item_type) || ': '
                        || transaction_items.item_name,
                    ', ' ORDER BY upper(transaction_items.item_type) || ': '
                        || transaction_items.item_name
                ) AS product_service_summary,
                sum(transaction_items.quantity) AS total_quantity
            FROM transaction_items
            JOIN page_transactions USING (transaction_id)
            GROUP BY transaction_items.transaction_id
        )
        SELECT
            page_transactions.*,
            branches.branch_name,
            item_summaries.product_service_summary,
            item_summaries.total_quantity,
            NULL::VARCHAR AS payment_status
        FROM page_transactions
        LEFT JOIN branches USING (branch_id)
        LEFT JOIN item_summaries USING (transaction_id)
        ORDER BY {sort_columns[sort_by]} {direction} NULLS LAST,
                 page_transactions.transaction_id {direction}
    """
    items = query_rows(page_query, [*parameters, limit, offset])
    return response(
        {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "sort_by": sort_by,
            "sort_order": sort_order,
            "payment_status_available": False,
            "linked_customer_ids": customer_id,
        },
        "Transactions are filtered and paginated server-side; amounts use the transaction header.",
        status="PARTIAL",
    )


def get_customer_transaction_detail(
    golden_customer_id: str,
    transaction_id: str,
) -> dict[str, Any]:
    customer_id = _customer_ids_for_golden_id(golden_customer_id)
    headers = query_rows(
        _for_ids(_api_section("Customer transaction detail")),
        [customer_id, transaction_id],
    )
    if not headers:
        raise HTTPException(
            status_code=404,
            detail="Transaction not found for this customer.",
        )
    detail = headers[0]
    detail["golden_customer_id"] = golden_customer_id
    detail["payment_status"] = None
    items = query_rows(
        _api_section("Customer transaction detail items"),
        [transaction_id],
    )
    item_subtotal = (
        sum(item["item_subtotal"] for item in items)
        if items and all(item["item_subtotal"] is not None for item in items)
        else None
    )
    detail["items"] = items
    detail["item_line_subtotal"] = item_subtotal
    detail["item_subtotal_matches_header_net"] = (
        item_subtotal == detail["net_amount"]
        if item_subtotal is not None and detail["net_amount"] is not None
        else None
    )
    return response(
        detail,
        "Line items retain source rows. Their subtotal is not substituted for the transaction header net amount.",
        status="PARTIAL",
    )


def get_customer_purchase_history(
    golden_customer_id: str,
    *,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    customer_id = _customer_ids_for_golden_id(golden_customer_id)
    query = _for_ids(_api_section("Customer purchase history")).rstrip().rstrip(";")
    total = query_rows(
        f"SELECT count(*) AS total FROM ({query}) AS purchase_history",
        [customer_id],
    )[0]["total"]
    page_query, pagination = append_pagination(
        query
        + "\nORDER BY purchase_frequency DESC, total_item_subtotal DESC, "
        "product_service_name, item_type, item_code",
        limit=limit,
        offset=offset,
    )
    items = query_rows(page_query, [customer_id, *pagination])
    return response(
        {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "spending_basis": "transaction_items.subtotal",
        },
        "Completed product and service purchases grouped by source item; item subtotals are not header revenue.",
        status="PARTIAL",
    )


def get_customer_spending_trend(
    golden_customer_id: str,
    *,
    start_date: Any,
    end_date: Any,
) -> dict[str, Any]:
    customer_id = _customer_ids_for_golden_id(golden_customer_id)
    query = _for_ids(_api_section("Customer monthly spending trend")).rstrip().rstrip(";")
    query, parameters = add_date_filter(
        query,
        column="transaction_date",
        anchor="AND TRUE",
        start_date=start_date,
        end_date=end_date,
    )
    rows = query_rows(query, [customer_id, *parameters])
    return response(
        {
            "items": rows,
            "start_date": start_date,
            "end_date": end_date,
            "spending_basis": "transactions.final_amount for Completed transactions",
        },
        "Only months with source transactions are returned; growth is available only for adjacent observed months.",
        status="PARTIAL",
    )


def _team_scores(golden_customer_id: str) -> dict[str, Any] | None:
    present = {
        row["table_name"]
        for row in query_rows(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main' "
            "AND table_name IN ('propensity_scores', 'lifecycle_segments', 'rfm_scores', 'clv_scores')"
        )
    }
    if len(present) < 4:
        return None
    rows = query_rows(
        """
        SELECT l.lifecycle_status,
               r.rfm_code, r.r_score, r.f_score, r.m_score, r.rfm_total_score, r.rfm_segment,
               c.tier AS clv_tier, c.clv AS team_clv,
               p.propensity_repeat_buy, p.propensity_winback,
               p.propensity_high_value, p.propensity_version, p.as_of_date,
               p.propensity_service_booking, p.service_booking_band,
               p.propensity_retail_purchase, p.retail_purchase_band
        FROM (SELECT ? AS golden_customer_id) g
        LEFT JOIN lifecycle_segments l USING (golden_customer_id)
        LEFT JOIN rfm_scores r USING (golden_customer_id)
        LEFT JOIN clv_scores c USING (golden_customer_id)
        LEFT JOIN propensity_scores p USING (golden_customer_id)
        """,
        [golden_customer_id],
    )
    return rows[0] if rows else None


def _rescored_intelligence(r, rfm, segment, lifecycle, churn, clv, nba_decision):
    """Intelligence blocks from the Golden ID rescore, in the shapes the page already shows."""
    f, c, v, m, life, n = r.get("features") or {}, r["churn"], r["clv"] or {}, r["rfm"], r["lifecycle"], r["nba"]
    src = f"skor ulang Golden ID {r['rescored_at'][:19]} ({', '.join(r['crm_customer_ids'])})"
    rfm = {**rfm, "observation_cutoff": r["prediction_date"], "recency": f.get("recency"),
           "frequency": f.get("frequency"), "monetary": f.get("monetary"),
           "rfm_code": m.get("rfm_code"), "r_score": m.get("R"), "f_score": m.get("F"), "m_score": m.get("M"),
           "rfm_total_score": m.get("rfm_total"), "segment": m.get("rfm_segment"),
           "segment_status": "AVAILABLE", "team_source": src,
           "recency_quintile": m.get("R"), "frequency_quintile": m.get("F"), "monetary_quintile": m.get("M"),
           "descriptive_rfm_score": m.get("rfm_total")}
    lifecycle = {"status": "AVAILABLE", "stage": _legacy(r)["lifecycle_status"], "days_in_stage": None,
                 "change_date": None, "history": [], "source": src, "reason": life["stage_reason"]}
    segment = {**segment, "status": "AVAILABLE", "customer_segment": m.get("rfm_segment"),
               "segment_rule": "rfm_rules.json", "reason": "Segmen RFM dari skor ulang Golden ID."}
    churn = {**churn, "probability": c["score"],
             "stored_class": None if c["score"] is None else int(c["score"] >= 0.5),
             "risk_classification": c["band"], "prediction_date": r["prediction_date"],
             "valid_until": c.get("valid_until"), "model_version": c.get("model_version"),
             "model_status": "RESCORED", "explainability": "AVAILABLE" if c.get("reasons") else "MISSING",
             "reason_codes": c.get("reasons", []),
             "reason": c.get("not_scored_reason") or f"Diskor ulang dari riwayat gabungan ({src})."}
    clv = {**clv, "predicted_clv": v.get("clv_total"), "stored_clv": v.get("clv_total"),
           "historical_spending": v.get("historical_value", clv.get("historical_spending")),
           "forward_value": v.get("forward_value"), "customer_value_tier": _legacy(r)["clv_tier"],
           "team_clv": v.get("clv_total"), "tier_source": src, "calculation_date": r["prediction_date"],
           "model_version": v.get("method_version"),
           "reason": "CLV = nilai historis + nilai 12 bulan ke depan (clv_rules.json), dari riwayat gabungan."}
    propensity = {"status": "AVAILABLE" if r["retail_purchase"]["score"] is not None else "NOT_SCORED",
                  "model_status": "RESCORED",
                  "repeat_buy": r["retail_purchase"]["score"], "winback": None,
                  "service_booking": r["svc_booking"]["score"],
                  "retail_band": r["retail_purchase"]["band"], "service_band": r["svc_booking"]["band"],
                  "model_version": f"{r['model_versions']['retail_purchase_model']} / "
                                   f"{r['model_versions']['svc_booking_model']}",
                  "as_of_date": r["prediction_date"], "source": src,
                  "reason": r["retail_purchase"].get("not_scored_reason")
                  or "Peluang belanja produk & booking layanan 30 hari, diskor ulang."}
    nba_decision = {**nba_decision, "status": "RESCORED", "selected_action": n["selected_action_id"],
                    "reason_code": n["no_action_reason"] or n["selected_action_id"],
                    "reason_detail": n["rationale"], "reason": n["rationale"],
                    "expected_value": n.get("expected_value"), "recommended_channel": n.get("channel"),
                    "contact_frequency_30d": n.get("contacts_14d"),
                    "lifecycle_status": _legacy(r)["lifecycle_status"], "clv_tier": _legacy(r)["clv_tier"],
                    "decision_version": n["rule_version"], "as_of_date": r["prediction_date"],
                    "decision_timestamp": r["rescored_at"]}
    return rfm, segment, lifecycle, churn, clv, propensity, nba_decision


def get_customer_intelligence(
    golden_customer_id: str,
) -> dict[str, Any]:
    customer_id = _customer_id_for_golden_id(golden_customer_id)
    source = query_rows(
        _api_section("Customer intelligence source values"),
        [customer_id],
    )[0]
    consistency = query_rows(
        _api_section("Customer intelligence consistency"),
    )[0]

    rfm = {
        "observation_cutoff": source["observation_cutoff"],
        "recency": source["recency"],
        "frequency": source["frequency"],
        "monetary": source["monetary"],
        "recency_quintile": source["recency_quintile"],
        "frequency_quintile": source["frequency_quintile"],
        "monetary_quintile": source["monetary_quintile"],
        "descriptive_rfm_score": source["descriptive_rfm_score"],
        "source": "dataset_churn_features",
        "segment_status": "NEEDS BUSINESS DECISION",
        "segment_reason": "No validated RFM segment labels or thresholds are available.",
        "cutoff_status": "VERIFIED",
        "formula": (
            "Recency and frequency/monetary are compared to completed transactions "
            "at the source-wide latest transaction date."
        ),
    }
    segment = {
        "status": "NEEDS BUSINESS DECISION",
        "customer_segment": None,
        "segment_description": None,
        "assignment_date": None,
        "segment_rule": None,
        "model_version": None,
        "history_status": "MISSING",
        "reason": "No customer segment table, segment column, rule, version or history is available.",
    }
    lifecycle = {
        "status": "NEEDS BUSINESS DECISION",
        "stage": None,
        "days_in_stage": None,
        "change_date": None,
        "history": [],
        "reason": "No validated lifecycle-stage source, mapping, change date or history is available.",
    }
    churn = {
        "status": "VERIFIED COMPLETE",
        "probability": source["churn_prob"],
        "stored_class": source["churn_pred"],
        "risk_classification": None,
        "prediction_date": None,
        "model_version": None,
        "model_status": "UNVERIFIED",
        "explainability": "MISSING",
        "reason": (
            "The stored binary churn output is available and matches the companion "
            "churn feature table; no risk bands or model metadata are available."
        ),
    }
    clv = {
        "status": "VERIFIED COMPLETE",
        "historical_spending": source["historical_spending"],
        "predicted_clv": source["stored_clv"],
        "stored_clv": source["stored_clv"],
        "calculation_date": None,
        "model_version": None,
        "customer_value_tier": None,
        "source": "hasil_clv_per_pelanggan.CLV",
        "reason": (
            "Historical spending is transaction-header final_amount for completed "
            "transactions. Stored CLV is preserved as a distinct source output."
        ),
    }
    history = {
        "status": "MISSING",
        "items": [],
        "reason": (
            "No dated RFM, segment, lifecycle, churn or CLV history tables are available."
        ),
    }
    propensity = {
        "status": "NOT SCORED",
        "reason": "Pelanggan ini tidak diskor propensity: di luar populasi aktif model (belum pernah bertransaksi "
                  "atau terlalu lama tidak belanja).",
    }
    team = _team_scores(golden_customer_id)
    if team is not None:
        if team.get("rfm_code") is not None:
            rfm["rfm_code"] = team["rfm_code"]
            rfm["r_score"] = team["r_score"]
            rfm["f_score"] = team["f_score"]
            rfm["m_score"] = team["m_score"]
            rfm["rfm_total_score"] = team["rfm_total_score"]
            rfm["team_source"] = "rfm_scores.csv"
        if team.get("lifecycle_status") is not None:
            lifecycle = {
                "status": "AVAILABLE",
                "stage": team["lifecycle_status"],
                "days_in_stage": None,
                "change_date": None,
                "history": [],
                "source": "lifecycle_segments.csv",
                "reason": "Lifecycle stage from the team lifecycle segmentation output; no change history is supplied.",
            }
            segment = {
                **segment,
                "status": "AVAILABLE",
                "customer_segment": team["lifecycle_status"],
                "segment_rule": "Team lifecycle segmentation (lifecycle_segments.csv)",
                "reason": "Segment equals the team lifecycle segment.",
            }
        if team.get("clv_tier") is not None:
            clv["customer_value_tier"] = team["clv_tier"]
            clv["team_clv"] = team["team_clv"]
            clv["tier_source"] = "clv_scores.csv"
        if team.get("propensity_version") is not None:
            registry = _registry_versions()
            propensity = {
                "status": "AVAILABLE",
                "model_status": registry.get("PROPENSITY_RETAIL_PURCHASE", {}).get("status", "ACTIVE"),
                "repeat_buy": team["propensity_retail_purchase"] if team.get("propensity_retail_purchase") is not None
                else team["propensity_repeat_buy"],
                "retail_band": team.get("retail_purchase_band"),
                "service_booking": team.get("propensity_service_booking"),
                "service_band": team.get("service_booking_band"),
                "winback": None, "high_value": None,
                "model_version": " / ".join(v for v in (
                    registry.get("PROPENSITY_RETAIL_PURCHASE", {}).get("model_id"),
                    registry.get("PROPENSITY_SERVICE_BOOKING", {}).get("model_id")) if v) or team["propensity_version"],
                "as_of_date": team["as_of_date"],
                "source": "retail_purchase_predictions + svc_booking_predictions (hasil.duckdb)",
                "reason": "Peluang beli produk dan booking layanan dalam 30 hari (0..1), dari model yang terdaftar di AI Governance.",
            }
            propensity.update(_propensity_labels())

        if team.get("r_score") is not None:
            rfm["segment"] = team.get("rfm_segment") or rfm_segment_name(team["r_score"], team["f_score"])
            rfm["segment_status"] = "AVAILABLE"
            rfm["segment_reason"] = "Segmen dari rfm_rules.json (pipeline rfm.py), sama dengan halaman Customer Segmentation."
            rfm["formula"] = ("R, F, M = kuintil 1-5 (recency terbaru = 5); skor total = R + F + M (3-15), "
                              "dari output tim rfm_scores.csv")
        clv["model_version"] = _registry_versions().get("CLV", {}).get("model_id") or "clv_formula_v1"
    from services.governance_service import churn_predictions

    pred = churn_predictions([customer_id]).get(customer_id)
    if pred:
        churn.update({"risk_classification": pred["band"], "prediction_date": pred["prediction_date"],
                      "valid_until": pred["valid_until"], "model_version": pred["model_version"],
                      "model_status": pred["model_status"], "explainability": "AVAILABLE",
                      "reason_codes": pred["reason_codes"], "probability": pred["score"],
                      "reason": pred["definition"]})

    nba_decision = nba_decisions_service.get_customer_decision(customer_id)
    ids = _customer_ids_for_golden_id(golden_customer_id)
    rescore = _rescore_for(golden_customer_id)
    if rescore is not None:
        rfm, segment, lifecycle, churn, clv, propensity, nba_decision = _rescored_intelligence(
            rescore, rfm, segment, lifecycle, churn, clv, nba_decision)
    elif len(ids) > 1:
        note = (f"Golden ID ini menggabungkan {len(ids)} ID CRM ({', '.join(ids)}) dan belum diskor ulang; "
                f"nilai di bawah masih milik ID utama {customer_id}. Klik 'Skor ulang'.")
        for block in (churn, clv):
            block["reason"] = note

    return response(
        {
            "golden_customer_id": golden_customer_id,
            "original_customer_id": customer_id,
            "linked_customer_ids": ids,
            "rescore": rescore,
            "rescore_status": _rescore_status(ids, rescore),
            "observation_cutoff": source["observation_cutoff"],
            "rfm": rfm,
            "customer_segment": segment,
            "lifecycle": lifecycle,
            "churn": churn,
            "clv": clv,
            "propensity": propensity,
            "nba_decision": nba_decision,
            "intelligence_history": history,
            "consistency": consistency,
        },
        "Stored RFM features, churn outputs and CLV outputs are source-backed; unsupported metadata and business rules remain unavailable.",
        status="PARTIAL",
    )


def get_customer_membership_history(
    customer_id: str,
    *,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    _ensure_customer(customer_id)
    query = _section("Customer membership history").rstrip().rstrip(";")
    total = query_rows(
        "SELECT count(*) AS total FROM membership_history WHERE customer_id = ?",
        [customer_id],
    )[0]["total"]
    query, pagination = append_pagination(
        query,
        limit=limit,
        offset=offset,
    )
    return response(
        {
            "items": query_rows(query, [customer_id, *pagination]),
            "total": total,
            "limit": limit,
            "offset": offset,
        },
        "Recorded membership history is paginated and is not interpreted as customer lifecycle or renewal history.",
        status="PARTIAL",
    )


def get_customer_products(customer_id: str) -> dict[str, Any]:
    _ensure_customer(customer_id)
    return response(
        query_rows(_for_ids(_section("Customer purchased products")), [_linked_ids_for_customer(customer_id)]),
        "Completed product purchases; historical purchases are not recommendations or eligibility.",
    )


def get_customer_interactions(
    customer_id: str,
    *,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    _ensure_customer(customer_id)
    ids = _linked_ids_for_customer(customer_id)   # every CRM ID behind the same Golden ID
    query = _for_ids(_section("Customer interactions")).rstrip().rstrip(";")
    parameters = [ids, ids]
    total = query_rows(
        f"SELECT count(*) AS total FROM ({query}) AS customer_interactions",
        parameters,
    )[0]["total"]
    query, pagination = append_pagination(query, limit=limit, offset=offset)
    return response(
        {
            "items": query_rows(query, [*parameters, *pagination]),
            "total": total,
            "limit": limit,
            "offset": offset,
        },
        "Recorded campaign exposures and digital interactions; no preference is inferred.",
    )


def get_customer_private_data(customer_id: str) -> dict[str, Any]:
    _ensure_customer(customer_id)
    ids = _linked_ids_for_customer(customer_id)
    return response(
        {
            "profile": query_rows(
                _for_ids(_section("CRM customer private profile")),
                [ids],
            ),
            # One row per Golden ID: a channel counts as consented only if EVERY linked
            # CRM record consents to it (opt-out wins).
            "consents": [_consent_opt_out_wins(ids)],
            "complaints": query_rows(
                _for_ids(_section("CRM customer complaints")),
                [ids],
            ),
            "source_identities": query_rows(
                _for_ids(_section("CRM customer source identities")),
                [ids],
            ),
            "linked_customer_ids": ids,
        },
        "Contact, consent, complaint, and source-identity records are restricted to CRM.",
    )


CONSENT_KEYS = ("consent_email", "consent_sms", "consent_whatsapp", "consent_push", "consent_personalization")


def _consent_opt_out_wins(ids: list[str]) -> dict[str, Any]:
    """Consent across linked CRM records: allowed only if every record allows it.

    A record with no consent row counts as no consent (FRD: unknown = blocked)."""
    found = query_rows(_for_ids(_section("CRM customer consent")).replace(
        "SELECT\n", "SELECT\n    customer_id,\n", 1), [ids])
    by_id = {r["customer_id"]: r for r in found}
    return {key: all(bool(by_id.get(c, {}).get(key)) for c in ids) for key in CONSENT_KEYS} | {
        "linked_records": len(ids), "rule": "OPT_OUT_WINS"}


RECO_TYPE_TEXT = {"CROSS_SELL": "Cross-sell", "UPSELL": "Upsell", "BELI_ULANG": "Beli ulang"}


def _propensity_labels() -> dict[str, str]:
    """Judul skor dari artefak model perusahaan aktif (purchase / upsell); kosong untuk data contoh."""
    try:
        rows = query_rows("SELECT artifact, content_json FROM model_artifacts "
                          "WHERE artifact IN ('retail_purchase_model', 'svc_booking_model')")
    except Exception:
        return {}
    titles = {r["artifact"]: json.loads(r["content_json"]).get("title") for r in rows}
    out = {}
    if titles.get("retail_purchase_model"):
        out["repeat_label"] = titles["retail_purchase_model"]
    if titles.get("svc_booking_model"):
        out["service_label"] = titles["svc_booking_model"]
    if out:
        out["reason"] = "Skor 0..1 dari model purchase dan upsell yang terdaftar di AI Governance."
    return out


def _product_recommendation(customer_id: str) -> dict[str, Any]:
    """Satu produk per pelanggan, selaras dengan aksi NBA (lihat services/recommendation_sql.py)."""
    from services.recommendation_sql import reco_source

    rows = query_rows(f"SELECT * FROM {reco_source()} WHERE customer_id = ?", [customer_id])
    if not rows:
        return unavailable_metric("Product Recommendation", "Belum ada riwayat pembelian produk.")
    r = rows[0]
    basis = ("produk yang paling sering dibeli" if r["reco_type"] == "BELI_ULANG"
             else f"dasar: {r['reco_basis_product']}")
    return _available_metric("Product Recommendation",
                             f"{RECO_TYPE_TEXT.get(r['reco_type'], r['reco_type'])}: {r['recommended_product']} ({basis})",
                             "aturan cross-sell / upsell / beli ulang, selaras aksi NBA")


def _product_eligibility(customer_id: str) -> dict[str, Any]:
    """Rule: active, in-stock items in categories the customer already buys, not bought in the last 90 days."""
    from services.product_catalog_service import catalog

    bought = query_rows("""
        SELECT i.item_code, max(t.transaction_date) AS last_date
        FROM transactions t JOIN transaction_items i USING (transaction_id)
        WHERE t.customer_id = ? AND t.status = 'Completed' GROUP BY 1""", [customer_id])
    if not bought:
        return unavailable_metric("Product Eligibility", "Belum ada riwayat pembelian untuk menentukan kategori.")
    items = {i["item_id"]: i for i in catalog(search=None, item_type=None)["data"]["items"]}
    data_end = query_rows("SELECT max(transaction_date) AS d FROM transactions")[0]["d"]
    categories = {items[b["item_code"]]["category"] for b in bought if b["item_code"] in items}
    recent = {b["item_code"] for b in bought if (data_end - b["last_date"]).days <= 90}
    eligible = sorted((i for i in items.values() if i["category"] in categories and i["recommendable"]
                       and i["item_id"] not in recent), key=lambda i: -i["units_sold"])[:3]
    value = ", ".join(f"{i['name']} ({i['category']})" for i in eligible) or "Tidak ada item aktif yang memenuhi"
    return _available_metric("Product Eligibility", value,
                             "aturan: kategori yang pernah dibeli, item aktif & stok tersedia, belum dibeli 90 hari")


def _overview_team_metrics() -> dict[str, Any]:
    present = {r["table_name"] for r in query_rows(
        "SELECT table_name FROM information_schema.tables WHERE table_name IN ('rfm_scores', 'lifecycle_segments')")}
    if len(present) < 2:
        return {"rfm_segments": unavailable_metric("RFM Segments", "rfm_scores belum diimpor."),
                "customer_lifecycle": unavailable_metric("Customer Lifecycle", "lifecycle_segments belum diimpor."),
                "renewal_decisions": unavailable_metric("Renewal Decisions", "Data tim belum diimpor.")}
    counts: dict[str, int] = {}
    for r in query_rows("SELECT coalesce(rfm_segment, 'Not Scored') AS s, count(*) AS n FROM rfm_scores GROUP BY 1"):
        counts[r["s"]] = int(r["n"])
    lifecycle = query_rows("SELECT lifecycle_status AS stage, count(*) AS customers FROM lifecycle_segments "
                           "GROUP BY 1 ORDER BY 2 DESC")
    from services.insights_service import get_membership

    membership = get_membership().get("data") or {}
    return {
        "rfm_segments": {**_available_metric("RFM Segments", ", ".join(f"{k} {v}" for k, v in
                                                                  sorted(counts.items(), key=lambda x: -x[1])),
                                             "rfm_scores (rfm_rules.json)"),
                         "distribution": counts, "rule": "rfm_rules.json (pipeline rfm.py)"},
        "customer_lifecycle": {**_available_metric("Customer Lifecycle",
                                                   ", ".join(f"{r['stage']} {r['customers']}" for r in lifecycle),
                                                   "lifecycle_segments.csv"), "distribution": lifecycle},
        "renewal_decisions": {**_available_metric(
            "Renewal Decisions",
            f"{int((membership.get('renewal') or {}).get('candidates') or 0)} kandidat perpanjangan; "
            + ", ".join(f"{v['status']} {v['customers']}" for v in membership.get("validity") or []),
            "rolling 60 hari, rule.docx"),
                              "rule": "Membership aktif sampai transaksi terakhir + 60 hari; hampir habis = sisa <= 10 hari"},
    }
