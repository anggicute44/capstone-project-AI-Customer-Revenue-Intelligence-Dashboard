"""Safely import versioned NBA decision CSV files into DuckDB."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil

import duckdb

from config import DATABASE_PATH, validate_database_path

SOURCE_COLUMNS = [
    "golden_customer_id",
    "lifecycle_status",
    "clv_tier",
    "contact_frequency_30d",
    "contact_source",
    "selected_action",
    "reason_code",
    "reason_detail",
    "expected_value",
    "recommended_channel",
]
REASON_ACTION_PAIRS = {
    ("CROSS_SELL", "SELECTED_CROSS_SELL"),
    ("UPSELL", "SELECTED_UPSELL"),
    ("RETENTION_OUTREACH", "SELECTED_RETENTION_OUTREACH"),
    ("NO_ACTION", "BELOW_MIN_EV"),
    ("NO_ACTION", "FREQ_CAP_MONTHLY_REACHED"),
    ("NO_ACTION", "CONSENT_BLOCKED"),
    ("COMPLAINT_RESOLUTION", "OPEN_SEVERE_COMPLAINT"),
}
RECOMMENDED_CHANNELS = {
    "Email",
    "No contact",
    "Push Notification",
    "Relationship-Manager Task",
    "SMS",
    "WhatsApp",
}


def quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def sql_string(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def table_exists(connection: duckdb.DuckDBPyConnection, table_name: str) -> bool:
    return bool(
        connection.execute(
            """
            SELECT count(*)
            FROM information_schema.tables
            WHERE table_schema = 'main' AND table_name = ?
            """,
            [table_name],
        ).fetchone()[0]
    )


def validate_source(
    connection: duckdb.DuckDBPyConnection,
    source_path: Path,
) -> int:
    source = (
        f"read_csv_auto({sql_string(str(source_path))}, "
        "header=true, sample_size=-1, ignore_errors=false)"
    )
    connection.execute(
        f"CREATE TEMP TABLE nba_import_source AS SELECT * FROM {source}"
    )
    schema = connection.execute(
        "DESCRIBE SELECT * FROM nba_import_source"
    ).fetchall()
    if [row[0] for row in schema] != SOURCE_COLUMNS:
        raise ValueError(
            f"CSV columns do not match the expected NBA v2 schema: "
            f"{[row[0] for row in schema]!r}"
        )
    expected_types = {
        "golden_customer_id": "VARCHAR",
        "lifecycle_status": "VARCHAR",
        "clv_tier": "VARCHAR",
        "contact_frequency_30d": "BIGINT",
        "contact_source": "VARCHAR",
        "selected_action": "VARCHAR",
        "reason_code": "VARCHAR",
        "reason_detail": "VARCHAR",
        "expected_value": "DOUBLE",
        "recommended_channel": "VARCHAR",
    }
    actual_types = {row[0]: row[1].upper() for row in schema}
    if actual_types != expected_types:
        raise ValueError(
            f"CSV types do not match the audited NBA v2 schema: {actual_types!r}"
        )

    count = int(
        connection.execute("SELECT count(*) FROM nba_import_source").fetchone()[0]
    )
    if count == 0:
        raise ValueError("The NBA decision source is empty.")

    blank_predicate = " OR ".join(
        f'"{column}" IS NULL OR trim(CAST("{column}" AS VARCHAR)) = \'\''
        for column in SOURCE_COLUMNS
    )
    blank_count = int(
        connection.execute(
            f"SELECT count(*) FROM nba_import_source WHERE {blank_predicate}"
        ).fetchone()[0]
    )
    if blank_count:
        raise ValueError(f"The NBA decision source has {blank_count} blank rows.")

    duplicate_count = int(
        connection.execute(
            """
            SELECT count(*)
            FROM (
                SELECT golden_customer_id
                FROM nba_import_source
                GROUP BY golden_customer_id
                HAVING count(*) > 1
            ) duplicate_ids
            """
        ).fetchone()[0]
    )
    if duplicate_count:
        raise ValueError(
            f"The NBA decision source has {duplicate_count} duplicate Golden IDs."
        )

    malformed_ids = int(
        connection.execute(
            """
            SELECT count(*)
            FROM nba_import_source
            WHERE NOT regexp_matches(golden_customer_id, '^GLD[0-9]{5}$')
            """
        ).fetchone()[0]
    )
    if malformed_ids:
        raise ValueError(
            f"The approved GLD-to-CUST suffix mapping cannot map "
            f"{malformed_ids} malformed Golden IDs."
        )

    invalid_frequency = int(
        connection.execute(
            """
            SELECT count(*)
            FROM nba_import_source
            WHERE contact_frequency_30d < 0
            """
        ).fetchone()[0]
    )
    if invalid_frequency:
        raise ValueError(
            f"The NBA decision source has {invalid_frequency} invalid contact "
            "frequency values."
        )

    invalid_channels = int(
        connection.execute(
            """
            SELECT count(*)
            FROM nba_import_source
            WHERE recommended_channel NOT IN (
                'Email',
                'No contact',
                'Push Notification',
                'Relationship-Manager Task',
                'SMS',
                'WhatsApp'
            )
            """
        ).fetchone()[0]
    )
    if invalid_channels:
        raise ValueError(
            f"The NBA decision source has {invalid_channels} unsupported "
            "recommended-channel values."
        )

    invalid_expected_value = int(
        connection.execute(
            """
            SELECT count(*)
            FROM nba_import_source
            WHERE NOT isfinite(expected_value)
               OR (expected_value < 0 AND expected_value <> -1)
            """
        ).fetchone()[0]
    )
    if invalid_expected_value:
        raise ValueError(
            f"The NBA decision source has {invalid_expected_value} invalid "
            "expected values; -1 is the only negative sentinel."
        )

    invalid_pairs = int(
        connection.execute(
            """
            SELECT count(*)
            FROM nba_import_source
            WHERE NOT (
                (selected_action = 'CROSS_SELL'
                    AND reason_code = 'SELECTED_CROSS_SELL')
                OR (selected_action = 'UPSELL'
                    AND reason_code = 'SELECTED_UPSELL')
                OR (selected_action = 'RETENTION_OUTREACH'
                    AND reason_code = 'SELECTED_RETENTION_OUTREACH')
                OR (selected_action = 'NO_ACTION'
                    AND reason_code IN (
                        'BELOW_MIN_EV',
                        'FREQ_CAP_MONTHLY_REACHED',
                        'CONSENT_BLOCKED'
                    ))
                OR (selected_action = 'COMPLAINT_RESOLUTION'
                    AND reason_code = 'OPEN_SEVERE_COMPLAINT')
            )
            """
        ).fetchone()[0]
    )
    if invalid_pairs:
        raise ValueError(
            f"The NBA decision source has {invalid_pairs} inconsistent "
            "selected-action/reason-code pairs."
        )

    invalid_customer_mappings = int(
        connection.execute(
            """
            SELECT count(*)
            FROM (
                SELECT source.golden_customer_id
                FROM nba_import_source AS source
                LEFT JOIN crm_customers AS customer
                    ON customer.customer_id =
                        'CUST' || substr(source.golden_customer_id, 4)
                GROUP BY source.golden_customer_id
                HAVING count(customer.customer_id) <> 1
            ) invalid_mappings
            """
        ).fetchone()[0]
    )
    if invalid_customer_mappings:
        raise ValueError(
            f"The approved GLD-to-CUST suffix mapping has "
            f"{invalid_customer_mappings} missing or ambiguous CRM customer IDs."
        )
    return count


def create_tracking_tables(connection: duckdb.DuckDBPyConnection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS nba_decisions_v2 (
            decision_id VARCHAR PRIMARY KEY,
            golden_customer_id VARCHAR NOT NULL,
            crm_customer_id VARCHAR NOT NULL,
            lifecycle_status VARCHAR NOT NULL,
            clv_tier VARCHAR NOT NULL,
            contact_frequency_30d BIGINT NOT NULL,
            contact_source VARCHAR NOT NULL,
            selected_action VARCHAR NOT NULL,
            reason_code VARCHAR NOT NULL,
            reason_detail VARCHAR NOT NULL,
            expected_value DOUBLE NOT NULL,
            recommended_channel VARCHAR NOT NULL,
            decision_version VARCHAR NOT NULL,
            as_of_date DATE,
            decision_timestamp TIMESTAMP,
            source_reference VARCHAR NOT NULL,
            source_sha256 VARCHAR NOT NULL,
            imported_at TIMESTAMP NOT NULL,
            UNIQUE (decision_version, golden_customer_id)
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS nba_decision_imports (
            decision_version VARCHAR PRIMARY KEY,
            source_reference VARCHAR NOT NULL,
            source_sha256 VARCHAR NOT NULL,
            source_row_count BIGINT NOT NULL,
            id_mapping_method VARCHAR NOT NULL,
            imported_at TIMESTAMP NOT NULL,
            as_of_date DATE,
            decision_timestamp TIMESTAMP
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS nba_decision_executions (
            execution_id VARCHAR PRIMARY KEY,
            decision_id VARCHAR NOT NULL,
            execution_status VARCHAR NOT NULL,
            execution_channel VARCHAR,
            execution_timestamp TIMESTAMP,
            executed_by VARCHAR
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS nba_decision_outcomes (
            outcome_id VARCHAR PRIMARY KEY,
            decision_id VARCHAR NOT NULL,
            outcome_status VARCHAR NOT NULL,
            outcome_timestamp TIMESTAMP,
            related_transaction_id VARCHAR,
            actual_revenue DOUBLE,
            outcome_notes VARCHAR
        )
        """
    )


def import_decisions(
    source_path: Path,
    *,
    decision_version: str,
    approve_suffix_mapping: bool,
) -> dict[str, object]:
    if not approve_suffix_mapping:
        raise ValueError(
            "The GLDnnnnn-to-CUSTnnnnn mapping requires explicit approval."
        )
    if not decision_version or len(decision_version) > 40:
        raise ValueError("Decision version must contain 1 to 40 characters.")
    source_path = source_path.expanduser().resolve(strict=True)
    if source_path.suffix.casefold() != ".csv":
        raise ValueError("The NBA decision source must be a CSV file.")
    source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
    database_path = validate_database_path(DATABASE_PATH)
    connection = duckdb.connect(str(database_path))
    try:
        row_count = validate_source(connection, source_path)
        if hashlib.sha256(source_path.read_bytes()).hexdigest() != source_hash:
            raise RuntimeError("The source file changed during validation.")
        has_decisions = table_exists(connection, "nba_decisions_v2")
        has_imports = table_exists(connection, "nba_decision_imports")
        if has_decisions != has_imports:
            raise RuntimeError(
                "NBA decision tables are incomplete; refusing to alter the "
                "existing database."
            )
        if has_imports:
            existing = connection.execute(
                """
                SELECT source_sha256, source_row_count
                FROM nba_decision_imports
                WHERE decision_version = ?
                """,
                [decision_version],
            ).fetchone()
            if existing is not None:
                if existing[0] != source_hash or existing[1] != row_count:
                    raise FileExistsError(
                        f"Decision version {decision_version!r} already exists "
                        "with different source content. Import the update as a "
                        "new version; existing decisions were left untouched."
                    )
                return {
                    "status": "UNCHANGED",
                    "decision_version": decision_version,
                    "row_count": row_count,
                    "source_sha256": source_hash,
                    "backup_path": None,
                }

        connection.execute("CHECKPOINT")
        connection.close()
        connection = None

        backup_path = database_path.with_name(
            f"{database_path.name}.backup-nba-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        )
        if backup_path.exists():
            raise FileExistsError(
                f"Backup destination already exists and was left untouched: "
                f"{backup_path}"
            )
        shutil.copy2(database_path, backup_path)

        connection = duckdb.connect(str(database_path))
        try:
            if validate_source(connection, source_path) != row_count:
                raise RuntimeError(
                    "The source row count changed between validation and import."
                )
            if hashlib.sha256(source_path.read_bytes()).hexdigest() != source_hash:
                raise RuntimeError("The source file changed during import.")
            connection.execute("BEGIN TRANSACTION")
            create_tracking_tables(connection)
            connection.execute(
                f"""
                INSERT INTO nba_decisions_v2
                SELECT
                    md5(? || ':' || source.golden_customer_id) AS decision_id,
                    source.golden_customer_id,
                    'CUST' || substr(source.golden_customer_id, 4)
                        AS crm_customer_id,
                    source.lifecycle_status,
                    source.clv_tier,
                    source.contact_frequency_30d,
                    source.contact_source,
                    source.selected_action,
                    source.reason_code,
                    source.reason_detail,
                    source.expected_value,
                    source.recommended_channel,
                    ? AS decision_version,
                    NULL::DATE AS as_of_date,
                    NULL::TIMESTAMP AS decision_timestamp,
                    ? AS source_reference,
                    ? AS source_sha256,
                    current_timestamp AS imported_at
                FROM nba_import_source AS source
                """,
                [
                    decision_version,
                    decision_version,
                    source_path.name,
                    source_hash,
                ],
            )
            connection.execute(
                """
                INSERT INTO nba_decision_imports
                SELECT ?, ?, ?, ?, 'APPROVED_GLD_TO_CUST_NUMERIC_SUFFIX',
                       current_timestamp, NULL::DATE, NULL::TIMESTAMP
                """,
                [decision_version, source_path.name, source_hash, row_count],
            )
            verified = connection.execute(
                """
                SELECT
                    count(*) AS rows,
                    count(DISTINCT golden_customer_id) AS unique_golden_ids,
                    count(*) FILTER (WHERE decision_timestamp IS NOT NULL)
                        AS populated_decision_timestamps,
                    count(*) FILTER (WHERE as_of_date IS NOT NULL)
                        AS populated_as_of_dates
                FROM nba_decisions_v2
                WHERE decision_version = ?
                """,
                [decision_version],
            ).fetchone()
            if verified != (row_count, row_count, 0, 0):
                raise RuntimeError(
                    f"Post-import reconciliation failed: {verified!r}"
                )
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
        return {
            "status": "IMPORTED",
            "decision_version": decision_version,
            "row_count": int(verified[0]),
            "unique_golden_ids": int(verified[1]),
            "decision_timestamps": int(verified[2]),
            "as_of_dates": int(verified[3]),
            "source_sha256": source_hash,
            "backup_path": str(backup_path),
        }
    finally:
        if connection is not None:
            connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--decision-version", default="v2")
    parser.add_argument(
        "--approve-cust-suffix-mapping",
        action="store_true",
        help="Confirm the approved GLDnnnnn -> CUSTnnnnn mapping.",
    )
    arguments = parser.parse_args()
    result = import_decisions(
        arguments.source,
        decision_version=arguments.decision_version,
        approve_suffix_mapping=arguments.approve_cust_suffix_mapping,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
