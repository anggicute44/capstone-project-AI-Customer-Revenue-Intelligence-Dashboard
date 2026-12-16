"""Validated CRM analytics and explicit unavailable KPI markers."""

from typing import Any

from database import append_pagination, load_query_section, query_rows
from services.common import (
    DateRange,
    filter_date_output,
    run_section,
    response,
    unavailable_metric,
)
from services.customer_360_service import get_directory
from services.identity_resolution_service import add_golden_identity_fields
from services.marketing_service import (
    get_audience_segment_rows,
    get_audience_segments,
)

MANUAL_REVIEW_ACTIONS = {
    "New Customers": "REVIEW_ONBOARDING",
    "Active Customers": "REVIEW_ENGAGEMENT",
    "Loyal Customers": "REVIEW_LOYALTY_RECOGNITION",
    "At Risk Customers": "REVIEW_RETENTION_OPTIONS",
    "Dormant Customers": "REVIEW_REENGAGEMENT_CONTEXT",
    "Reactivated Customers": "REVIEW_RETURN_EXPERIENCE",
}


def get_overview() -> dict[str, Any]:
    rows = run_section(
        "crm.sql",
        "Total customers and observed membership attributes",
    )
    return response(
        {
            "customer_summary": rows[0],
            "revenue_at_risk": unavailable_metric(
                "Revenue at Risk",
                "No approved revenue basis, risk cohort, or forecast horizon exists.",
            ),
            "renewal_opportunity": unavailable_metric(
                "Renewal Opportunity",
                "No validated Renewal Engine rules or decision output exists.",
            ),
        },
        "CRM summary is available; risk and renewal metrics require business approval.",
        status="PARTIAL",
    )


def get_churn() -> dict[str, Any]:
    distribution = run_section(
        "crm.sql",
        "Churn prediction class distribution",
    )
    probability = run_section(
        "crm.sql",
        "Average churn probability",
    )
    probability_distribution = run_section(
        "crm.sql",
        "Stored churn probability distribution by 10-point display band",
    )
    membership_distribution = run_section(
        "crm.sql",
        "Stored churn predictions by observed membership",
    )
    branch_distribution = run_section(
        "crm.sql",
        "Customer distribution and stored customer metrics by latest transaction branch",
    )
    audience_rows = get_audience_segment_rows(DateRange(None, None))
    segment_metrics: dict[str, dict[str, Any]] = {}
    for row in audience_rows:
        segment = row["segment"]
        metrics = segment_metrics.setdefault(
            segment,
            {
                "segment": segment,
                "customers": 0,
                "scored_customers": 0,
                "churn_class_0_customers": 0,
                "churn_class_1_customers": 0,
                "probability_total": 0.0,
                "probability_count": 0,
            },
        )
        metrics["customers"] += 1
        stored_class = row["stored_churn_pred"]
        if stored_class is not None:
            metrics["scored_customers"] += 1
            if stored_class == 0:
                metrics["churn_class_0_customers"] += 1
            elif stored_class == 1:
                metrics["churn_class_1_customers"] += 1
        if row["churn_prob"] is not None:
            metrics["probability_total"] += row["churn_prob"]
            metrics["probability_count"] += 1

    descriptive_segment_distribution = [
        {
            "segment": metrics["segment"],
            "customers": metrics["customers"],
            "scored_customers": metrics["scored_customers"],
            "churn_class_0_customers": metrics["churn_class_0_customers"],
            "churn_class_1_customers": metrics["churn_class_1_customers"],
            "average_stored_churn_probability": (
                metrics["probability_total"] / metrics["probability_count"]
                if metrics["probability_count"]
                else None
            ),
        }
        for metrics in segment_metrics.values()
    ]
    return response(
        {
            "class_distribution": distribution,
            "overall_probability": probability[0],
            "probability_distribution": probability_distribution,
            "risk_by_membership": membership_distribution,
            "risk_by_branch": branch_distribution,
            "risk_by_descriptive_segment": descriptive_segment_distribution,
            "descriptive_segment_as_of_date": (
                audience_rows[0]["as_of_date"] if audience_rows else None
            ),
            "risk_by_lifecycle": unavailable_metric(
                "Churn Risk by Lifecycle",
                "No validated lifecycle-stage source or mapping exists.",
            ),
        },
        "Stored churn predictions are grouped by observed attributes and transparent descriptive audience segments; the At Risk segment uses churn_pred and is not an independent lifecycle comparison.",
        status="PARTIAL",
    )


def get_clv() -> dict[str, Any]:
    rows = run_section("crm.sql", "Existing CLV results")
    membership_distribution = run_section(
        "crm.sql",
        "Stored CLV by observed membership",
    )
    branch_metrics = run_section(
        "crm.sql",
        "Customer distribution and stored customer metrics by latest transaction branch",
    )
    audience_rows = get_audience_segment_rows(DateRange(None, None))
    stored_clv_rows = run_section(
        "crm.sql",
        "Stored CLV values by customer identifier",
    )
    clv_by_customer = {
        row["customer_id"]: row["stored_clv"]
        for row in stored_clv_rows
    }
    segment_metrics: dict[str, dict[str, Any]] = {}
    for row in audience_rows:
        segment = row["segment"]
        metrics = segment_metrics.setdefault(
            segment,
            {
                "segment": segment,
                "customers": 0,
                "customers_with_stored_clv": 0,
                "total_stored_clv": 0.0,
            },
        )
        metrics["customers"] += 1
        stored_clv = clv_by_customer.get(row["customer_id"])
        if stored_clv is not None:
            metrics["customers_with_stored_clv"] += 1
            metrics["total_stored_clv"] += stored_clv

    descriptive_segment_distribution = [
        {
            **metrics,
            "average_stored_clv": (
                metrics["total_stored_clv"] / metrics["customers_with_stored_clv"]
                if metrics["customers_with_stored_clv"]
                else None
            ),
        }
        for metrics in segment_metrics.values()
    ]
    return response(
        {
            "stored_clv": rows[0],
            "clv_by_membership": membership_distribution,
            "clv_by_branch": branch_metrics,
            "clv_by_descriptive_segment": descriptive_segment_distribution,
            "descriptive_segment_as_of_date": (
                audience_rows[0]["as_of_date"] if audience_rows else None
            ),
            "clv_segments": unavailable_metric(
                "CLV Segments",
                "Stored CLV values exist, but approved segment thresholds do not.",
            ),
            "clv_by_lifecycle": unavailable_metric(
                "CLV by Lifecycle",
                "No validated lifecycle-stage source or mapping exists.",
            ),
        },
        "Stored CLV values are summarized by observed membership, branch, and descriptive audience segment; no CLV tier thresholds are inferred.",
        status="PARTIAL",
    )


def get_action_review_queue(
    *,
    search: str | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    audience_rows = get_audience_segment_rows(DateRange(None, None))
    unknown_segments = {
        row["segment"]
        for row in audience_rows
        if row["segment"] not in MANUAL_REVIEW_ACTIONS
    }
    if unknown_segments:
        raise RuntimeError(
            "The descriptive-segment rules changed without matching review prompts."
        )
    segment_by_customer = {
        row["customer_id"]: row["segment"]
        for row in audience_rows
    }
    segment_counts: dict[str, int] = {}
    for row in audience_rows:
        segment = row["segment"]
        segment_counts[segment] = segment_counts.get(segment, 0) + 1

    directory_data = get_directory(
        search=search,
        membership_tier=None,
        membership_status=None,
        branch_id=None,
        churn_pred=None,
        rfm_score=None,
        sort_by="churn_prob",
        sort_order="desc",
        limit=limit,
        offset=offset,
    )["data"]
    items = []
    for index, row in enumerate(directory_data["items"], start=offset + 1):
        segment = segment_by_customer.get(row["customer_id"])
        if segment is None:
            raise RuntimeError(
                "A customer profile has no matching descriptive-segment snapshot."
            )
        items.append(
            {
                **row,
                "descriptive_segment": segment,
                "recommended_action_code": MANUAL_REVIEW_ACTIONS[segment],
                "action_priority": index,
                "action_priority_basis": "Stored churn probability descending; no additional thresholds.",
                "eligibility_status": "NEEDS_VERIFICATION",
                "eligibility_reason_code": "SAFEGUARDS_NOT_VERIFIED",
                "consent_status": None,
                "open_complaint_count": None,
                "lifecycle_stage": None,
            }
        )

    segment_summary = [
        {
            "segment": segment,
            "recommended_action_code": MANUAL_REVIEW_ACTIONS[segment],
            "customers": count,
        }
        for segment, count in segment_counts.items()
    ]
    return response(
        {
            "items": items,
            "total": directory_data["total"],
            "limit": limit,
            "offset": offset,
            "summary": {
                "review_profiles": len(audience_rows),
                "manual_review_suggestions": len(audience_rows),
                "eligibility_needs_verification": len(audience_rows),
                "stored_churn_class_1_customers": sum(
                    row["stored_churn_pred"] == 1
                    for row in audience_rows
                ),
                "descriptive_segment_count": len(segment_counts),
                "by_descriptive_segment": segment_summary,
                "descriptive_segment_as_of_date": (
                    audience_rows[0]["as_of_date"] if audience_rows else None
                ),
                "priority_basis": (
                    "Review order follows stored churn probability descending "
                    "within the current result set. No priority categories or "
                    "eligibility thresholds are created."
                ),
            },
            "prototype": True,
            "eligibility_status": "NEEDS_VERIFICATION",
            "decision_output_available": False,
            "source_tables": [
                "crm_customers",
                "dataset_churn_predicted",
                "hasil_clv_per_pelanggan",
                "dataset_churn_features",
                "transactions",
                "membership_history",
            ],
            "unavailable_sources": [
                "customer_action_input",
                "customer_lifecycle",
            ],
            "safeguards_note": (
                "Consent, open complaints, and contact-frequency safeguards are "
                "not evaluated. Suggestions are non-binding manual-review prompts "
                "and must not trigger customer contact."
            ),
        },
        "Read-only manual-review suggestions use descriptive audience segments and stored churn scores; no eligibility decision is made.",
        status="PARTIAL",
    )


def get_membership_renewal(
    *,
    search: str | None,
    membership_status: str | None,
    expiry_start: DateRange,
    renewal_opportunity: str,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    summary = run_section(
        "membership_renewal.sql",
        "Membership renewal summary",
    )[0]
    query = load_query_section(
        "membership_renewal.sql",
        "API query: Membership and renewal directory",
    ).rstrip().rstrip(";")
    predicates: list[str] = []
    parameters: list[Any] = []
    if membership_status:
        predicates.append("customers.membership_status = ?")
        parameters.append(membership_status)
    if expiry_start.start_date is not None:
        predicates.append("current_membership.membership_expiry_date >= ?")
        parameters.append(expiry_start.start_date)
    if expiry_start.end_date is not None:
        predicates.append("current_membership.membership_expiry_date <= ?")
        parameters.append(expiry_start.end_date)
    if search:
        predicates.append(
            "(instr(lower(customers.customer_id), lower(?)) > 0 "
            "OR instr(lower(customers.full_name), lower(?)) > 0)"
        )
        parameters.extend((search.strip(), search.strip()))
    if renewal_opportunity == "AVAILABLE":
        predicates.append("FALSE")
    if predicates:
        query = query.replace(
            "WHERE TRUE",
            "WHERE TRUE AND " + " AND ".join(predicates),
            1,
        )

    total = query_rows(
        f"SELECT count(*) AS total FROM ({query}) AS membership_records",
        parameters,
    )[0]["total"]
    query, pagination = append_pagination(
        query + "\nORDER BY customer_name, customer_id",
        limit=limit,
        offset=offset,
    )
    items = query_rows(query, [*parameters, *pagination])
    add_golden_identity_fields(items)
    for item in items:
        item.update(
            {
                "renewal_opportunity_status": "NOT_AVAILABLE",
                "renewal_probability": None,
                "expected_renewal_value": None,
                "eligibility_status": "NOT_EVALUATED",
                "contact_policy_status": "NOT_AVAILABLE",
                "recommendation_reason": None,
                "renewal_decision": None,
            }
        )

    if summary["current_records_with_expiry"] == 0:
        expired_memberships = unavailable_metric(
            "Expired memberships",
            "No current membership record has a recorded expiry date; Inactive CRM status is not treated as expired.",
        )
        upcoming_expiry = unavailable_metric(
            "Upcoming expiry",
            "No current membership record has a recorded expiry date to identify upcoming expiries.",
        )
    else:
        expired_memberships = {
            "name": "Expired memberships",
            "available": True,
            "status": "AVAILABLE",
            "business_decision_required": False,
            "value": summary["expired_current_memberships"],
        }
        upcoming_expiry = {
            "name": "Upcoming expiry",
            "available": True,
            "status": "AVAILABLE",
            "business_decision_required": False,
            "value": summary["upcoming_current_memberships"],
        }

    status_counts = query_rows(
        """
        SELECT membership_status, count(*) AS customers
        FROM crm_customers
        GROUP BY membership_status
        ORDER BY membership_status NULLS LAST
        """
    )
    return response(
        {
            "summary": {
                **summary,
                "expired_memberships": expired_memberships,
                "upcoming_expiry": upcoming_expiry,
                "renewal_history": unavailable_metric(
                    "Renewal history",
                    "membership_history contains only recorded membership changes; no dedicated renewal event or renewal-coded change reason is available.",
                ),
                "renewal_propensity": unavailable_metric(
                    "Renewal propensity",
                    "No prediction output with a validated renewal target exists. Churn outputs and repeat-buy propensity are not used as renewal propensity.",
                ),
                "renewal_opportunity": unavailable_metric(
                    "Renewal opportunity",
                    "No shared renewal decision engine or validated eligibility output is available.",
                ),
                "expected_renewal_value": unavailable_metric(
                    "Expected renewal value",
                    "No renewal model or approved expected-value calculation is available; stored CLV is not substituted.",
                ),
                "renewal_decision": unavailable_metric(
                    "Renewal decision",
                    "No persisted renewal decision output or approved rule configuration is available.",
                ),
                "contact_policy_status": unavailable_metric(
                    "Contact policy status",
                    "Consent fields are available, but no contact-policy evaluation output is stored.",
                ),
            },
            "membership_status_options": status_counts,
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "business_rules": {
                "membership_status": (
                    "Active/Inactive values are copied from crm_customers and are "
                    "not converted into expiry, renewal eligibility, or lifecycle."
                ),
                "expiry": (
                    "Expiry is classified only from the end_date of exactly one "
                    "is_current membership_history record: before CURRENT_DATE is "
                    "expired; on or after CURRENT_DATE is upcoming. A missing or "
                    "ambiguous end_date is NOT AVAILABLE. No reminder-day window "
                    "is applied."
                ),
                "renewal": (
                    "Probability, expected value, eligibility, contact policy, "
                    "recommendation, and decision are not inferred without a "
                    "validated renewal model or shared engine output."
                ),
            },
            "source_tables": [
                "crm_customers",
                "membership_history",
                "customer_consents",
            ],
        },
        "Membership and consent data are shown as recorded; renewal decisions and propensity remain unavailable.",
        status="PARTIAL",
    )


def get_membership_history(
    *,
    search: str | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    query = load_query_section(
        "membership_renewal.sql",
        "API query: Membership history",
    ).rstrip().rstrip(";")
    parameters: list[Any] = []
    if search:
        query = query.replace(
            "WHERE TRUE",
            "WHERE TRUE AND (instr(lower(history.customer_id), lower(?)) > 0 "
            "OR instr(lower(customers.full_name), lower(?)) > 0)",
            1,
        )
        parameters.extend((search.strip(), search.strip()))
    total = query_rows(
        f"SELECT count(*) AS total FROM ({query}) AS membership_history",
        parameters,
    )[0]["total"]
    query, pagination = append_pagination(
        query
        + "\nORDER BY history.effective_date DESC NULLS LAST, "
        "history.customer_id, history.membership_tier",
        limit=limit,
        offset=offset,
    )
    items = query_rows(query, [*parameters, *pagination])
    add_golden_identity_fields(items)
    return response(
        {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "renewal_history": unavailable_metric(
                "Renewal history",
                "No dedicated renewal events or renewal-coded change reasons were found; membership history is not relabeled as renewal history.",
            ),
        },
        "Recorded membership history; renewal-specific history is unavailable.",
        status="PARTIAL",
    )


def get_customer_analysis(date_range: DateRange) -> dict[str, Any]:
    membership = run_section(
        "crm.sql",
        "Membership state distribution (supporting descriptive attribute only)",
    )
    retention = run_section(
        "crm.sql",
        "Historical month-over-month repeat-customer retention",
    )
    retention = filter_date_output(
        retention,
        column="cohort_month",
        start_date=date_range.start_date,
        end_date=date_range.end_date,
    )
    return response(
        {
            "membership_distribution": membership,
            "monthly_retention": retention,
            "rfm_segments": unavailable_metric(
                "RFM Segments",
                "A descriptive RFM score is available, but validated business segment labels and cutoffs are not.",
            ),
            "customer_lifecycle": unavailable_metric(
                "Customer Lifecycle",
                "Lifecycle definitions, precedence, and time thresholds are unapproved.",
            ),
        },
        "Customer analysis includes descriptive membership and validated retention only.",
        status="PARTIAL",
    )


def get_customer_lifecycle() -> dict[str, Any]:
    snapshot = get_audience_segments(DateRange(None, None))["data"]
    total_customers = snapshot["total_customers"]
    membership_movement = run_section(
        "crm.sql",
        "Observed membership tier changes by effective month",
    )
    return response(
        {
            "as_of_date": snapshot["as_of_date"],
            "total_customers": total_customers,
            "segments": snapshot["segments"],
            "distribution_by_membership": snapshot[
                "membership_distribution_by_segment"
            ],
            "distribution_by_branch": snapshot[
                "branch_distribution_by_segment"
            ],
            "observed_membership_movement": membership_movement,
            "segment_rules": snapshot["segment_rules"],
            "parameters": snapshot["parameters"],
            "definitions_note": snapshot["definitions_note"],
            "definitions_note_id": snapshot["definitions_note_id"],
            "source_tables": [
                "crm_customers",
                "transactions",
                "membership_history",
                "dataset_churn_predicted",
                "branches",
            ],
            "churned_customers": unavailable_metric(
                "Observed Churned Customers",
                "The source contains churn predictions, not an observed churn outcome or validated churn-status field.",
            ),
            "lifecycle_trend": unavailable_metric(
                "Lifecycle Trend",
                "Historical lifecycle snapshots are not stored; a current snapshot cannot establish a trend.",
            ),
            "customer_movement": unavailable_metric(
                "Customer Movement",
                "Historical lifecycle-stage transitions are not stored.",
            ),
        },
        (
            "A descriptive, rule-based customer snapshot is available; it is not "
            "an approved CRM lifecycle model. Recorded membership changes are "
            "available, but historical lifecycle-stage movement is not."
            if total_customers
            else "No customer records are available for the lifecycle snapshot."
        ),
        status="OK" if total_customers else "PARTIAL",
    )


def get_customer_segmentation() -> dict[str, Any]:
    membership = run_section(
        "crm.sql",
        "Membership state distribution (supporting descriptive attribute only)",
    )
    rfm_dimensions = run_section(
        "crm.sql",
        "RFM dimension quintile distribution",
    )
    score_comparison = run_section(
        "crm.sql",
        "Customer comparison by descriptive RFM score",
    )
    return response(
        {
            "membership_distribution": membership,
            "rfm_dimension_distribution": rfm_dimensions,
            "rfm_score_comparison": score_comparison,
            "named_rfm_segments": unavailable_metric(
                "Named RFM Segments",
                "Only a descriptive RFM score is computed; validated segment names and cutoffs are unavailable.",
            ),
            "customer_lifecycle": unavailable_metric(
                "Customer Lifecycle",
                "Lifecycle definitions, precedence, and time thresholds are unapproved.",
            ),
            "clv_tiers": unavailable_metric(
                "Customer CLV Tiers",
                "Stored CLV values are available for descriptive comparison, but approved tier thresholds do not exist.",
            ),
            "definitions": {
                "rfm_score": (
                    "Recency, frequency, and monetary are ranked into five "
                    "equal-count statistical quintiles. Recency ranks are reversed; "
                    "frequency and monetary ranks are ascending. The ranks are "
                    "summed into a descriptive score from 3 to 15, not a business "
                    "segment."
                ),
                "customer_value": (
                    "Average CLV uses stored hasil_clv_per_pelanggan.CLV values "
                    "grouped by the descriptive RFM score; no CLV tier boundaries "
                    "are inferred."
                ),
            },
        },
        "Customer attributes and stored values are available; named RFM and lifecycle business segments remain unavailable.",
        status="PARTIAL",
    )


def _lifecycle_by_branch() -> dict[str, Any]:
    from services import insights_service

    try:
        found = insights_service._rows("""
            SELECT coalesce(b.branch_name, 'Unassigned') AS branch_name, e.lifecycle_status AS stage,
                   count(*) AS customers
            FROM enriched e
            LEFT JOIN (
                SELECT coalesce(i.primary_id, t.customer_id) AS customer_id, t.branch_id
                FROM transactions t LEFT JOIN idmap i ON i.crm_customer_id = t.customer_id
                WHERE t.status = 'Completed'
                QUALIFY row_number() OVER (PARTITION BY coalesce(i.primary_id, t.customer_id)
                                           ORDER BY t.transaction_date DESC, t.transaction_id DESC) = 1
            ) lb ON lb.customer_id = e.customer_id
            LEFT JOIN branches b ON b.branch_id = lb.branch_id
            GROUP BY 1, 2""")
    except Exception as exc:  # an older hasil.duckdb without lifecycle tables
        return unavailable_metric("Customer Lifecycle by Branch", f"Lifecycle source unavailable: {exc}")
    order = ["New Customers", "Active Customers", "Loyal Customers", "At Risk Customers", "Dormant Customers",
             "Reactivated Customers", "Belum diklasifikasi"]
    present = {r["stage"] for r in found}
    stages = [x for x in order if x in present] + sorted(present - set(order))
    rows_out: dict[str, dict[str, Any]] = {}
    for r in found:
        row = rows_out.setdefault(r["branch_name"], {"branch_name": r["branch_name"], "total": 0})
        row[r["stage"]] = int(r["customers"])
        row["total"] += int(r["customers"])
    ordered = sorted(rows_out.values(), key=lambda r: (r["branch_name"] == "Unassigned", -r["total"]))
    for row in ordered:
        for stage in stages:
            row.setdefault(stage, 0)
    return {"available": True, "status": "AVAILABLE", "stages": stages, "rows": ordered}


def get_branch_intelligence() -> dict[str, Any]:
    branch_metrics = run_section(
        "crm.sql",
        "Customer distribution and stored customer metrics by latest transaction branch",
    )
    retention = run_section(
        "crm.sql",
        "Observed next-month customer retention by source branch",
    )
    return response(
        {
            "branch_metrics": branch_metrics,
            "retention_by_branch": retention,
            "customer_lifecycle": _lifecycle_by_branch(),
            "definitions": {
                "lifecycle": (
                    "Lifecycle stage from lifecycle_rules.json (the same stages as the Customer "
                    "Lifecycle page; merged Golden IDs counted once), grouped by the branch of the "
                    "customer's latest completed transaction."
                ),
                "branch_assignment": (
                    "Each customer profile is assigned to the branch of its latest "
                    "completed transaction; transaction_id breaks date ties."
                ),
                "churn": (
                    "Counts and average probabilities use stored churn_pred and "
                    "churn_prob outputs; no additional risk bands are inferred."
                ),
                "clv": (
                    "CLV summaries use stored hasil_clv_per_pelanggan.CLV values "
                    "without recalculation or segmentation."
                ),
                "retention": (
                    "Each customer-month cohort is assigned to that month's latest "
                    "transaction branch; a completed transaction at any branch in "
                    "the next calendar month counts as a return. The newest cohort "
                    "month is excluded because its following month is incomplete."
                ),
            },
            "definitions_id": {
                "branch_assignment": (
                    "Setiap profil pelanggan ditempatkan pada branch transaksi "
                    "selesai terakhir; transaction_id digunakan untuk memecahkan "
                    "tanggal transaksi yang sama."
                ),
                "churn": (
                    "Kelas dan probabilitas berasal dari churn_pred dan churn_prob "
                    "yang tersimpan; tidak ada kategori risiko tambahan."
                ),
                "clv": (
                    "Ringkasan menggunakan nilai CLV tersimpan dari "
                    "hasil_clv_per_pelanggan tanpa perhitungan ulang atau segmentasi."
                ),
                "retention": (
                    "Setiap cohort pelanggan-bulan ditempatkan pada branch transaksi "
                    "terakhir pada bulan tersebut; transaksi selesai di branch mana "
                    "pun pada bulan kalender berikutnya dihitung kembali. Cohort "
                    "bulan terbaru tidak disertakan karena bulan berikutnya belum selesai."
                ),
            },
        },
        "Branch metrics use verified transaction and stored customer-output relationships; lifecycle remains unavailable.",
        status="PARTIAL",
    )
