"""Startup helpers.

1. Import the team's output CSVs into DuckDB automatically when they are not
   there yet (so nobody has to run import_team_outputs.py by hand).
2. In local demo mode, create clearly labelled [DEMO] campaigns once, so the
   approval and experiment pages have something to show.
"""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import os
from pathlib import Path

import duckdb

from config import DATABASE_PATH, DEMO_LOGIN_ENABLED, PROJECT_ROOT

logger = logging.getLogger("vteki.bootstrap")
TEAM_FILE = "golden_customers.csv"


def _source_dir() -> Path | None:
    candidates = []
    if os.getenv("VTEKI_TEAM_DATA_DIR"):
        candidates.append(Path(os.environ["VTEKI_TEAM_DATA_DIR"]))
    candidates += [
        PROJECT_ROOT / "team_data",
        PROJECT_ROOT.parent.parent / "data",   # D:\cap baru\data
        PROJECT_ROOT.parent / "data",
        PROJECT_ROOT / "data",
    ]
    for folder in candidates:
        if (folder / TEAM_FILE).is_file():
            return folder
    return None


def _already_imported() -> bool:
    try:
        with duckdb.connect(str(DATABASE_PATH), read_only=True) as connection:
            present = {
                row[0]
                for row in connection.execute(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
                ).fetchall()
            }
    except Exception:  # database missing is reported by the normal startup check
        return True
    return {"golden_customer_map", "propensity_scores", "lifecycle_segments"} <= present


def auto_import_team_outputs() -> None:
    if os.getenv("VTEKI_SKIP_TEAM_IMPORT", "true").casefold() == "true" or _already_imported():  # default: skip
        return
    source = _source_dir()
    if source is None:
        logger.warning("Team output CSVs not found; set VTEKI_TEAM_DATA_DIR to import them.")
        return
    from import_team_outputs import import_outputs

    try:
        result = import_outputs(source, DATABASE_PATH, make_backup=True)
        logger.info("Team outputs imported from %s: %s (backup %s)",
                    source, result["status"], result.get("backup_path"))
    except Exception:
        logger.exception("Automatic team-output import failed; the app continues without it.")
    finally:
        from golden_ids import reset_cache

        reset_cache()


def apply_churn_cutoff() -> None:
    """Point the dashboards at the cutoff-based churn model (no feature leakage)."""
    if os.getenv("VTEKI_SKIP_CHURN_UPDATE", "true").casefold() == "true":  # default: keep the final churn_lr_v1 scores
        return
    from apply_churn_cutoff_scores import DEFAULT_SCORES, already_applied, apply

    try:
        with duckdb.connect(str(DATABASE_PATH), read_only=True) as connection:
            if already_applied(connection):
                return
        if not DEFAULT_SCORES.is_file():
            logger.warning("Cutoff churn scores not found at %s; keeping the stored scores.", DEFAULT_SCORES)
            return
        result = apply()
        logger.info("Churn scores: %s", result)
    except Exception:
        logger.exception("Updating churn scores failed; the app continues with the stored scores.")


def seed_demo_workflow() -> None:
    if not DEMO_LOGIN_ENABLED or os.getenv("VTEKI_SEED_DEMO", "true").casefold() != "true":
        return
    from auth_store import AuthUser
    from services import decision_workflow_service as workflow
    from workflow_store import connection

    def user(role: str) -> AuthUser:
        return AuthUser(user_id=f"demo-seed-{role}", email=f"{role}.seed@example.com", role=role,
                        password_hash="", is_active=True, token_version=0, is_demo=True)

    # Each seed runs on its own: one failing example must not hide the CRM -> Marketing demo.
    for seed in (_seed_nba_campaigns, _seed_risk_flow):
        try:
            seed(workflow, connection, user)
        except Exception:
            logger.exception("Demo seed %s failed; continuing.", seed.__name__)


def _seed_risk_flow(workflow, connection, user) -> None:
    """One finished CRM -> Marketing example and one open list for a live demo."""
    with connection() as conn:
        if conn.execute("SELECT count(*) FROM risk_lists").fetchone()[0]:
            return
    marketing, crm = user("marketing"), user("crm")
    daytime = datetime.now(timezone.utc).replace(hour=3, minute=0, second=0, microsecond=0)  # 10:00 WIB
    def band(low: float, high: float, limit: int) -> list[str]:
        # Seeds use mid-high bands so the very top of the CRM list stays free for a live demo.
        return [r["customer_id"] for r in workflow.query_rows(
            "SELECT customer_id FROM dataset_churn_predicted WHERE churn_prob >= ? AND churn_prob < ? "
            "ORDER BY churn_prob DESC, customer_id LIMIT ?", [low, high, limit])]

    done = workflow.create_risk_list({
        "request_id": "demo-risk-1", "name": "[DEMO] 400 pelanggan risiko churn 80–90%",
        "note": "Contoh alur selesai: sudah jadi kampanye dan diluncurkan.",
        "customer_ids": band(0.8, 0.9, 400)}, user=crm)["data"]["list_id"]
    campaign = workflow.create_campaign_from_risk_list({
        "request_id": "demo-risk-campaign-1", "list_id": done, "name": "[DEMO] Retensi risiko tinggi dari CRM",
        "objective": "Mengaktifkan kembali pelanggan dengan peluang churn tertinggi",
        "offer_name": "voucher treatment", "discount_pct": 15, "valid_days": 14, "branch_scope": "semua cabang",
        "terms": "satu kali pakai per pelanggan", "preferred_channel": "WhatsApp", "control_share": 0.2,
        "random_seed": 42, "measurement_start": "2026-05-01", "measurement_end": "2026-06-29"},
        user=marketing)["data"]["campaign_id"]
    workflow.generate_message(campaign, tone=None, user=marketing)
    workflow.review_message(campaign, approve=True, comment="Nada dan penawaran sesuai.", message=None,
                            user=marketing)
    workflow.submit_campaign(campaign, user=marketing)
    workflow.review_campaign(campaign, approve=True, comment="Audiens dan holdout 20% sudah dicek.", user=marketing,
                            reviewer_name="Rina — Marketing Manager")
    workflow.launch_campaign(campaign, user=marketing, now=daytime)
    workflow.create_risk_list({
        "request_id": "demo-risk-2", "name": "[DEMO] 300 pelanggan berisiko — siap dibuat kampanye",
        "note": "Untuk demo langsung di halaman Marketing.",
        "customer_ids": band(0.9, 0.97, 300)}, user=crm)
    logger.info("Demo risk-list flow created.")


def _seed_nba_campaigns(workflow, connection, user) -> None:
    with connection() as conn:
        if conn.execute("SELECT count(*) FROM campaigns").fetchone()[0]:
            return
    if not workflow._propensity_available():
        return

    marketing, crm = user("marketing"), user("crm")
    daytime = datetime.now(timezone.utc).replace(hour=3, minute=0, second=0, microsecond=0)  # 10:00 WIB
    base = {"offer": None, "random_seed": 42, "measurement_start": None, "measurement_end": None}

    launched = workflow.create_campaign({
        **base, "request_id": "demo-seed-1",
        "name": "[DEMO] Retensi pelanggan At Risk via WhatsApp",
        "objective": "Menahan pelanggan berisiko churn tinggi",
        "message": "Halo, kami rindu Anda. Ada diskon 15% untuk kunjungan berikutnya.",
        "offer": "Diskon 15%",
        "target": {"selected_action": "RETENTION_OUTREACH", "recommended_channel": "WhatsApp"},
        "max_audience": 600, "control_share": 0.2,
        "measurement_start": "2026-05-01", "measurement_end": "2026-06-29",
    }, user=marketing)["data"]["campaign_id"]
    workflow.submit_campaign(launched, user=marketing)
    workflow.review_campaign(launched, approve=True, comment="Consent dan budget sudah dicek.", user=marketing,
                            reviewer_name="Rina — Marketing Manager")
    workflow.launch_campaign(launched, user=marketing, now=daytime)

    submitted = workflow.create_campaign({
        **base, "request_id": "demo-seed-2",
        "name": "[DEMO] Cross-sell Email untuk pelanggan Loyal",
        "objective": "Menawarkan produk pelengkap",
        "message": "Lengkapi perawatan Anda dengan serum vitamin C, diskon 5%.",
        "offer": "Diskon 5%",
        "target": {"selected_action": "CROSS_SELL", "recommended_channel": "Email",
                   "lifecycle_status": "Loyal Customers",
                   "propensity_field": "repeat_buy", "min_propensity": 0.3},
        "max_audience": 400, "control_share": 0.25,
    }, user=marketing)["data"]["campaign_id"]
    workflow.submit_campaign(submitted, user=marketing)

    workflow.create_campaign({
        **base, "request_id": "demo-seed-3",
        "name": "[DEMO] Upgrade member Platinum",
        "objective": "Mendorong upgrade tier",
        "message": "Selangkah lagi menuju Platinum. Belanja minggu ini dapat poin ganda.",
        "target": {"selected_action": "UPSELL", "clv_tier": "Gold"},
        "max_audience": 300, "control_share": 0.2,
    }, user=marketing)
    logger.info("Demo campaigns created.")
