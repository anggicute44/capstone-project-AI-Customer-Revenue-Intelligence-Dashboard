"""Provisional Golden IDs and audited, non-merging identity review."""

import json
from typing import Any

from fastapi import HTTPException

from database import query_rows
from identity_store import (
    count_golden_customer_ids,
    get_golden_customer_page,
    get_latest_identity_reviews,
    initialize_identity_store,
    record_identity_review,
    seed_golden_customer_ids,
)
import golden_ids
from schemas.identity_resolution import IdentityReviewRequest
from services.common import response


def initialize_golden_customer_ids() -> None:
    initialize_identity_store()
    rows = query_rows(
        "SELECT customer_id FROM crm_customers ORDER BY customer_id"
    )
    customer_ids = [row["customer_id"] for row in rows]
    if any(not isinstance(value, str) or not value.strip() for value in customer_ids):
        raise RuntimeError(
            "Golden IDs cannot be initialized because a CRM customer ID is missing."
        )
    if len(customer_ids) != len(set(customer_ids)):
        raise RuntimeError(
            "Golden IDs cannot be initialized because CRM customer IDs are not unique."
        )
    seed_golden_customer_ids(customer_ids)


def add_golden_identity_fields(
    customers: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    customer_ids = [customer["customer_id"] for customer in customers]
    identities = golden_ids.get_identity_map(customer_ids)
    for customer in customers:
        identity = identities.get(customer["customer_id"])
        if identity is None:
            raise RuntimeError(
                "A CRM customer is missing its Golden Customer ID."
            )
        customer["golden_customer_id"] = identity["golden_customer_id"]
        customer["identity_status"] = identity["identity_status"]
    return customers


def _identity_summary() -> dict[str, Any]:
    profile_rows = query_rows(
        """
        WITH identity_pairs AS MATERIALIZED (
            SELECT source_system, source_id,
                   count(DISTINCT customer_id) AS customer_count
            FROM customer_identities
            GROUP BY source_system, source_id
        ),
        duplicate_emails AS MATERIALIZED (
            SELECT lower(trim(email)) AS normalized_email
            FROM crm_customers
            WHERE email IS NOT NULL AND trim(email) <> ''
            GROUP BY lower(trim(email))
            HAVING count(DISTINCT customer_id) > 1
        ),
        duplicate_phones AS MATERIALIZED (
            SELECT regexp_replace(trim(phone), '[^0-9]', '', 'g') AS normalized_phone
            FROM crm_customers
            WHERE phone IS NOT NULL AND trim(phone) <> ''
            GROUP BY regexp_replace(trim(phone), '[^0-9]', '', 'g')
            HAVING count(DISTINCT customer_id) > 1
        )
        SELECT
            (SELECT count(*) FROM crm_customers) AS customer_records,
            (SELECT count(DISTINCT customer_id) FROM crm_customers) AS distinct_customer_ids,
            (SELECT count(*) FROM customer_identities) AS source_identity_rows,
            (SELECT count(DISTINCT source_system) FROM customer_identities) AS source_systems,
            (SELECT count(*) FROM customer_identities
             WHERE customer_id IS NULL OR trim(customer_id) = '') AS missing_identity_customer_ids,
            (SELECT count(*) FROM customer_identities
             WHERE source_system IS NULL OR trim(source_system) = '') AS missing_source_systems,
            (SELECT count(*) FROM customer_identities
             WHERE source_id IS NULL OR trim(source_id) = '') AS missing_source_ids,
            (SELECT count(*) FROM customer_identities i
             LEFT JOIN crm_customers c USING (customer_id)
             WHERE c.customer_id IS NULL) AS orphan_identity_rows,
            (SELECT count(*) FROM crm_customers c
             WHERE NOT EXISTS (
                 SELECT 1 FROM customer_identities i
                 WHERE i.customer_id = c.customer_id
             )) AS customers_without_identity,
            (SELECT count(*) FROM identity_pairs WHERE customer_count > 1) AS conflicting_source_keys,
            (SELECT count(*) FROM duplicate_emails) AS duplicate_email_groups,
            (SELECT count(*) FROM duplicate_phones) AS duplicate_phone_groups
        """
    )[0]
    if golden_ids.source_name() == "golden_customers.csv":
        team = query_rows(
            """
            SELECT
                count(*) AS golden_profiles,
                count(*) FILTER (WHERE identity_status = 'RESOLVED') AS resolved_profiles,
                count(*) FILTER (WHERE identity_status = 'PENDING_REVIEW') AS pending_profiles
            FROM golden_customer_map
            """
        )[0]
        return {
            **profile_rows,
            **team,
            "golden_id_source": "golden_customers.csv",
            "golden_id_status": "RESOLVED",
            "automatic_matching_enabled": True,
            "source_database_mutation_enabled": False,
        }
    return {
        **profile_rows,
        "golden_profiles": count_golden_customer_ids(),
        "golden_id_source": "provisional_sqlite",
        "golden_id_status": "PROVISIONAL",
        "automatic_matching_enabled": False,
        "source_database_mutation_enabled": False,
    }


def _mask(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    if "@" in text:
        name, _, domain = text.partition("@")
        return (name[:2] + "***@" + domain) if name else "***@" + domain
    digits = "".join(ch for ch in text if ch.isdigit())
    return ("***" + digits[-4:]) if digits else "***"


def get_team_resolution_summary() -> dict[str, Any] | None:
    """Link statistics and the pending review queue from the team output."""
    if golden_ids.source_name() != "golden_customers.csv":
        return None
    links = query_rows(
        """
        SELECT resolution_status, coalesce(match_method, '-') AS match_method,
               count(*) AS records,
               round(avg(match_confidence), 3) AS avg_confidence
        FROM identity_resolution_links
        GROUP BY ALL ORDER BY records DESC
        """
    )
    by_source = query_rows(
        """
        SELECT source_system,
               count(*) AS records,
               count(*) FILTER (WHERE resolution_status = 'LINKED') AS linked
        FROM identity_resolution_links
        GROUP BY source_system ORDER BY source_system
        """
    )
    queue = query_rows(
        """
        SELECT review_id, candidate_golden_id, candidate_customer_id,
               candidate_name, candidate_phone, candidate_email,
               other_customer_id, other_name, other_phone, other_email,
               match_score, match_reason, matching_attributes, status,
               CAST(created_at AS VARCHAR) AS created_at
        FROM identity_review_queue ORDER BY review_id
        """
    )
    from services.decision_workflow_service import identity_queue_decisions
    decisions = identity_queue_decisions()
    for item in queue:
        item["latest_decision"] = decisions.get(item["review_id"])
        for field in ("candidate_phone", "candidate_email", "other_phone", "other_email"):
            item[field] = _mask(item[field])
    linked_customers = query_rows(
        "SELECT linked_customer_count, count(*) AS golden_profiles "
        "FROM golden_customers GROUP BY 1 ORDER BY 1"
    )
    return {
        "source": "identity_resolution_all.csv, golden_customers.csv, identity_review_queue.csv",
        "link_status": links,
        "by_source_system": by_source,
        "linked_customer_distribution": linked_customers,
        "pending_review_queue": queue,
    }


def _team_golden_page(*, search: str | None, limit: int, offset: int):
    predicate = ""
    parameters: list[Any] = []
    if search and search.strip():
        predicate = "WHERE m.crm_customer_id ILIKE ? OR m.golden_customer_id ILIKE ?"
        pattern = f"%{search.strip()}%"
        parameters = [pattern, pattern]
    total = query_rows(
        f"SELECT count(*) AS total FROM golden_customer_map m {predicate}", parameters
    )[0]["total"]
    rows = query_rows(
        f"""
        SELECT m.golden_customer_id, m.crm_customer_id AS customer_id,
               m.identity_status AS status, m.linked_customer_count,
               (SELECT count(*) FROM identity_resolution_links l
                 WHERE l.golden_customer_id = m.golden_customer_id
                   AND l.resolution_status = 'LINKED') AS linked_source_records
        FROM golden_customer_map m {predicate}
        ORDER BY m.golden_customer_id LIMIT ? OFFSET ?
        """,
        [*parameters, limit, offset],
    )
    return rows, int(total)


def _conflict_rows(*, limit: int, offset: int) -> tuple[list[dict[str, Any]], int]:
    total = query_rows(
        """
        SELECT count(*) AS total
        FROM (
            SELECT source_system, source_id
            FROM customer_identities
            GROUP BY source_system, source_id
            HAVING count(DISTINCT customer_id) > 1
        ) conflicts
        """
    )[0]["total"]
    rows = query_rows(
        """
        SELECT source_system, source_id, count(*) AS source_rows,
               count(DISTINCT customer_id) AS customer_count,
               list(DISTINCT customer_id ORDER BY customer_id) AS customer_ids
        FROM customer_identities
        GROUP BY source_system, source_id
        HAVING count(DISTINCT customer_id) > 1
        ORDER BY source_system, source_id
        LIMIT ? OFFSET ?
        """,
        [limit, offset],
    )
    latest_reviews = get_latest_identity_reviews()
    for row in rows:
        key = (row["source_system"], row["source_id"])
        row["customer_ids"] = list(row["customer_ids"])
        row["latest_review"] = latest_reviews.get(key)
    return rows, int(total)


def get_identity_resolution(
    *,
    search: str | None,
    limit: int,
    offset: int,
    review_limit: int,
    review_offset: int,
) -> dict[str, Any]:
    summary = _identity_summary()
    team_summary = get_team_resolution_summary()
    if team_summary is not None:
        golden_profiles, golden_total = _team_golden_page(
            search=search, limit=limit, offset=offset
        )
    else:
        golden_profiles, golden_total = get_golden_customer_page(
            search=search,
            limit=limit,
            offset=offset,
        )
    for item in golden_profiles:
        item["identity_status"] = item.pop("status")
    customer_ids = [item["customer_id"] for item in golden_profiles]
    identity_counts: dict[str, dict[str, Any]] = {}
    if customer_ids:
        placeholders = ", ".join("?" for _ in customer_ids)
        identity_counts = {
            row["customer_id"]: row
            for row in query_rows(
                "SELECT customer_id, count(*) AS source_identity_count, "
                "count(DISTINCT source_system) AS source_system_count "
                "FROM customer_identities "
                f"WHERE customer_id IN ({placeholders}) GROUP BY customer_id",
                customer_ids,
            )
        }
    for item in golden_profiles:
        counts = identity_counts.get(item["customer_id"], {})
        item["source_identity_count"] = counts.get("source_identity_count", 0)
        item["source_system_count"] = counts.get("source_system_count", 0)

    review_items, review_total = _conflict_rows(
        limit=review_limit,
        offset=review_offset,
    )
    partial = (
        summary["conflicting_source_keys"] > 0
        or summary["duplicate_email_groups"] > 0
        or summary["duplicate_phone_groups"] > 0
        or summary["distinct_customer_ids"] != summary["customer_records"]
        or summary["golden_profiles"] != summary["customer_records"]
        or summary["missing_identity_customer_ids"] > 0
        or summary["missing_source_systems"] > 0
        or summary["missing_source_ids"] > 0
        or summary["orphan_identity_rows"] > 0
        or summary["customers_without_identity"] > 0
    )
    return response(
        {
            "summary": summary,
            "golden_profiles": {
                "items": golden_profiles,
                "total": golden_total,
                "limit": limit,
                "offset": offset,
            },
            "team_resolution": team_summary,
            "review_queue": {
                "items": review_items,
                "total": review_total,
                "limit": review_limit,
                "offset": review_offset,
            },
        },
        (
            "Golden IDs come from the team identity-resolution output (golden_customers.csv). "
            "Pending matches and source-key conflicts require CRM review; review decisions are audit records and do not rewrite source data."
            if team_summary is not None
            else "Golden IDs are provisional and one-to-one. Conflicts require CRM review; no review decision merges records or changes analytics."
        ),
        status="PARTIAL" if partial else "OK",
    )


def record_identity_review_decision(
    request: IdentityReviewRequest,
    *,
    reviewer_user_id: str,
) -> dict[str, Any]:
    current_customers = query_rows(
        """
        SELECT customer_id
        FROM customer_identities
        WHERE source_system = ? AND source_id = ?
        GROUP BY customer_id
        ORDER BY customer_id
        """,
        [request.source_system, request.source_id],
    )
    customer_ids = [row["customer_id"] for row in current_customers]
    if len(customer_ids) < 2:
        raise HTTPException(
            status_code=409,
            detail="This source identity is no longer an unresolved conflict.",
        )

    try:
        event, replayed = record_identity_review(
            request_id=str(request.request_id),
            source_system=request.source_system,
            source_id=request.source_id,
            customer_ids=customer_ids,
            decision=request.decision,
            reason=request.reason,
            reviewer_user_id=reviewer_user_id,
        )
    except ValueError as exception:
        raise HTTPException(status_code=409, detail=str(exception)) from exception

    event["customer_ids"] = json.loads(event.pop("customer_ids_json"))
    event["replayed"] = replayed
    return response(
        event,
        "Review recorded in the identity audit store only; source records and analytics were not changed.",
    )
