"""Read-only NBA decision reporting, mapping, and tracking queries."""

from typing import Any

from database import query_rows
from fastapi import HTTPException
from golden_ids import get_golden_customer_id_map
from services.common import response

SELECTED_ACTIONS = (
    "CROSS_SELL",
    "UPSELL",
    "RETENTION_OUTREACH",
    "COMPLAINT_RESOLUTION",
)
COMMERCIAL_ACTIONS = ("CROSS_SELL", "UPSELL", "RETENTION_OUTREACH")
NO_ACTION_REASONS = (
    "BELOW_MIN_EV",
    "FREQ_CAP_MONTHLY_REACHED",
    "CONSENT_BLOCKED",
)
REASON_EXPLANATIONS = {
    "SELECTED_CROSS_SELL": (
        "Cross-sell was selected by the source decision output."
    ),
    "SELECTED_UPSELL": "Upsell was selected by the source decision output.",
    "SELECTED_RETENTION_OUTREACH": (
        "Retention outreach was selected by the source decision output."
    ),
    "BELOW_MIN_EV": (
        "No action: the source reason is below the minimum expected-value "
        "threshold. Expected value -1 is a source sentinel, not revenue."
    ),
    "FREQ_CAP_MONTHLY_REACHED": (
        "No action: the source decision says the monthly contact-frequency "
        "cap was reached."
    ),
    "CONSENT_BLOCKED": (
        "No action: the source decision says consent blocked the action."
    ),
    "OPEN_SEVERE_COMPLAINT": (
        "Complaint resolution is a service-handling action. Retention and "
        "promotional campaigns must not be sent for this decision."
    ),
}
TABLE_MISSING = {
    "available": False,
    "status": "MISSING",
    "reason": (
        "nba_decisions_v2 is not present in the configured DuckDB database. "
        "Run the guarded import after reviewing the source."
    ),
}
LATEST_CTE = """
WITH latest_decisions AS (
    SELECT *
    FROM nba_decisions_v2
    QUALIFY row_number() OVER (
        PARTITION BY crm_customer_id
        ORDER BY imported_at DESC, decision_version DESC
    ) = 1
)
"""


def _nba_tables_available() -> bool:
    return bool(
        query_rows(
            """
            SELECT count(*) AS present
            FROM information_schema.tables
            WHERE table_schema = 'main'
              AND table_name = 'nba_decisions_v2'
            """
        )[0]["present"]
    )


def _categorical_distribution(column: str) -> list[dict[str, Any]]:
    allowed = {
        "selected_action",
        "reason_code",
        "recommended_channel",
        "contact_frequency_30d",
    }
    if column not in allowed:
        raise ValueError(f"Unsupported NBA distribution column: {column}")
    return query_rows(
        LATEST_CTE
        + f"""
        SELECT CAST({column} AS VARCHAR) AS value, count(*) AS customers
        FROM latest_decisions
        GROUP BY {column}
        ORDER BY value
        """
    )


def get_overview() -> dict[str, Any]:
    if not _nba_tables_available():
        return response(
            TABLE_MISSING,
            "NBA decision source is unavailable.",
            status="PARTIAL",
        )

    metrics = query_rows(
        LATEST_CTE
        + """
        SELECT
            count(DISTINCT crm_customer_id) AS total_evaluated_customers,
            count(*) FILTER (WHERE selected_action = 'NO_ACTION')
                AS no_action_customers,
            count(*) FILTER (WHERE selected_action = 'CROSS_SELL')
                AS cross_sell_recommendations,
            count(*) FILTER (WHERE selected_action = 'UPSELL')
                AS upsell_recommendations,
            count(*) FILTER (WHERE selected_action = 'RETENTION_OUTREACH')
                AS retention_outreach_recommendations,
            count(*) FILTER (WHERE selected_action = 'COMPLAINT_RESOLUTION')
                AS complaint_resolution_actions,
            count(*) FILTER (
                WHERE selected_action IN (
                    'CROSS_SELL', 'UPSELL', 'RETENTION_OUTREACH'
                ) AND expected_value >= 0
            ) AS valid_expected_value_candidates,
            sum(expected_value) FILTER (
                WHERE selected_action IN (
                    'CROSS_SELL', 'UPSELL', 'RETENTION_OUTREACH'
                ) AND expected_value >= 0
            ) AS total_expected_value
        FROM latest_decisions
        """
    )[0]
    ev_analysis = query_rows(
        LATEST_CTE
        + """
        SELECT
            selected_action,
            count(*) AS customers,
            count(*) FILTER (WHERE expected_value = -1)
                AS sentinel_minus_one,
            count(*) FILTER (WHERE expected_value = 0) AS zero_value,
            count(*) FILTER (WHERE expected_value > 0) AS positive_value,
            sum(expected_value) FILTER (
                WHERE selected_action IN (
                    'CROSS_SELL', 'UPSELL', 'RETENTION_OUTREACH'
                ) AND expected_value >= 0
            ) AS valid_commercial_expected_value
        FROM latest_decisions
        GROUP BY selected_action
        ORDER BY selected_action
        """
    )
    versions = query_rows(
        """
        SELECT decision_version, source_reference, source_sha256,
               source_row_count, id_mapping_method, imported_at,
               as_of_date, decision_timestamp
        FROM nba_decision_imports
        ORDER BY imported_at DESC, decision_version DESC
        """
    )
    selected_distribution = _categorical_distribution("selected_action")
    selected_counts = {
        row["value"]: row["customers"] for row in selected_distribution
    }
    action_order = (
        "NO_ACTION",
        "CROSS_SELL",
        "UPSELL",
        "RETENTION_OUTREACH",
        "COMPLAINT_RESOLUTION",
    )
    selected_distribution = [
        {"value": action, "customers": selected_counts.get(action, 0)}
        for action in action_order
    ]
    return response(
        {
            "available": True,
            "status": "VERIFIED COMPLETE",
            "metrics": metrics,
            "selected_action_distribution": selected_distribution,
            "reason_distribution": _categorical_distribution("reason_code"),
            "recommended_channel_distribution": _categorical_distribution(
                "recommended_channel"
            ),
            "contact_frequency_distribution": _categorical_distribution(
                "contact_frequency_30d"
            ),
            "expected_value_analysis": ev_analysis,
            "filters": {
                "lifecycle_status": [
                    row["value"]
                    for row in query_rows(
                        LATEST_CTE
                        + """
                        SELECT DISTINCT lifecycle_status AS value
                        FROM latest_decisions
                        ORDER BY value
                        """
                    )
                ],
                "clv_tier": [
                    row["value"]
                    for row in query_rows(
                        LATEST_CTE
                        + """
                        SELECT DISTINCT clv_tier AS value
                        FROM latest_decisions
                        ORDER BY value
                        """
                    )
                ],
                "selected_action": action_order,
                "reason_code": [
                    row["value"]
                    for row in _categorical_distribution("reason_code")
                ],
                "recommended_channel": [
                    row["value"]
                    for row in _categorical_distribution("recommended_channel")
                ],
                "contact_frequency_30d": [
                    row["value"]
                    for row in _categorical_distribution("contact_frequency_30d")
                ],
            },
            "decision_versions": versions,
            "contact_policy": {
                "status": "NOT_AVAILABLE",
                "reason": (
                    "Consent records are cross-checked by channel, but no "
                    "approved shared contact-policy evaluator is available. "
                    "A zero contact frequency or recorded consent does not "
                    "authorize outreach."
                ),
            },
            "contact_frequency_validation": {
                "status": "UNVERIFIED",
                "source": "campaign_history_30d",
                "reason": (
                    "The CSV has no decision timestamp or as-of date, so the "
                    "30-day window cannot be reconciled to campaign_history "
                    "without inventing a reference date."
                ),
            },
            "consent_cross_check": {
                "status": "CURRENT_SNAPSHOT_ONLY",
                "source": "customer_consents",
                "reason": (
                    "Recommended-channel consent is shown from the current "
                    "consent snapshot. It is not proof of consent at decision "
                    "time or contact-policy authorization."
                ),
            },
            "complaint_cross_check": {
                "status": "CURRENT_SNAPSHOT_ONLY",
                "source": "complaints",
                "reason": (
                    "Complaint IDs are shown only when a current In Progress "
                    "ticket maps to the approved CRM customer ID. The source "
                    "complaint restriction remains in force without a mapped ID."
                ),
            },
            "workflow": "Approval, execution, and outcome records are kept in the decision workflow store (/api/workflow).",
            "execution_tracking_status": "MISSING"
            if not query_rows(
                """
                SELECT count(*) AS present
                FROM information_schema.tables
                WHERE table_schema = 'main'
                  AND table_name = 'nba_decision_executions'
                """
            )[0]["present"]
            else "AVAILABLE_EMPTY_OR_POPULATED",
            "outcome_tracking_status": "MISSING"
            if not query_rows(
                """
                SELECT count(*) AS present
                FROM information_schema.tables
                WHERE table_schema = 'main'
                  AND table_name = 'nba_decision_outcomes'
                """
            )[0]["present"]
            else "AVAILABLE_EMPTY_OR_POPULATED",
        },
        "Latest source decision per mapped CRM customer; this is not execution or propensity data.",
    )


def _decision_filters(
    *,
    lifecycle_status: str | None,
    clv_tier: str | None,
    selected_action: str | None,
    reason_code: str | None,
    recommended_channel: str | None,
    contact_frequency: int | None,
    search: str | None,
) -> tuple[str, list[Any]]:
    predicates: list[str] = []
    parameters: list[Any] = []
    for column, value in (
        ("lifecycle_status", lifecycle_status),
        ("clv_tier", clv_tier),
        ("selected_action", selected_action),
        ("reason_code", reason_code),
        ("recommended_channel", recommended_channel),
        ("contact_frequency_30d", contact_frequency),
    ):
        if value is not None:
            predicates.append(f"d.{column} = ?")
            parameters.append(value)
    if search:
        predicates.append(
            "(d.golden_customer_id ILIKE ? OR d.crm_customer_id ILIKE ? "
            "OR d.reason_detail ILIKE ?)"
        )
        pattern = f"%{search}%"
        parameters.extend((pattern, pattern, pattern))
    return (
        (" WHERE " + " AND ".join(predicates)) if predicates else "",
        parameters,
    )


def _attach_contact_context(
    rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    customer_ids = list(dict.fromkeys(row["crm_customer_id"] for row in rows))
    crm_golden_ids = get_golden_customer_id_map(customer_ids)
    consent_fields = {
        "Email": "consent_email",
        "WhatsApp": "consent_whatsapp",
        "SMS": "consent_sms",
        "Push Notification": "consent_push",
    }
    for row in rows:
        row["crm_golden_customer_id"] = crm_golden_ids.get(
            row["crm_customer_id"]
        )
        channel_consent = row.pop("consent_for_recommended_channel", None)
        consent_record_count = row.pop("consent_record_count", 0)
        if row["recommended_channel"] not in consent_fields:
            row["channel_consent_status"] = "NOT_APPLICABLE"
        elif consent_record_count == 0:
            row["channel_consent_status"] = "RECORD_MISSING"
        elif consent_record_count > 1:
            row["channel_consent_status"] = "RECORD_AMBIGUOUS"
        elif channel_consent is True:
            row["channel_consent_status"] = "CONSENT_RECORDED_TRUE"
        elif channel_consent is False:
            row["channel_consent_status"] = "CONSENT_RECORDED_FALSE"
        else:
            row["channel_consent_status"] = "CONSENT_UNKNOWN"

        row["action_classification"] = (
            "NO_ACTION"
            if row["selected_action"] == "NO_ACTION"
            else "SERVICE_RESOLUTION"
            if row["selected_action"] == "COMPLAINT_RESOLUTION"
            else "SELECTED_ACTION"
        )
        row["reason_explanation"] = REASON_EXPLANATIONS.get(
            row["reason_code"], "No approved explanation is available."
        )
        row["contact_policy_status"] = "NOT_AVAILABLE"
        row["contact_policy_reason"] = (
            "No approved contact-policy evaluator is available. This decision, "
            "the recommended channel, recorded consent, and contact frequency "
            "do not authorize outreach."
        )
        row["complaint_restriction"] = (
            row["reason_code"] == "OPEN_SEVERE_COMPLAINT"
            and row["selected_action"] == "COMPLAINT_RESOLUTION"
        )
        row["complaint_restriction_reason"] = (
            "Source reason OPEN_SEVERE_COMPLAINT requires complaint handling; "
            "do not send a retention or promotional campaign."
            if row["complaint_restriction"]
            else None
        )
        row["complaint_ids"] = row.pop("open_complaint_ids") or []
    return rows


def get_decisions(
    *,
    lifecycle_status: str | None,
    clv_tier: str | None,
    selected_action: str | None,
    reason_code: str | None,
    recommended_channel: str | None,
    contact_frequency: int | None,
    search: str | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    if not _nba_tables_available():
        return response(
            {**TABLE_MISSING, "items": [], "total": 0},
            "NBA decision source is unavailable.",
            status="PARTIAL",
        )
    where, parameters = _decision_filters(
        lifecycle_status=lifecycle_status,
        clv_tier=clv_tier,
        selected_action=selected_action,
        reason_code=reason_code,
        recommended_channel=recommended_channel,
        contact_frequency=contact_frequency,
        search=search,
    )
    joins = """
        FROM latest_decisions AS d
        LEFT JOIN (
            SELECT
                customer_id,
                count(*) AS consent_record_count,
                CASE WHEN count(*) = 1 THEN max(consent_email) END AS consent_email,
                CASE WHEN count(*) = 1 THEN max(consent_sms) END AS consent_sms,
                CASE WHEN count(*) = 1 THEN max(consent_whatsapp) END
                    AS consent_whatsapp,
                CASE WHEN count(*) = 1 THEN max(consent_push) END AS consent_push
            FROM customer_consents
            GROUP BY customer_id
        ) AS consent ON consent.customer_id = d.crm_customer_id
        LEFT JOIN (
            SELECT customer_id,
                   list(ticket_id ORDER BY ticket_id)
                       FILTER (WHERE status = 'In Progress') AS open_complaint_ids
            FROM complaints
            GROUP BY customer_id
        ) AS complaints ON complaints.customer_id = d.crm_customer_id
    """
    total = int(
        query_rows(
            LATEST_CTE + "SELECT count(*) AS total " + joins + where,
            parameters,
        )[0]["total"]
    )
    consent_case = """
        CASE d.recommended_channel
            WHEN 'Email' THEN consent.consent_email
            WHEN 'WhatsApp' THEN consent.consent_whatsapp
            WHEN 'SMS' THEN consent.consent_sms
            WHEN 'Push Notification' THEN consent.consent_push
            ELSE NULL
        END
    """
    rows = query_rows(
        LATEST_CTE
        + """
        SELECT
            d.decision_id,
            d.golden_customer_id,
            d.crm_customer_id,
            d.lifecycle_status,
            d.clv_tier,
            d.contact_frequency_30d,
            d.contact_source,
            d.selected_action,
            d.reason_code,
            d.reason_detail,
            d.expected_value,
            d.recommended_channel,
            d.decision_version,
            d.as_of_date,
            d.decision_timestamp,
            d.source_reference,
            d.source_sha256,
            consent.consent_record_count,
            {consent_case} AS consent_for_recommended_channel,
            complaints.open_complaint_ids
        """
        .format(consent_case=consent_case)
        + joins
        + where
        + " ORDER BY d.golden_customer_id LIMIT ? OFFSET ?",
        parameters + [limit, offset],
    )
    return response(
        {
            "items": _attach_contact_context(rows),
            "total": total,
            "limit": limit,
            "offset": offset,
        },
        "Filtered NBA decision records; no decision is represented as executed.",
    )


def get_customer_decision(customer_id: str) -> dict[str, Any]:
    if not _nba_tables_available():
        return {
            "status": "MISSING",
            "selected_action": None,
            "reason_code": None,
            "reason_detail": None,
            "expected_value": None,
            "recommended_channel": None,
            "contact_frequency_30d": None,
            "lifecycle_status": None,
            "clv_tier": None,
            "decision_version": None,
            "as_of_date": None,
            "decision_timestamp": None,
            "reason": TABLE_MISSING["reason"],
        }
    rows = query_rows(
        LATEST_CTE
        + """
        SELECT golden_customer_id, lifecycle_status, clv_tier,
               contact_frequency_30d, selected_action, reason_code,
               reason_detail, expected_value, recommended_channel,
               decision_version, as_of_date, decision_timestamp,
               source_reference
        FROM latest_decisions
        WHERE crm_customer_id = ?
        """,
        [customer_id],
    )
    if not rows:
        return {
            "status": "NOT_AVAILABLE",
            "selected_action": None,
            "reason_code": None,
            "reason_detail": None,
            "expected_value": None,
            "recommended_channel": None,
            "contact_frequency_30d": None,
            "lifecycle_status": None,
            "clv_tier": None,
            "decision_version": None,
            "as_of_date": None,
            "decision_timestamp": None,
            "reason": (
                "No NBA decision is mapped to this CRM customer in the "
                "available source version."
            ),
        }
    decision = rows[0]
    crm_golden_ids = get_golden_customer_id_map([customer_id])
    return {
        **decision,
        "crm_golden_customer_id": crm_golden_ids.get(customer_id),
        "status": "VERIFIED COMPLETE",
        "decision_type": "SELECTED_ACTION_OUTPUT_NOT_PROPENSITY",
        "reason": REASON_EXPLANATIONS.get(decision["reason_code"]),
    }


def get_customer_history(golden_customer_id: str) -> dict[str, Any]:
    if not _nba_tables_available():
        return response(
            {**TABLE_MISSING, "items": []},
            "NBA decision source is unavailable.",
            status="PARTIAL",
        )
    items = query_rows(
        """
        SELECT decision_id, golden_customer_id, crm_customer_id,
               selected_action, reason_code, expected_value,
               decision_version, decision_timestamp, as_of_date,
               source_reference, source_sha256, imported_at
        FROM nba_decisions_v2
        WHERE golden_customer_id = ?
        ORDER BY imported_at DESC, decision_version DESC
        """,
        [golden_customer_id],
    )
    return response(
        {
            "golden_customer_id": golden_customer_id,
            "items": items,
            "total": len(items),
        },
        "Decision versions are source records, not execution or outcome history.",
    )


def get_tracking(decision_id: str) -> dict[str, Any]:
    if not _nba_tables_available():
        raise HTTPException(status_code=503, detail=TABLE_MISSING["reason"])
    decision = query_rows(
        """
        SELECT decision_id, golden_customer_id, selected_action,
               reason_code, decision_version, decision_timestamp,
               source_reference
        FROM nba_decisions_v2
        WHERE decision_id = ?
        """,
        [decision_id],
    )
    if not decision:
        raise HTTPException(status_code=404, detail="NBA decision not found.")
    executions = query_rows(
        """
        SELECT execution_id, decision_id, execution_status,
               execution_channel, execution_timestamp, executed_by
        FROM nba_decision_executions
        WHERE decision_id = ?
        ORDER BY execution_timestamp DESC NULLS LAST, execution_id
        """,
        [decision_id],
    )
    outcomes = query_rows(
        """
        SELECT outcome_id, decision_id, outcome_status, outcome_timestamp,
               related_transaction_id, actual_revenue, outcome_notes
        FROM nba_decision_outcomes
        WHERE decision_id = ?
        ORDER BY outcome_timestamp DESC NULLS LAST, outcome_id
        """,
        [decision_id],
    )
    from services.decision_workflow_service import get_decision_tracking

    workflow_state = get_decision_tracking(decision_id)
    executions = executions + workflow_state["executions"]
    outcomes = outcomes + workflow_state["outcomes"]
    return response(
        {
            "decision": decision[0],
            "approvals": workflow_state["approvals"],
            "campaigns": workflow_state["campaigns"],
            "executions": executions,
            "execution_status": "AVAILABLE" if executions else "MISSING",
            "outcomes": outcomes,
            "outcome_status": "AVAILABLE" if outcomes else "MISSING",
        },
        "Expected value is not actual revenue; only recorded execution and outcome rows are returned.",
    )
