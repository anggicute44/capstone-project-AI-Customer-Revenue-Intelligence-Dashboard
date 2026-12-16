"""Import the team's identity, segmentation, CLV, and propensity outputs into DuckDB.

The source CSV files are validated first, the database is backed up, and each
output is loaded into its own table. Existing source tables are never changed.
Re-running with identical files is a no-op (checked by SHA-256).

Usage (PowerShell, from the project root, with the backend stopped):

    python .\\BACKEND\\import_team_outputs.py --source-dir 'D:\\cap baru\\data'
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil

import duckdb

from config import DATABASE_PATH, validate_database_path

# file name -> (target table, required columns, unique key column or None)
OUTPUTS: dict[str, tuple[str, list[str], str | None]] = {
    "golden_customers.csv": (
        "golden_customers",
        [
            "golden_customer_id", "linked_customer_count", "customer_ids",
            "full_name", "phone", "email", "city", "registration_date",
            "total_transactions", "total_spend", "loyalty_points",
            "last_transaction_date", "membership_tier", "membership_status",
        ],
        "golden_customer_id",
    ),
    "identity_resolution_all.csv": (
        "identity_resolution_links",
        [
            "record_id", "resolution_status", "golden_customer_id",
            "source_system", "source_record_id", "match_method",
            "match_confidence", "matched_on", "status",
        ],
        "record_id",
    ),
    "identity_review_queue.csv": (
        "identity_review_queue",
        [
            "review_id", "candidate_golden_id", "candidate_customer_id",
            "other_customer_id", "match_score", "match_reason",
            "matching_attributes", "status", "created_at",
        ],
        "review_id",
    ),
    "propensity_scores.csv": (
        "propensity_scores",
        [
            "golden_customer_id", "propensity_repeat_buy",
            "propensity_winback", "propensity_high_value",
            "propensity_version", "as_of_date",
        ],
        "golden_customer_id",
    ),
    "lifecycle_segments.csv": (
        "lifecycle_segments",
        [
            "golden_customer_id", "lifecycle_status", "recency_days",
            "frequency", "monetary", "churn_prediction",
        ],
        "golden_customer_id",
    ),
    "rfm_scores.csv": (
        "rfm_scores",
        [
            "golden_customer_id", "recency_days", "frequency", "monetary",
            "r_score", "f_score", "m_score", "rfm_code", "rfm_total_score",
        ],
        "golden_customer_id",
    ),
    "clv_scores.csv": (
        "clv_scores",
        ["golden_customer_id", "frequency", "aov", "recency_days", "clv", "tier"],
        "golden_customer_id",
    ),
}
PROPENSITY_COLUMNS = (
    "propensity_repeat_buy",
    "propensity_winback",
    "propensity_high_value",
)


def sql_string(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def table_exists(connection: duckdb.DuckDBPyConnection, name: str) -> bool:
    return bool(
        connection.execute(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_schema = 'main' AND table_name = ?",
            [name],
        ).fetchone()[0]
    )


def _load_temp(connection, path: Path, temp_name: str) -> None:
    connection.execute(
        f"CREATE OR REPLACE TEMP TABLE {temp_name} AS SELECT * FROM "
        f"read_csv_auto({sql_string(str(path))}, header=true, "
        "sample_size=-1, ignore_errors=false, all_varchar=false)"
    )


def validate(connection, source_dir: Path) -> dict[str, dict]:
    """Validate every file; raise before any write if something is wrong."""
    report: dict[str, dict] = {}
    for file_name, (table, required, key) in OUTPUTS.items():
        path = source_dir / file_name
        if not path.is_file() and (source_dir / f"{file_name}.gz").is_file():
            path = source_dir / f"{file_name}.gz"  # large files may ship gzipped
        if not path.is_file():
            raise FileNotFoundError(f"Missing team output: {path}")
        temp = f"src_{table}"
        _load_temp(connection, path, temp)
        columns = [row[0] for row in connection.execute(f"DESCRIBE {temp}").fetchall()]
        missing = [column for column in required if column not in columns]
        if missing:
            raise ValueError(f"{file_name}: missing columns {missing}")
        rows = connection.execute(f"SELECT count(*) FROM {temp}").fetchone()[0]
        # FR-PCA-002: restricted attributes are dropped at ingestion and counted.
        from restricted_terms import find_restricted

        restricted = [c for c in columns if find_restricted(c)]
        info = {"rows": rows, "columns": len(columns), "sha256": sha256_of(path),
                "restricted_fields_dropped": restricted}
        if key:
            blank, distinct = connection.execute(
                f"SELECT count(*) FILTER (WHERE {key} IS NULL OR trim(CAST({key} AS VARCHAR)) = ''), "
                f"count(DISTINCT {key}) FROM {temp}"
            ).fetchone()
            if blank:
                raise ValueError(f"{file_name}: {blank} blank {key} values")
            if distinct != rows:
                raise ValueError(f"{file_name}: {key} is not unique")
        report[file_name] = info

    # Every per-customer output must refer to an existing Golden ID.
    for table in ("propensity_scores", "lifecycle_segments", "rfm_scores", "clv_scores"):
        orphans = connection.execute(
            f"SELECT count(*) FROM src_{table} s "
            "LEFT JOIN src_golden_customers g USING (golden_customer_id) "
            "WHERE g.golden_customer_id IS NULL"
        ).fetchone()[0]
        if orphans:
            raise ValueError(f"{table}: {orphans} rows reference unknown Golden IDs")

    out_of_range = connection.execute(
        "SELECT count(*) FROM src_propensity_scores WHERE "
        + " OR ".join(f"{c} IS NULL OR {c} < 0 OR {c} > 1" for c in PROPENSITY_COLUMNS)
    ).fetchone()[0]
    if out_of_range:
        raise ValueError(f"propensity_scores: {out_of_range} scores outside 0..1")

    # Golden -> CRM mapping comes from golden_customers.customer_ids (no suffix guess).
    unknown_crm, multi = connection.execute(
        """
        WITH links AS (
            SELECT golden_customer_id, trim(unnest(string_split(customer_ids, ','))) AS crm_customer_id
            FROM src_golden_customers
        )
        SELECT
            (SELECT count(*) FROM links l LEFT JOIN crm_customers c
                ON c.customer_id = l.crm_customer_id WHERE c.customer_id IS NULL),
            (SELECT count(*) FROM (SELECT crm_customer_id FROM links
                GROUP BY crm_customer_id HAVING count(DISTINCT golden_customer_id) > 1))
        """
    ).fetchone()
    if unknown_crm:
        raise ValueError(f"golden_customers: {unknown_crm} linked IDs are not in crm_customers")
    if multi:
        raise ValueError(f"golden_customers: {multi} CRM IDs belong to several Golden IDs")
    return report


def write_tables(connection, source_dir: Path, report: dict[str, dict]) -> None:
    imported_at = datetime.now(timezone.utc).replace(tzinfo=None)
    for file_name, (table, _required, _key) in OUTPUTS.items():
        dropped = report[file_name].get("restricted_fields_dropped") or []
        exclude = f" EXCLUDE ({', '.join(dropped)})" if dropped else ""
        connection.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT *{exclude} FROM src_{table}")

    # One row per CRM customer. Customers held in the team's review queue get
    # status PENDING_REVIEW and a proposed ID (candidate_golden_id or the
    # matching GLD suffix); they are not merged.
    connection.execute(
        """
        CREATE OR REPLACE TABLE golden_customer_map AS
        WITH links AS (
            SELECT trim(unnest(string_split(customer_ids, ','))) AS crm_customer_id,
                   golden_customer_id,
                   linked_customer_count
            FROM golden_customers
        ),
        pending AS (
            SELECT c.customer_id AS crm_customer_id,
                   coalesce(
                       max(q.candidate_golden_id) FILTER (WHERE q.candidate_customer_id = c.customer_id),
                       'GLD' || substr(c.customer_id, 5)
                   ) AS golden_customer_id,
                   max(q.review_id) AS review_id
            FROM crm_customers c
            LEFT JOIN identity_review_queue q
              ON c.customer_id IN (q.candidate_customer_id, q.other_customer_id)
            WHERE c.customer_id NOT IN (SELECT crm_customer_id FROM links)
            GROUP BY c.customer_id
        )
        SELECT crm_customer_id, golden_customer_id,
               'RESOLVED' AS identity_status,
               linked_customer_count,
               CAST(NULL AS VARCHAR) AS review_id
        FROM links
        UNION ALL
        SELECT crm_customer_id, golden_customer_id,
               'PENDING_REVIEW' AS identity_status,
               1 AS linked_customer_count,
               review_id
        FROM pending
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS team_output_imports (
            file_name VARCHAR,
            target_table VARCHAR,
            source_sha256 VARCHAR,
            source_row_count BIGINT,
            imported_at TIMESTAMP
        )
        """
    )
    for file_name, info in report.items():
        connection.execute(
            "INSERT INTO team_output_imports VALUES (?, ?, ?, ?, ?)",
            [file_name, OUTPUTS[file_name][0], info["sha256"], info["rows"], imported_at],
        )


def already_imported(connection, report: dict[str, dict]) -> bool:
    if not table_exists(connection, "team_output_imports"):
        return False
    rows = connection.execute(
        """
        SELECT file_name, source_sha256 FROM team_output_imports
        QUALIFY row_number() OVER (PARTITION BY file_name ORDER BY imported_at DESC) = 1
        """
    ).fetchall()
    latest = dict(rows)
    return all(latest.get(name) == info["sha256"] for name, info in report.items()) and all(
        table_exists(connection, OUTPUTS[name][0]) for name in report
    ) and table_exists(connection, "golden_customer_map")


def import_outputs(source_dir: Path, database_path: Path, *, make_backup: bool = True) -> dict:
    database_path = validate_database_path(database_path)
    with duckdb.connect(str(database_path), read_only=True) as connection:
        report = validate(connection, source_dir)
        if already_imported(connection, report):
            return {"status": "UNCHANGED", "files": report, "backup_path": None}

    backup_path = None
    if make_backup:
        backup_path = database_path.with_name(
            f"{database_path.name}.backup-team-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        )
        shutil.copy2(database_path, backup_path)

    with duckdb.connect(str(database_path)) as connection:
        report = validate(connection, source_dir)
        connection.execute("BEGIN TRANSACTION")
        try:
            write_tables(connection, source_dir, report)
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
        status_counts = dict(
            connection.execute(
                "SELECT identity_status, count(*) FROM golden_customer_map GROUP BY 1"
            ).fetchall()
        )
    return {
        "status": "IMPORTED",
        "files": report,
        "golden_customer_map": status_counts,
        "backup_path": str(backup_path) if backup_path else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source-dir", required=True, type=Path)
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    parser.add_argument("--no-backup", action="store_true")
    args = parser.parse_args()
    result = import_outputs(args.source_dir, args.database, make_backup=not args.no_backup)
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
