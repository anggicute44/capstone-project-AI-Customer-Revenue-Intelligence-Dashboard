"""Validated marketing dashboard analytics."""

from typing import Any

from database import (
    add_date_filter,
    append_pagination,
    load_query_section,
    query_rows,
)
from services.common import DateRange, response, run_section

CAMPAIGN_ATTRIBUTION_REASON = (
    "Attribution cannot be verified: campaign_history contains customer_id and "
    "exposure fields but no campaign_id or transaction_id; transactions contains "
    "transaction_id and customer_id but no campaign_id; digital_interactions "
    "contains neither campaign_id nor transaction_id. Matching a customer's "
    "later transaction to an exposure could assign one transaction to multiple "
    "campaigns, so no campaign revenue is inferred."
)
CAMPAIGN_ATTRIBUTION_REASON_ID = (
    "Atribusi tidak dapat diverifikasi: campaign_history memiliki customer_id "
    "dan data exposure tetapi tidak memiliki campaign_id atau transaction_id; "
    "transactions memiliki transaction_id dan customer_id tetapi tidak memiliki "
    "campaign_id; digital_interactions juga tidak memiliki campaign_id atau "
    "transaction_id. Mencocokkan transaksi setelah exposure hanya berdasarkan "
    "pelanggan dapat mengaitkan satu transaksi ke beberapa campaign, sehingga "
    "revenue campaign tidak disimpulkan."
)

AUDIENCE_SEGMENT_RULES = [
    {
        "segment": "New Customers",
        "priority": 1,
        "definition_id": (
            "Transaksi completed pertama atau tanggal registrasi berada dalam "
            "30 hari sebelum tanggal snapshot."
        ),
        "definition_en": (
            "First completed transaction or registration date is within 30 days "
            "before the snapshot date."
        ),
    },
    {
        "segment": "Reactivated Customers",
        "priority": 2,
        "definition_id": (
            "Transaksi completed terakhir berumur 0-90 hari dan ada jeda lebih "
            "dari 180 hari dari hari transaksi sebelumnya."
        ),
        "definition_en": (
            "Latest completed transaction is 0-90 days old after a gap of more "
            "than 180 days from the preceding transaction day."
        ),
    },
    {
        "segment": "Dormant Customers",
        "priority": 3,
        "definition_id": (
            "Tidak memiliki transaksi completed dan registrasi lebih dari 30 "
            "hari, atau recency transaksi lebih dari 180 hari."
        ),
        "definition_en": (
            "No completed transaction with registration older than 30 days, or "
            "transaction recency greater than 180 days."
        ),
    },
    {
        "segment": "At Risk Customers",
        "priority": 4,
        "definition_id": (
            "Prediksi churn tersimpan bernilai 1, atau recency 91-180 hari; "
            "segmen New, Reactivated, dan Dormant diprioritaskan lebih dahulu."
        ),
        "definition_en": (
            "Stored churn prediction is 1, or transaction recency is 91-180 "
            "days; New, Reactivated, and Dormant take precedence."
        ),
    },
    {
        "segment": "Loyal Customers",
        "priority": 5,
        "definition_id": (
            "Recency 0-90 hari, sedikitnya 3 transaksi completed, membership "
            "saat ini aktif, dan monetary minimal median pelanggan dengan "
            "monetary positif."
        ),
        "definition_en": (
            "Recency 0-90 days, at least 3 completed transactions, current "
            "active membership, and monetary value at least the median among "
            "customers with positive monetary value."
        ),
    },
    {
        "segment": "Active Customers",
        "priority": 6,
        "definition_id": (
            "Semua pelanggan lain yang tidak memenuhi aturan berprioritas lebih "
            "tinggi; termasuk pelanggan dengan transaksi completed dalam 90 hari."
        ),
        "definition_en": (
            "All remaining customers not matched by a higher-priority rule; "
            "includes customers with a completed transaction in the last 90 days."
        ),
    },
]


def get_overview(date_range: DateRange) -> dict[str, Any]:
    rows = run_section(
        "marketing.sql",
        "Campaign summary",
        date_column="exposure_date",
        date_anchor="FROM campaign_history",
        has_where=False,
        date_range=date_range,
    )
    return response(rows[0], "Campaign counts and rates use exposure rows as denominator.")


def get_campaigns(date_range: DateRange) -> dict[str, Any]:
    rows = run_section(
        "marketing.sql",
        "Campaign performance by type",
        date_column="exposure_date",
        date_anchor="FROM campaign_history",
        has_where=False,
        date_range=date_range,
    )
    return response(
        rows,
        "Campaign performance grouped by campaign type; rates use type exposure rows.",
    )


def get_campaign_history(
    date_range: DateRange,
    *,
    search: str | None,
    campaign_type: str | None,
    channel: str | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    query = load_query_section("marketing.sql", "API Query: Campaign history list")
    query, parameters = add_date_filter(
        query,
        column="exposure_date",
        anchor="WHERE 1 = 1",
        start_date=date_range.start_date,
        end_date=date_range.end_date,
    )
    filters: list[str] = []
    filter_parameters: list[Any] = []
    if search:
        filters.append(
            "(lower(campaign_name) LIKE ? OR lower(campaign_type) LIKE ?)"
        )
        search_pattern = f"%{search.casefold()}%"
        filter_parameters.extend([search_pattern, search_pattern])
    if campaign_type:
        filters.append("campaign_type = ?")
        filter_parameters.append(campaign_type)
    if channel:
        filters.append("channel = ?")
        filter_parameters.append(channel)
    if filters:
        group_marker = "GROUP BY campaign_name, campaign_type"
        if query.count(group_marker) != 1:
            raise RuntimeError("The campaign history grouping changed in marketing.sql.")
        query = query.replace(
            group_marker,
            f"AND {' AND '.join(filters)}\n{group_marker}",
            1,
        )
    parameters.extend(filter_parameters)

    count_query = (
        "SELECT count(*) AS total FROM ("
        f"{query.rstrip().rstrip(';')}"
        ") AS campaign_history_groups"
    )
    total = query_rows(count_query, parameters)[0]["total"]
    paginated_query, pagination = append_pagination(
        query,
        limit=limit,
        offset=offset,
    )
    data = {
        "items": query_rows(paginated_query, [*parameters, *pagination]),
        "total": total,
        "limit": limit,
        "offset": offset,
        "filter_options": {
            "campaign_types": [
                row["campaign_type"]
                for row in query_rows(
                    """
                    SELECT DISTINCT campaign_type
                    FROM campaign_history
                    ORDER BY campaign_type
                    """
                )
            ],
            "channels": [
                row["channel"]
                for row in query_rows(
                    """
                    SELECT DISTINCT channel
                    FROM campaign_history
                    ORDER BY channel
                    """
                )
            ],
        },
        "identity_basis": "Grouped by campaign_name and campaign_type; no campaign_id exists.",
    }
    return response(
        data,
        "Read-only campaign exposure history grouped by observed campaign name and type.",
        status="OK" if total else "PARTIAL",
    )


def get_channel_performance(date_range: DateRange) -> dict[str, Any]:
    rows = run_section(
        "marketing.sql",
        "Campaign performance by channel",
        date_column="exposure_date",
        date_anchor="FROM campaign_history",
        has_where=False,
        date_range=date_range,
    )
    return response(
        rows,
        "Campaign performance grouped by channel; rates use channel exposure rows.",
    )


def get_digital_interactions(date_range: DateRange) -> dict[str, Any]:
    rows = run_section(
        "marketing.sql",
        "Digital interactions by channel",
        date_column="activity_date",
        date_anchor="WHERE 1 = 1",
        date_range=date_range,
    )
    total_events = sum(row["interaction_events"] for row in rows)
    return response(
        rows,
        (
            "Each row is one recorded digital interaction; customer and session "
            "counts are distinct and are not consent or campaign-delivery counts."
        ),
        status="OK" if total_events else "PARTIAL",
    )


def get_campaign_trend(date_range: DateRange) -> dict[str, Any]:
    rows = run_section(
        "marketing.sql",
        "Campaign exposure-month trend",
        date_column="exposure_date",
        date_anchor="FROM campaign_history",
        has_where=False,
        date_range=date_range,
    )
    return response(
        rows,
        "Campaign activity is attributed to exposure month, not response month.",
    )


def get_campaign_revenue(date_range: DateRange) -> dict[str, Any]:
    rows = run_section(
        "marketing.sql",
        "Campaign revenue attribution audit",
        date_column="transaction_date",
        date_anchor="WHERE status = 'Completed'",
        date_range=date_range,
    )
    totals = rows[0]
    from services.insights_service import campaign_attribution

    try:
        attribution = campaign_attribution(date_range.start_date, date_range.end_date)
    except Exception:  # campaign_history missing or incompatible
        attribution = {"campaigns": []}
    if attribution["campaigns"]:
        overall = float(totals["overall_completed_revenue"] or 0)
        data = {
            "attribution_available": True,
            "method": attribution["method"],
            "overall_revenue": totals["overall_completed_revenue"],
            "overall_completed_transactions": totals["overall_completed_transactions"],
            "overall_transacting_customers": totals["overall_transacting_customers"],
            "attributed_revenue": attribution["attributed_revenue"],
            "attributed_transactions": attribution["attributed_transactions"],
            "attributed_customers": attribution["attributed_customers"],
            "average_revenue_per_campaign": attribution["average_revenue_per_campaign"],
            "revenue_contribution_pct": attribution["attributed_revenue"] / overall if overall else None,
            "campaigns": attribution["campaigns"],
        }
        return response(data, attribution["method"])
    data = {
        "attribution_available": False,
        "reason": CAMPAIGN_ATTRIBUTION_REASON,
        "reason_id": CAMPAIGN_ATTRIBUTION_REASON_ID,
        "overall_revenue": totals["overall_completed_revenue"],
        "overall_completed_transactions": totals[
            "overall_completed_transactions"
        ],
        "overall_transacting_customers": totals[
            "overall_transacting_customers"
        ],
        "attributed_revenue": None,
        "attributed_transactions": None,
        "attributed_customers": None,
        "average_revenue_per_campaign": None,
        "revenue_contribution_pct": None,
        "campaigns": [],
    }
    return response(
        data,
        "Overall completed revenue is available; campaign attribution is "
        "unavailable because the source tables have no verified campaign-to-transaction key.",
        status="PARTIAL",
    )


def get_audience_segment_rows(date_range: DateRange) -> list[dict[str, Any]]:
    """Return internal snapshot rows for trusted server-side aggregation."""
    query = load_query_section("marketing.sql", "KPI: Audience segment snapshot")
    return query_rows(query, [date_range.end_date])


LIFECYCLE_SEGMENT_TEXT = [
    # same stages as CRM Customer Lifecycle (lifecycle_rules.json, legacy labels from load_to_duckdb.py)
    ("New Customers", "Transaksi pertama < 60 hari lalu (atau belum bertransaksi).",
     "First purchase < 60 days ago (or no purchase yet)."),
    ("Loyal Customers", "Aktif (≤ 90 hari) dengan segmen RFM Champions atau Loyal.",
     "Active (≤ 90 days) with RFM segment Champions or Loyal."),
    ("Active Customers", "Transaksi terakhir ≤ 90 hari lalu.", "Last purchase ≤ 90 days ago."),
    ("Reactivated Customers", "Kembali belanja setelah jeda > 180 hari, transaksi kembali ≤ 90 hari lalu.",
     "Came back after a gap > 180 days, return purchase ≤ 90 days ago."),
    ("At Risk Customers", "Transaksi terakhir 91–180 hari lalu.", "Last purchase 91–180 days ago."),
    ("Dormant Customers", "Tidak bertransaksi > 180 hari.", "No purchase for > 180 days."),
]


def get_audience_segments(date_range: DateRange) -> dict[str, Any]:
    """Lifecycle audience = the CRM lifecycle (lifecycle_rules.json), so Marketing and CRM show the
    same counts. The pipeline scores one snapshot, so the date range does not change it."""
    from services import insights_service

    rows = insights_service._rows("""
        SELECT e.lifecycle_status AS segment, e.membership_tier,
               CASE WHEN e.membership_days_left IS NULL OR e.membership_days_left < 0 THEN 'Inactive'
                    ELSE 'Active' END AS membership_status,
               lb.branch_id, b.branch_name, count(*) AS customer_count
        FROM enriched e
        LEFT JOIN (
            SELECT coalesce(i.primary_id, t.customer_id) AS customer_id, t.branch_id
            FROM transactions t LEFT JOIN idmap i ON i.crm_customer_id = t.customer_id
            WHERE t.status = 'Completed'
            QUALIFY row_number() OVER (PARTITION BY coalesce(i.primary_id, t.customer_id)
                                       ORDER BY t.transaction_date DESC, t.transaction_id DESC) = 1
        ) lb ON lb.customer_id = e.customer_id
        LEFT JOIN branches b ON b.branch_id = lb.branch_id
        GROUP BY ALL""")
    total_customers = sum(int(r["customer_count"]) for r in rows)
    order = {name: i for i, (name, *_rest) in enumerate(LIFECYCLE_SEGMENT_TEXT)}
    counts: dict[str, int] = {}
    membership: dict[tuple, int] = {}
    branch: dict[tuple, int] = {}
    for r in rows:
        n = int(r["customer_count"])
        counts[r["segment"]] = counts.get(r["segment"], 0) + n
        key = (r["segment"], r["membership_tier"], r["membership_status"])
        membership[key] = membership.get(key, 0) + n
        label = r["branch_name"] or ("Unmapped branch" if r["branch_id"] else "Unassigned")
        bkey = (r["segment"], r["branch_id"], r["branch_name"], label)
        branch[bkey] = branch.get(bkey, 0) + n
    names = sorted(counts, key=lambda s: order.get(s, 99))
    segments = [{"segment": s, "customer_count": counts[s],
                 "customer_share": counts[s] / total_customers if total_customers else 0} for s in names]
    rules = [{"segment": name, "priority": i + 1, "definition_id": text_id, "definition_en": text_en}
             for i, (name, text_id, text_en) in enumerate(LIFECYCLE_SEGMENT_TEXT)]
    data = {
        "total_customers": total_customers,
        "as_of_date": insights_service._cutoff(),
        "segments": segments,
        "membership_distribution_by_segment": [
            {"segment": k[0], "membership_tier": k[1], "membership_status": k[2], "customer_count": v}
            for k, v in sorted(membership.items(), key=lambda kv: (order.get(kv[0][0], 99), kv[0][1] or "", kv[0][2]))],
        "branch_distribution_by_segment": [
            {"segment": k[0], "branch_id": k[1], "branch_name": k[2], "branch_label": k[3], "customer_count": v}
            for k, v in sorted(branch.items(), key=lambda kv: (order.get(kv[0][0], 99), kv[0][3]))],
        "segment_rules": rules,
        "parameters": {"source": "lifecycle_rules.json (pipeline lifecycle.py), sama dengan CRM Customer Lifecycle",
                       "date_filter_basis": "Snapshot model per tanggal prediksi; filter tanggal tidak mengubahnya."},
        "definitions_note": "Same lifecycle stages as the CRM Customer Lifecycle page (lifecycle_rules.json).",
        "definitions_note_id": "Stage lifecycle sama dengan halaman CRM Customer Lifecycle (lifecycle_rules.json).",
    }
    return response(data, "Lifecycle audience from the pipeline lifecycle stages (same as CRM).",
                    status="OK" if total_customers else "PARTIAL")


def get_audience_analytics(date_range: DateRange) -> dict[str, Any]:
    """Audience views on the same definitions CRM uses: lifecycle (lifecycle_rules.json), RFM segment
    (rfm_rules.json), CLV tier (clv_rules.json) and churn band (churn_model.json)."""
    from services import insights_service
    from services.model_bands import LABEL_ID, order_high_to_low, rule_text

    lifecycle = get_audience_segments(date_range)["data"]
    clv_tiers = insights_service._rows("""
        SELECT clv_tier AS label, count(*) AS customer_count, avg(clv) AS average_clv,
               min(clv) AS minimum_clv, max(clv) AS maximum_clv,
               count(*) * 1.0 / sum(count(*)) OVER () AS customer_share
        FROM enriched GROUP BY 1""")
    tier_order = {"Platinum": 0, "Gold": 1, "Silver": 2, "Bronze": 3, "Insufficient History": 4}
    clv_tiers.sort(key=lambda r: tier_order.get(r["label"], 9))
    rfm = insights_service._rows("""
        SELECT rfm_segment, count(*) AS customer_count, avg(clv) AS average_clv,
               count(*) * 1.0 / sum(count(*)) OVER () AS customer_share
        FROM enriched GROUP BY 1 ORDER BY customer_count DESC""")
    bands = insights_service._rows("""
        SELECT coalesce(churn_risk_band, 'NOT_SCORED') AS band, count(*) AS customers,
               avg(churn_prob) AS avg_churn_prob
        FROM enriched GROUP BY 1""")
    band_order = {b: i for i, b in enumerate(order_high_to_low() + ["NOT_SCORED"])}
    bands.sort(key=lambda r: band_order.get(r["band"], 9))
    for b in bands:
        b["label_id"] = LABEL_ID.get(b["band"], "Tidak diskor (> 180 hari)")
    scored = sum(b["customers"] for b in bands if b["band"] != "NOT_SCORED")
    very_high = next((b["customers"] for b in bands if b["band"] == "VERY_HIGH"), 0)
    largest = max(lifecycle["segments"], key=lambda s: s["customer_count"], default=None)
    top_tier = clv_tiers[0] if clv_tiers else None
    data = {
        "as_of_date": lifecycle["as_of_date"],
        "customer_lifecycle_distribution": lifecycle["segments"],
        "lifecycle_total_customers": lifecycle["total_customers"],
        "lifecycle_rules": lifecycle["segment_rules"],
        "lifecycle_definition_note": lifecycle["definitions_note"],
        "lifecycle_definition_note_id": lifecycle["definitions_note_id"],
        "customer_value_distribution": clv_tiers,
        "customer_value_definition_note": "CLV tiers from clv_rules.json (same as CRM CLV & Profitability).",
        "customer_value_definition_note_id": "Tier CLV dari clv_rules.json (sama dengan halaman CRM CLV & Profitability).",
        "rfm_segment_distribution": rfm,
        "rfm_definition_note": "RFM segments from rfm_rules.json (same as CRM Customer Segmentation).",
        "rfm_definition_note_id": "Segmen RFM dari rfm_rules.json (sama dengan halaman CRM Customer Segmentation).",
        "churn_band_distribution": bands,
        "churn_band_rule": rule_text(),
        "insights": {
            "largest_lifecycle_segment": largest,
            "highest_clv_tier": top_tier,
            "very_high_churn": {"customer_count": very_high,
                                "customer_share": very_high / scored if scored else 0,
                                "total_scored_customers": scored},
        },
        "source_tables": ["lifecycle_results", "rfm_results", "clv_results", "churn_predictions (hasil.duckdb)"],
        "date_filter_basis": "Model outputs are one snapshot (prediction date); the date filter does not change them.",
    }
    return response(data, "Audience distributions on the CRM definitions (lifecycle, RFM segment, CLV tier, churn band).")


def get_branch_intelligence() -> dict[str, Any]:
    customer_distribution = run_section(
        "marketing.sql",
        "Customer distribution by latest completed transaction branch",
    )
    campaign_performance = run_section(
        "marketing.sql",
        "Campaign performance by customer branch at exposure",
    )
    unassigned_exposures = next(
        (
            row["unassigned_exposures"]
            for row in campaign_performance
            if row["branch_id"] is None
        ),
        0,
    )
    return response(
        {
            "customer_distribution": customer_distribution,
            "campaign_performance": campaign_performance,
            "unassigned_exposures": unassigned_exposures,
            "definitions": {
                "customer_branch": (
                    "Customer profiles are grouped by their latest completed "
                    "transaction branch."
                ),
                "campaign_branch": (
                    "Each exposure is grouped by the customer's latest completed "
                    "transaction branch on or before exposure_date. This describes "
                    "customer location, not the campaign's originating branch. "
                    "Exposures without a prior completed transaction are Unassigned."
                ),
                "rates": (
                    "Response and conversion rates are event counts divided by "
                    "campaign exposure rows; no campaign revenue attribution is inferred."
                ),
            },
            "definitions_id": {
                "customer_branch": (
                    "Profil pelanggan dikelompokkan berdasarkan branch transaksi "
                    "selesai terakhir."
                ),
                "campaign_branch": (
                    "Setiap exposure dikelompokkan berdasarkan branch transaksi "
                    "selesai terakhir pelanggan pada atau sebelum exposure_date. "
                    "Ini menggambarkan lokasi pelanggan, bukan branch asal campaign. "
                    "Exposure tanpa transaksi selesai sebelumnya masuk ke Unassigned."
                ),
                "rates": (
                    "Rate respons dan konversi adalah jumlah event dibagi baris "
                    "exposure campaign; atribusi revenue campaign tidak disimpulkan."
                ),
            },
        },
        "Campaign outcomes use exposure rows and verified transaction-to-branch relationships.",
    )
