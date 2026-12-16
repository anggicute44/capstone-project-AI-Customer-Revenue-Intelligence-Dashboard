"""Replace the app's churn scores with the cutoff-based model.

The first churn model computed recency and tenure from "today", which leaks
information. analysis/churn_cutoff_model.py retrains Logistic Regression on
features computed at an observation cutoff (train 2025-12-31, out-of-time test
2026-03-31) and scores all customers at the last data date, 2026-06-29.

This script rebuilds ``dataset_churn_predicted`` from those scores, with the
features recomputed at the same cutoff, so every dashboard reads the corrected
model. The old table is kept as ``dataset_churn_predicted_legacy``.

Usage:  python apply_churn_cutoff_scores.py [--database PATH] [--scores CSV]
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from config import DATABASE_PATH, PROJECT_ROOT

MODEL_VERSION = "lr-cutoff-2026-06-29"
SCORE_CUTOFF = "2026-06-29"
DEFAULT_SCORES = PROJECT_ROOT / "analysis" / f"churn_scores_{SCORE_CUTOFF}.csv"
RESULTS_FILE = PROJECT_ROOT / "analysis" / "churn_cutoff_results.json"

FEATURE_SQL = """
WITH tx AS (
    SELECT * FROM transactions
    WHERE status = 'Completed' AND transaction_date <= DATE '{cutoff}'
),
items AS (
    SELECT t.customer_id, count(DISTINCT i.item_code) AS unique_products
    FROM tx t JOIN transaction_items i USING (transaction_id) GROUP BY 1
),
h AS (
    SELECT t.customer_id,
           date_diff('day', max(t.transaction_date), DATE '{cutoff}') AS recency,
           count(DISTINCT t.transaction_id) AS frequency,
           sum(t.final_amount) AS monetary,
           sum(t.final_amount) / count(DISTINCT t.transaction_id) AS avg_order_value,
           date_diff('day', min(c.registration_date), DATE '{cutoff}') AS tenure_days,
           CASE WHEN count(DISTINCT t.transaction_date) > 1
                THEN date_diff('day', min(t.transaction_date), max(t.transaction_date))
                     / (count(DISTINCT t.transaction_date) - 1)
           END AS avg_days_between_trx
    FROM tx t JOIN crm_customers c USING (customer_id)
    WHERE c.registration_date <= DATE '{cutoff}'
    GROUP BY 1
)
SELECT h.customer_id, h.recency, h.frequency, h.monetary, h.avg_order_value, h.tenure_days,
       coalesce(items.unique_products, 0) AS unique_products,
       coalesce(h.avg_days_between_trx, 0) AS avg_days_between_trx,
       h.recency / greatest(coalesce(h.avg_days_between_trx, h.tenure_days, 1), 1) AS recency_to_avg_gap
FROM h LEFT JOIN items USING (customer_id)
"""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def already_applied(connection: duckdb.DuckDBPyConnection) -> bool:
    present = {r[0] for r in connection.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'").fetchall()}
    if "churn_model_info" not in present:
        return False
    row = connection.execute("SELECT model_version FROM churn_model_info ORDER BY applied_at DESC LIMIT 1").fetchone()
    return bool(row) and row[0] == MODEL_VERSION


def apply(database: Path = DATABASE_PATH, scores: Path = DEFAULT_SCORES) -> dict:
    if not scores.is_file():
        return {"status": "SKIPPED", "reason": f"scores file not found: {scores}"}
    with duckdb.connect(str(database)) as con:
        if already_applied(con):
            return {"status": "ALREADY_APPLIED", "model_version": MODEL_VERSION}
        present = {r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'").fetchall()}
        con.execute("BEGIN")
        if "dataset_churn_predicted" in present and "dataset_churn_predicted_legacy" not in present:
            con.execute("CREATE TABLE dataset_churn_predicted_legacy AS SELECT * FROM dataset_churn_predicted")
        con.execute(f"""
            CREATE OR REPLACE TABLE dataset_churn_predicted AS
            SELECT s.customer_id,
                   f.recency, f.frequency, f.monetary, f.avg_order_value, f.tenure_days,
                   f.unique_products, f.avg_days_between_trx, f.recency_to_avg_gap,
                   CAST(s.churn_prob AS DOUBLE) AS churn_prob,
                   CAST(s.churn_pred AS BIGINT) AS churn_pred
            FROM read_csv_auto(?, header = true) s
            LEFT JOIN ({FEATURE_SQL.format(cutoff=SCORE_CUTOFF)}) f USING (customer_id)
        """, [str(scores)])
        if "dataset_churn_features" in present:
            # Keep the stored probability column in step with the new predictions.
            if "dataset_churn_features_legacy" not in present:
                con.execute("CREATE TABLE dataset_churn_features_legacy AS SELECT * FROM dataset_churn_features")
            con.execute("""
                UPDATE dataset_churn_features f
                SET churn_probability = p.churn_prob, churn_prediction = p.churn_pred
                FROM dataset_churn_predicted p WHERE p.customer_id = f.customer_id""")
        rows = con.execute("SELECT count(*), avg(churn_prob) FROM dataset_churn_predicted").fetchone()
        metrics = json.loads(RESULTS_FILE.read_text(encoding="utf-8")) if RESULTS_FILE.is_file() else {}
        con.execute("""CREATE TABLE IF NOT EXISTS churn_model_info (
            model_version VARCHAR, score_cutoff DATE, rows BIGINT, source_file VARCHAR,
            source_sha256 VARCHAR, metrics_json VARCHAR, applied_at TIMESTAMP)""")
        con.execute("INSERT INTO churn_model_info VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [MODEL_VERSION, SCORE_CUTOFF, rows[0], scores.name, _sha256(scores),
                     json.dumps(metrics), datetime.now(timezone.utc).replace(tzinfo=None)])
        con.execute("COMMIT")
    return {"status": "APPLIED", "model_version": MODEL_VERSION, "rows": int(rows[0]),
            "avg_churn_prob": float(rows[1])}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    parser.add_argument("--scores", type=Path, default=DEFAULT_SCORES)
    args = parser.parse_args()
    print(json.dumps(apply(args.database, args.scores), indent=2))


if __name__ == "__main__":
    main()
