"""Golden Customer ID lookup.

When the team's identity-resolution output has been imported
(`golden_customer_map` in DuckDB), its `GLDnnnnn` IDs are the single Golden ID
used by every module. Otherwise the provisional UUIDs in the SQLite identity
sidecar are used, as before.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from typing import Any

from database import query_rows
import identity_store


@lru_cache(maxsize=1)
def _team_map_available() -> bool:
    return bool(
        query_rows(
            "SELECT count(*) AS present FROM information_schema.tables "
            "WHERE table_schema = 'main' AND table_name = 'golden_customer_map'"
        )[0]["present"]
    )


_legacy_synced = False


def _manual() -> dict[str, dict[str, Any]]:
    global _legacy_synced
    from workflow_store import manual_identity_resolutions

    if not _legacy_synced:
        # Review decisions live in one history (identity_frd_service); decisions made
        # with the earlier widget are imported there once per process.
        _legacy_synced = True
        try:
            from services import identity_frd_service

            identity_frd_service.sync_legacy()
        except Exception:  # never block a lookup on the one-time import
            import logging

            logging.getLogger("vteki.identity").exception("Legacy identity decision import failed")
    return manual_identity_resolutions()


def pending_customer_ids() -> list[str]:
    if not _team_map_available():
        return []
    manual = _manual()
    return [r["crm_customer_id"] for r in query_rows(
        "SELECT crm_customer_id FROM golden_customer_map WHERE identity_status = 'PENDING_REVIEW' "
        "ORDER BY crm_customer_id") if r["crm_customer_id"] not in manual]


def reset_cache() -> None:
    _team_map_available.cache_clear()
    _import_timestamp.cache_clear()


@lru_cache(maxsize=1)
def _import_timestamp() -> str | None:
    rows = query_rows(
        "SELECT max(imported_at) AS imported_at FROM team_output_imports "
        "WHERE target_table = 'golden_customers'"
    )
    value = rows[0]["imported_at"] if rows else None
    return value.isoformat() if value is not None else None


def source_name() -> str:
    return "golden_customers.csv" if _team_map_available() else "provisional_sqlite"


def get_identity_map(customer_ids: Sequence[str]) -> dict[str, dict[str, Any]]:
    """Return {crm_customer_id: {golden_customer_id, identity_status, review_id}}."""
    ids = list(dict.fromkeys(customer_ids))
    if not ids:
        return {}
    if _team_map_available():
        placeholders = ", ".join("?" for _ in ids)
        rows = query_rows(
            "SELECT crm_customer_id, golden_customer_id, identity_status, review_id "
            f"FROM golden_customer_map WHERE crm_customer_id IN ({placeholders})",
            ids,
        )
        result = {row.pop("crm_customer_id"): row for row in rows}
        for crm_id, decision in _manual().items():
            if crm_id in result:
                result[crm_id] = {"golden_customer_id": decision["golden_customer_id"],
                                  "identity_status": "RESOLVED_MANUAL",
                                  "review_id": decision["review_id"]}
        return result
    return {
        customer_id: {
            "golden_customer_id": golden_id,
            "identity_status": "PROVISIONAL",
            "review_id": None,
        }
        for customer_id, golden_id in identity_store.get_golden_customer_id_map(ids).items()
    }


def get_golden_customer_id_map(customer_ids: Sequence[str]) -> dict[str, str]:
    return {
        customer_id: item["golden_customer_id"]
        for customer_id, item in get_identity_map(customer_ids).items()
    }


def get_golden_customer_record(golden_customer_id: str) -> dict[str, Any] | None:
    if _team_map_available():
        manual = _manual()
        rows = [r for r in query_rows(
            "SELECT golden_customer_id, crm_customer_id AS customer_id, "
            "identity_status AS status, review_id FROM golden_customer_map "
            "WHERE golden_customer_id = ? ORDER BY crm_customer_id",
            [golden_customer_id],
        ) if r["customer_id"] not in manual]
        rows += [{"golden_customer_id": d["golden_customer_id"], "customer_id": crm_id,
                  "status": "RESOLVED_MANUAL", "review_id": d["review_id"]}
                 for crm_id, d in sorted(manual.items()) if d["golden_customer_id"] == golden_customer_id]
        if not rows:
            return None
        record = rows[0]
        record["created_at"] = _import_timestamp()
        return record
    return identity_store.get_golden_customer_record(golden_customer_id)


def crm_customers_for_golden_id(golden_customer_id: str) -> list[str]:
    """Every CRM customer ID linked to a Golden ID (pipeline links + review decisions).

    The first ID is the one get_golden_customer_record() returns (the primary record)."""
    if not _team_map_available():
        record = identity_store.get_golden_customer_record(golden_customer_id)
        return [record["customer_id"]] if record else []
    manual = _manual()
    ids = [r["crm_customer_id"] for r in query_rows(
        "SELECT crm_customer_id FROM golden_customer_map WHERE golden_customer_id = ? ORDER BY crm_customer_id",
        [golden_customer_id]) if r["crm_customer_id"] not in manual]
    ids += [crm_id for crm_id, d in sorted(manual.items()) if d["golden_customer_id"] == golden_customer_id]
    return list(dict.fromkeys(ids))


def crm_customer_for_golden_id(golden_customer_id: str) -> str | None:
    record = get_golden_customer_record(golden_customer_id)
    return record["customer_id"] if record else None
