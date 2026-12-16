"""Persistent Golden ID and review audit storage, separate from source analytics."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import sqlite3
from collections.abc import Iterator, Sequence
from uuid import uuid4

from config import IDENTITY_DB_PATH


@contextmanager
def _connection() -> Iterator[sqlite3.Connection]:
    IDENTITY_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(IDENTITY_DB_PATH), timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_identity_store() -> None:
    with _connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS golden_customer_ids (
                golden_customer_id TEXT PRIMARY KEY,
                customer_id TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL CHECK (status = 'PROVISIONAL'),
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS identity_review_events (
                review_event_id TEXT PRIMARY KEY,
                request_id TEXT NOT NULL UNIQUE,
                source_system TEXT NOT NULL,
                source_id TEXT NOT NULL,
                customer_ids_json TEXT NOT NULL,
                decision TEXT NOT NULL CHECK (
                    decision IN (
                        'confirmed_same_customer',
                        'confirmed_distinct_customers',
                        'source_key_reused',
                        'unable_to_determine'
                    )
                ),
                reason TEXT NOT NULL,
                reviewer_user_id TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_identity_review_events_source
            ON identity_review_events (source_system, source_id, created_at)
            """
        )


def seed_golden_customer_ids(customer_ids: Sequence[str]) -> int:
    now = datetime.now(timezone.utc).isoformat()
    values = [
        (str(uuid4()), customer_id, "PROVISIONAL", now)
        for customer_id in customer_ids
    ]
    with _connection() as connection:
        connection.executemany(
            """
            INSERT OR IGNORE INTO golden_customer_ids (
                golden_customer_id,
                customer_id,
                status,
                created_at
            )
            VALUES (?, ?, ?, ?)
            """,
            values,
        )
        row = connection.execute(
            "SELECT count(*) AS total FROM golden_customer_ids"
        ).fetchone()
    return int(row["total"])


def get_golden_customer_id_map(customer_ids: Sequence[str]) -> dict[str, str]:
    if not customer_ids:
        return {}
    placeholders = ", ".join("?" for _ in customer_ids)
    with _connection() as connection:
        rows = connection.execute(
            "SELECT customer_id, golden_customer_id FROM golden_customer_ids "
            f"WHERE customer_id IN ({placeholders})",
            tuple(customer_ids),
        ).fetchall()
    return {
        row["customer_id"]: row["golden_customer_id"]
        for row in rows
    }


def get_golden_customer_record(golden_customer_id: str) -> dict[str, str] | None:
    with _connection() as connection:
        row = connection.execute(
            """
            SELECT golden_customer_id, customer_id, status, created_at
            FROM golden_customer_ids
            WHERE golden_customer_id = ?
            """,
            (golden_customer_id,),
        ).fetchone()
    return dict(row) if row is not None else None


def count_golden_customer_ids() -> int:
    with _connection() as connection:
        row = connection.execute(
            "SELECT count(*) AS total FROM golden_customer_ids"
        ).fetchone()
    return int(row["total"])


def get_golden_customer_page(
    *,
    search: str | None,
    limit: int,
    offset: int,
) -> tuple[list[dict[str, object]], int]:
    search_value = search.strip() if search else None
    predicate = "WHERE instr(lower(customer_id), lower(?)) > 0" if search_value else ""
    parameters: tuple[object, ...] = (search_value,) if search_value else ()
    with _connection() as connection:
        total = connection.execute(
            f"SELECT count(*) AS total FROM golden_customer_ids {predicate}",
            parameters,
        ).fetchone()["total"]
        rows = connection.execute(
            """
            SELECT golden_customer_id, customer_id, status, created_at
            FROM golden_customer_ids
            """
            + (predicate + " " if predicate else "")
            + "ORDER BY customer_id LIMIT ? OFFSET ?",
            (*parameters, limit, offset),
        ).fetchall()
    return [dict(row) for row in rows], int(total)


def get_latest_identity_reviews() -> dict[tuple[str, str], dict[str, object]]:
    with _connection() as connection:
        rows = connection.execute(
            """
            SELECT source_system, source_id, decision, reason,
                   reviewer_user_id, created_at
            FROM (
                SELECT source_system, source_id, decision, reason,
                       reviewer_user_id, created_at,
                       row_number() OVER (
                           PARTITION BY source_system, source_id
                           ORDER BY created_at DESC, review_event_id DESC
                       ) AS sequence_number
                FROM identity_review_events
            ) ranked
            WHERE sequence_number = 1
            """
        ).fetchall()
    return {
        (row["source_system"], row["source_id"]): dict(row)
        for row in rows
    }


def record_identity_review(
    *,
    request_id: str,
    source_system: str,
    source_id: str,
    customer_ids: Sequence[str],
    decision: str,
    reason: str,
    reviewer_user_id: str,
) -> tuple[dict[str, object], bool]:
    ordered_customer_ids = sorted(set(customer_ids))
    customer_ids_json = json.dumps(ordered_customer_ids, separators=(",", ":"))
    created_at = datetime.now(timezone.utc).isoformat()
    with _connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT * FROM identity_review_events WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        if existing is not None:
            same_request = (
                existing["source_system"] == source_system
                and existing["source_id"] == source_id
                and existing["customer_ids_json"] == customer_ids_json
                and existing["decision"] == decision
                and existing["reason"] == reason
                and existing["reviewer_user_id"] == reviewer_user_id
            )
            if not same_request:
                raise ValueError("The review request ID was already used.")
            return dict(existing), True

        review_event_id = str(uuid4())
        connection.execute(
            """
            INSERT INTO identity_review_events (
                review_event_id,
                request_id,
                source_system,
                source_id,
                customer_ids_json,
                decision,
                reason,
                reviewer_user_id,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                review_event_id,
                request_id,
                source_system,
                source_id,
                customer_ids_json,
                decision,
                reason,
                reviewer_user_id,
                created_at,
            ),
        )
        row = connection.execute(
            "SELECT * FROM identity_review_events WHERE review_event_id = ?",
            (review_event_id,),
        ).fetchone()
    return dict(row), False


