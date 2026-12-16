"""Decision workflow storage: approvals, executions, outcomes, campaigns,
experiment assignments, and an append-only audit log.

Kept in SQLite beside the auth and identity stores, so the DuckDB analytics
file stays read-only for the API.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import sqlite3
from typing import Any
from uuid import uuid4

from config import WORKFLOW_DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    event_id TEXT PRIMARY KEY,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    action TEXT NOT NULL,
    actor_user_id TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    detail_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_log (entity_type, entity_id, created_at);

CREATE TABLE IF NOT EXISTS nba_approvals (
    approval_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    decision_id TEXT NOT NULL,
    crm_customer_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('APPROVED', 'REJECTED')),
    reason TEXT NOT NULL,
    campaign_id TEXT,
    reviewer_user_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_nba_approvals_decision ON nba_approvals (decision_id, created_at);

CREATE TABLE IF NOT EXISTS nba_executions (
    execution_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    decision_id TEXT NOT NULL,
    crm_customer_id TEXT NOT NULL,
    execution_status TEXT NOT NULL CHECK (execution_status IN ('EXECUTED', 'BLOCKED')),
    execution_channel TEXT NOT NULL,
    selected_action TEXT NOT NULL,
    policy_json TEXT NOT NULL,
    campaign_id TEXT,
    executed_by TEXT NOT NULL,
    execution_timestamp TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_nba_exec_decision ON nba_executions (decision_id);
CREATE INDEX IF NOT EXISTS idx_nba_exec_customer ON nba_executions (crm_customer_id, execution_timestamp);

CREATE TABLE IF NOT EXISTS nba_outcomes (
    outcome_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    decision_id TEXT NOT NULL,
    outcome_status TEXT NOT NULL CHECK (
        outcome_status IN ('ACCEPTED', 'REJECTED', 'IGNORED', 'OPT_OUT')
    ),
    related_transaction_id TEXT,
    actual_revenue REAL,
    notes TEXT,
    recorded_by TEXT NOT NULL,
    outcome_timestamp TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_nba_outcomes_decision ON nba_outcomes (decision_id);

CREATE TABLE IF NOT EXISTS campaigns (
    campaign_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    objective TEXT NOT NULL,
    message TEXT NOT NULL,
    offer TEXT,
    target_json TEXT NOT NULL,
    max_audience INTEGER NOT NULL,
    control_share REAL NOT NULL CHECK (control_share >= 0 AND control_share <= 0.5),
    random_seed INTEGER NOT NULL,
    measurement_start TEXT,
    measurement_end TEXT,
    status TEXT NOT NULL CHECK (
        status IN ('DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED', 'LAUNCHED', 'COMPLETED', 'CANCELLED')
    ),
    created_by TEXT NOT NULL,
    created_by_role TEXT NOT NULL,
    submitted_by TEXT,
    reviewed_by TEXT,
    review_comment TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    submitted_at TEXT,
    reviewed_at TEXT,
    launched_at TEXT
);

CREATE TABLE IF NOT EXISTS campaign_audience (
    campaign_id TEXT NOT NULL,
    decision_id TEXT NOT NULL,
    crm_customer_id TEXT NOT NULL,
    golden_customer_id TEXT,
    selected_action TEXT NOT NULL,
    recommended_channel TEXT NOT NULL,
    expected_value REAL,
    arm TEXT NOT NULL CHECK (arm IN ('TREATMENT', 'CONTROL')),
    PRIMARY KEY (campaign_id, decision_id)
);
CREATE INDEX IF NOT EXISTS idx_campaign_audience_decision ON campaign_audience (decision_id);

-- CRM hands a list of at-risk customers to Marketing. CRM does not run
-- campaigns; Marketing turns the list into a campaign.
CREATE TABLE IF NOT EXISTS risk_lists (
    list_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    note TEXT,
    customers_json TEXT NOT NULL,
    criteria_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('OPEN', 'USED', 'CLOSED')),
    campaign_id TEXT,
    created_by TEXT NOT NULL,
    created_by_role TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

GOVERNANCE_SCHEMA = """
CREATE TABLE IF NOT EXISTS decision_overrides (
    override_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    decision_id TEXT NOT NULL,
    original_action TEXT NOT NULL,
    original_channel TEXT,
    new_action TEXT NOT NULL,
    new_channel TEXT,
    reason_code TEXT NOT NULL,
    note TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('APPLIED', 'REFUSED')),
    blocked_by TEXT,
    overridden_by TEXT NOT NULL,
    overridden_role TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_overrides_decision ON decision_overrides (decision_id, created_at);

CREATE TABLE IF NOT EXISTS campaign_messages (
    campaign_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    content TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('GENERATED_DRAFT', 'DRAFT', 'APPROVED', 'REJECTED', 'BLOCKED')),
    source TEXT NOT NULL,
    fact_package_json TEXT,
    blocked_terms_json TEXT NOT NULL DEFAULT '[]',
    created_by TEXT NOT NULL,
    created_role TEXT NOT NULL,
    created_at TEXT NOT NULL,
    reviewed_by TEXT,
    reviewed_at TEXT,
    review_note TEXT,
    PRIMARY KEY (campaign_id, version)
);

CREATE TABLE IF NOT EXISTS incentive_escalations (
    campaign_id TEXT PRIMARY KEY,
    discount_pct REAL NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED')),
    requested_by TEXT NOT NULL,
    requested_role TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    decided_by TEXT,
    decided_role TEXT,
    decided_at TEXT,
    note TEXT
);

CREATE TABLE IF NOT EXISTS model_registry (
    model_id TEXT PRIMARY KEY,
    model_type TEXT NOT NULL,
    version TEXT NOT NULL,
    algorithm TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('TRAINED', 'EVALUATED', 'PENDING_VALIDATION', 'ACTIVE',
                                           'REJECTED', 'SUSPENDED', 'RETIRED')),
    outcome_window_days INTEGER,
    author_role TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    validated_by TEXT,
    validated_role TEXT,
    status_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS monitoring_runs (
    run_id TEXT PRIMARY KEY,
    model_id TEXT NOT NULL,
    result_json TEXT NOT NULL,
    alerts INTEGER NOT NULL,
    run_by TEXT NOT NULL,
    run_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feature_registry (
    feature_name TEXT NOT NULL,
    version INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('DRAFT', 'ACTIVE', 'DEPRECATED', 'REJECTED')),
    entity TEXT NOT NULL,
    dtype TEXT NOT NULL,
    definition TEXT NOT NULL,
    data_source TEXT NOT NULL,
    calculation TEXT NOT NULL,
    time_window TEXT NOT NULL,
    missing_treatment TEXT NOT NULL,
    allowed_use TEXT NOT NULL,
    owner TEXT NOT NULL,
    created_at TEXT NOT NULL,
    activated_at TEXT,
    PRIMARY KEY (feature_name, version)
);

CREATE TABLE IF NOT EXISTS restricted_attributes (
    term TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    added_by TEXT NOT NULL,
    added_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS policy_rules (
    rule_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    rule_type TEXT NOT NULL CHECK (rule_type IN ('ELIGIBILITY', 'EXCLUSION', 'CONTACT_POLICY')),
    scope TEXT NOT NULL,
    condition_text TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('DRAFT', 'ACTIVE', 'RETIRED', 'REJECTED')),
    enforced_by TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (rule_id, version)
);

CREATE TABLE IF NOT EXISTS quality_acknowledgements (
    ack_id TEXT PRIMARY KEY,
    metric TEXT NOT NULL,
    observed TEXT NOT NULL,
    reason TEXT NOT NULL,
    acknowledged_by TEXT NOT NULL,
    acknowledged_role TEXT NOT NULL,
    acknowledged_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customer_access_log (
    access_id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id TEXT NOT NULL,
    view TEXT NOT NULL,
    purpose_code TEXT NOT NULL,
    viewed_by TEXT NOT NULL,
    viewed_role TEXT NOT NULL,
    viewed_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS access_log_no_update BEFORE UPDATE ON customer_access_log
BEGIN SELECT RAISE(ABORT, 'access log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS access_log_no_delete BEFORE DELETE ON customer_access_log
BEGIN SELECT RAISE(ABORT, 'access log is append-only'); END;

CREATE TABLE IF NOT EXISTS revenue_adjustments (
    adjustment_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    transaction_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    gross_revenue REAL NOT NULL,
    adjustment_amount REAL NOT NULL,
    reason TEXT NOT NULL,
    reversed INTEGER NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS identity_merges (
    merge_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    surviving_id TEXT NOT NULL,
    absorbed_id TEXT NOT NULL,
    before_image_json TEXT NOT NULL,
    before_hash TEXT NOT NULL,
    consent_resolution_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('MERGED', 'UNMERGED')),
    reason TEXT NOT NULL,
    performed_by TEXT NOT NULL,
    performed_at TEXT NOT NULL,
    unmerged_by TEXT,
    unmerged_at TEXT,
    restored_hash TEXT
);
"""

IDENTITY_SCHEMA = """
CREATE TABLE IF NOT EXISTS identity_resolutions (
    crm_customer_id TEXT PRIMARY KEY,
    review_id TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('SAME_PERSON', 'DIFFERENT_PERSON')),
    golden_customer_id TEXT NOT NULL,
    match_confidence REAL NOT NULL,
    reason TEXT NOT NULL,
    decided_by TEXT NOT NULL,
    decided_role TEXT NOT NULL,
    decided_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customer_rescores (
    rescore_id TEXT PRIMARY KEY,
    golden_customer_id TEXT NOT NULL,
    crm_customer_ids TEXT NOT NULL,
    prediction_date TEXT NOT NULL,
    model_versions TEXT NOT NULL,
    result_json TEXT NOT NULL,
    trigger TEXT NOT NULL,
    review_id TEXT,
    actor_user_id TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS customer_rescores_golden ON customer_rescores (golden_customer_id, created_at);

CREATE TABLE IF NOT EXISTS product_catalog_extra (
    item_id TEXT PRIMARY KEY,
    item_type TEXT NOT NULL CHECK (item_type IN ('PRODUCT', 'SERVICE')),
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price INTEGER NOT NULL,
    is_active INTEGER NOT NULL,
    created_by TEXT NOT NULL,
    created_role TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stock_movements (
    movement_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    item_id TEXT NOT NULL,
    movement_type TEXT NOT NULL CHECK (movement_type IN ('SET', 'IN', 'OUT')),
    quantity INTEGER NOT NULL,
    stock_after INTEGER NOT NULL,
    reason TEXT NOT NULL,
    actor_user_id TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS product_status_changes (
    item_id TEXT NOT NULL,
    is_active INTEGER NOT NULL,
    reason TEXT NOT NULL,
    actor_user_id TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- Relationship-Manager call queue: treatment customers whose NBA action is a
-- retention call are handed to Sales / RM instead of receiving the campaign
-- message. Control customers never get a task.
CREATE TABLE IF NOT EXISTS rm_tasks (
    task_id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL,
    decision_id TEXT NOT NULL,
    crm_customer_id TEXT NOT NULL,
    golden_customer_id TEXT,
    action_id TEXT NOT NULL,
    expected_value REAL,
    incentive_value REAL,
    status TEXT NOT NULL CHECK (status IN ('OPEN', 'NO_ANSWER', 'CONTACTED')),
    result TEXT CHECK (result IS NULL OR result IN ('INTERESTED', 'NOT_INTERESTED', 'COMPLAINT', 'DO_NOT_CONTACT')),
    note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    updated_by TEXT,
    updated_role TEXT,
    UNIQUE (campaign_id, decision_id)
);
CREATE INDEX IF NOT EXISTS idx_rm_tasks_status ON rm_tasks (status, expected_value);
"""

# Columns added after the first release; added in place on older databases.
CAMPAIGN_COLUMNS = {
    "fact_package_json": "TEXT",
    "message_version": "INTEGER",
    "source": "TEXT NOT NULL DEFAULT 'NBA_FILTER'",
    "risk_list_id": "TEXT",
    "message_status": "TEXT NOT NULL DEFAULT 'MANUAL'",
    "message_source": "TEXT",
    "message_variants_json": "TEXT",
    "message_reviewed_by": "TEXT",
    "message_reviewed_at": "TEXT",
    "message_review_comment": "TEXT",
}


def _migrate(conn: sqlite3.Connection) -> None:
    present = {row[1] for row in conn.execute("PRAGMA table_info(campaigns)").fetchall()}
    for column, ddl in CAMPAIGN_COLUMNS.items():
        if column not in present:
            conn.execute(f"ALTER TABLE campaigns ADD COLUMN {column} {ddl}")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


_initialized_paths: set[str] = set()


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    WORKFLOW_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(WORKFLOW_DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    if str(WORKFLOW_DB_PATH) not in _initialized_paths:
        conn.executescript(SCHEMA)
        conn.executescript(GOVERNANCE_SCHEMA)
        conn.executescript(IDENTITY_SCHEMA)
        _migrate(conn)
        conn.commit()
        _initialized_paths.add(str(WORKFLOW_DB_PATH))
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize_workflow_store() -> None:
    with connection():
        pass


def new_id() -> str:
    return uuid4().hex


def audit(
    conn: sqlite3.Connection,
    *,
    entity_type: str,
    entity_id: str,
    action: str,
    actor_user_id: str,
    actor_role: str,
    detail: dict[str, Any] | None = None,
) -> str:
    event_id = new_id()
    conn.execute(
        "INSERT INTO audit_log VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            event_id,
            entity_type,
            entity_id,
            action,
            actor_user_id,
            actor_role,
            json.dumps(detail or {}, default=str, separators=(",", ":")),
            now_iso(),
        ),
    )
    return event_id


def rows(conn: sqlite3.Connection, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    return [dict(row) for row in conn.execute(sql, tuple(params)).fetchall()]


def latest_approvals(decision_ids: Sequence[str]) -> dict[str, dict[str, Any]]:
    ids = list(dict.fromkeys(decision_ids))
    if not ids:
        return {}
    result: dict[str, dict[str, Any]] = {}
    with connection() as conn:
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            placeholders = ", ".join("?" for _ in chunk)
            for row in rows(
                conn,
                f"""
                SELECT * FROM (
                    SELECT a.*, row_number() OVER (
                        PARTITION BY decision_id ORDER BY created_at DESC, approval_id DESC
                    ) AS rn
                    FROM nba_approvals a WHERE decision_id IN ({placeholders})
                ) WHERE rn = 1
                """,
                chunk,
            ):
                row.pop("rn", None)
                result[row["decision_id"]] = row
    return result


def executions_for(decision_ids: Sequence[str]) -> dict[str, list[dict[str, Any]]]:
    ids = list(dict.fromkeys(decision_ids))
    result: dict[str, list[dict[str, Any]]] = {}
    if not ids:
        return result
    with connection() as conn:
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            placeholders = ", ".join("?" for _ in chunk)
            for row in rows(
                conn,
                f"SELECT * FROM nba_executions WHERE decision_id IN ({placeholders}) "
                "ORDER BY execution_timestamp DESC",
                chunk,
            ):
                row["policy"] = json.loads(row.pop("policy_json"))
                result.setdefault(row["decision_id"], []).append(row)
    return result


def control_arm_decisions(decision_ids: Sequence[str]) -> dict[str, str]:
    """decision_id -> campaign_id for decisions held out in an active campaign."""
    ids = list(dict.fromkeys(decision_ids))
    result: dict[str, str] = {}
    if not ids:
        return result
    with connection() as conn:
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            placeholders = ", ".join("?" for _ in chunk)
            for row in rows(
                conn,
                f"""
                SELECT a.decision_id, a.campaign_id FROM campaign_audience a
                JOIN campaigns c USING (campaign_id)
                WHERE a.arm = 'CONTROL'
                  AND c.status IN ('SUBMITTED', 'APPROVED', 'LAUNCHED')
                  AND a.decision_id IN ({placeholders})
                """,
                chunk,
            ):
                result[row["decision_id"]] = row["campaign_id"]
    return result


def campaign_membership(customer_ids: Sequence[str]) -> dict[str, str]:
    """crm_customer_id -> campaign_id for customers already in an active campaign."""
    ids = list(dict.fromkeys(customer_ids))
    result: dict[str, str] = {}
    if not ids:
        return result
    with connection() as conn:
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            placeholders = ", ".join("?" for _ in chunk)
            for row in rows(
                conn,
                f"""
                SELECT a.crm_customer_id, a.campaign_id FROM campaign_audience a
                JOIN campaigns c USING (campaign_id)
                WHERE c.status IN ('SUBMITTED', 'APPROVED', 'LAUNCHED')
                  AND a.crm_customer_id IN ({placeholders})
                """,
                chunk,
            ):
                result[row["crm_customer_id"]] = row["campaign_id"]
    return result


def recent_commercial_contacts(customer_ids: Sequence[str], since_iso: str) -> dict[str, int]:
    ids = list(dict.fromkeys(customer_ids))
    result: dict[str, int] = {}
    if not ids:
        return result
    with connection() as conn:
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            placeholders = ", ".join("?" for _ in chunk)
            for row in rows(
                conn,
                f"""
                SELECT crm_customer_id, count(*) AS contacts FROM nba_executions
                WHERE execution_status = 'EXECUTED'
                  AND selected_action IN ('CROSS_SELL', 'UPSELL', 'RETENTION_OUTREACH')
                  AND execution_timestamp >= ?
                  AND crm_customer_id IN ({placeholders})
                GROUP BY crm_customer_id
                """,
                [since_iso, *chunk],
            ):
                result[row["crm_customer_id"]] = int(row["contacts"])
    return result


def latest_overrides(decision_ids: Sequence[str]) -> dict[str, dict[str, Any]]:
    """Latest applied human override per decision (FR-NBA-005)."""
    ids = list(dict.fromkeys(decision_ids))
    result: dict[str, dict[str, Any]] = {}
    if not ids:
        return result
    with connection() as conn:
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            placeholders = ", ".join("?" for _ in chunk)
            for row in rows(conn, f"SELECT * FROM decision_overrides WHERE status = 'APPLIED' "
                                  f"AND decision_id IN ({placeholders}) ORDER BY created_at", chunk):
                result[row["decision_id"]] = row
    return result


def manual_identity_resolutions() -> dict[str, dict[str, Any]]:
    """crm_customer_id -> manual identity decision (FR-IDR-002)."""
    try:
        with connection() as conn:
            return {r["crm_customer_id"]: r for r in rows(conn, "SELECT * FROM identity_resolutions")}
    except sqlite3.Error:
        return {}
