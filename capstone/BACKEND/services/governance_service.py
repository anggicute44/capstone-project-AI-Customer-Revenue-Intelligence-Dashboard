"""AI governance: model registry and monitoring, feature registry, restricted
attributes, policy rule registry, data quality, customer access log, decision
trace, identity merge / unmerge and revenue adjustments.

FRD references: FR-MON-001..003, FR-FTM-001..003, FR-CHN-002, FR-PCA-002..004,
FR-ELG-001, FR-CDI-001/004, FR-C360-001, FR-IDR-003, FR-ATR-003.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any

import duckdb
from fastapi import HTTPException

from auth_store import AuthUser
from config import DATABASE_PATH
from database import query_rows
from restricted_terms import DEFAULT_RESTRICTED, find_restricted
import workflow_store as store
from workflow_store import audit, connection, new_id, now_iso, rows

ARTIFACTS = Path(__file__).resolve().parent.parent / "model_artifacts" / "churn_cutoff_results.json"
CHURN_MODEL_ID = "churn-lr-cutoff-2026-06-29"
PREDICTION_DATE = "2026-06-29"
SCORE_VALID_DAYS = 30
BAND_VERSION = "band-v1"
BANDS = ((0.9, "VERY_HIGH"), (0.7, "HIGH"), (0.4, "MEDIUM"), (0.0, "LOW"))
PSI_WARNING, PSI_ALERT = 0.10, 0.25
PURPOSES = ("CUSTOMER_SERVICE", "CAMPAIGN_REVIEW", "RETENTION_ANALYSIS", "AUDIT", "IDENTITY_REVIEW")

FEATURE_TEXT = {
    "recency": ("Tidak ada transaksi selama {v:.0f} hari", "Transaksi terakhir {v:.0f} hari lalu"),
    "frequency": ("{v:.0f} transaksi tercatat", "{v:.0f} transaksi tercatat"),
    "monetary": ("Total belanja Rp{v:,.0f}", "Total belanja Rp{v:,.0f}"),
    "avg_order_value": ("Rata-rata belanja Rp{v:,.0f} per transaksi", "Rata-rata belanja Rp{v:,.0f} per transaksi"),
    "tenure_days": ("Menjadi pelanggan selama {v:.0f} hari", "Menjadi pelanggan selama {v:.0f} hari"),
    "unique_products": ("Membeli {v:.0f} produk/layanan berbeda", "Membeli {v:.0f} produk/layanan berbeda"),
    "avg_days_between_trx": ("Jarak rata-rata antartransaksi {v:.0f} hari", "Jarak rata-rata antartransaksi {v:.0f} hari"),
    "recency_to_avg_gap": ("Jeda sejak transaksi terakhir {v:.1f}x jarak belanja biasanya",
                           "Jeda sejak transaksi terakhir {v:.1f}x jarak belanja biasanya"),
}

FEATURE_SEED = [
    ("recency", "INTEGER", "Hari sejak transaksi Completed terakhir sampai tanggal cutoff",
     "date_diff('day', max(transaction_date), cutoff)", "Tidak dihitung bila belum ada transaksi (pelanggan tidak diskor)"),
    ("frequency", "INTEGER", "Jumlah transaksi Completed sampai cutoff",
     "count(DISTINCT transaction_id)", "0 transaksi = tidak diskor"),
    ("monetary", "DOUBLE", "Total final_amount transaksi Completed sampai cutoff", "sum(final_amount)", "Tidak ada"),
    ("avg_order_value", "DOUBLE", "Rata-rata nilai per transaksi", "monetary / frequency", "Tidak ada"),
    ("tenure_days", "INTEGER", "Hari sejak registrasi sampai cutoff", "date_diff('day', registration_date, cutoff)",
     "Pelanggan yang registrasi setelah cutoff tidak diskor"),
    ("unique_products", "INTEGER", "Jumlah item_code berbeda yang dibeli", "count(DISTINCT item_code)", "0 bila tidak ada item"),
    ("avg_days_between_trx", "DOUBLE", "Rata-rata jarak hari antartanggal transaksi",
     "(max-min tanggal) / (jumlah tanggal - 1)", "0 bila hanya satu tanggal transaksi"),
    ("recency_to_avg_gap", "DOUBLE", "Recency dibagi jarak belanja biasa (atau tenure)",
     "recency / greatest(coalesce(avg_days_between_trx, tenure_days, 1), 1)", "Memakai tenure bila jarak tidak ada"),
]

LEAKAGE_WORDS = ("current_date", "now()", "today", "hari ini", "after_cutoff", "setelah cutoff", "future",
                 "masa depan", "label", "churn_pred", "churn_prob")


# ---------------------------------------------------------------- helpers

def _actor(user: AuthUser) -> tuple[str, str]:
    return user.user_id, user.role


@lru_cache(maxsize=1)
def artifacts() -> dict[str, Any]:
    return json.loads(ARTIFACTS.read_text(encoding="utf-8")) if ARTIFACTS.is_file() else {}


def simulation_date() -> date:
    """The platform runs on synthetic history: 'today' for scoring is the last data date."""
    configured = os.getenv("VTEKI_SIMULATION_DATE")
    if configured:
        return date.fromisoformat(configured)
    found = query_rows("SELECT max(transaction_date) AS d FROM transactions")[0]["d"]
    return found or date.fromisoformat(PREDICTION_DATE)


def band(prob: float | None) -> str | None:
    """The churn model's own bands (churn_model.json), the same everywhere in the app."""
    from services.model_bands import band_of

    return band_of(prob)


def restricted_terms() -> dict[str, str]:
    terms = dict(DEFAULT_RESTRICTED)
    with connection() as conn:
        for r in rows(conn, "SELECT term, category FROM restricted_attributes"):
            terms[r["term"]] = r["category"]
    return terms


def check_restricted(text: str, *, point: str, user: AuthUser | None, entity: str) -> list[str]:
    """Returns the restricted terms found and logs the block (FR-PCA-002)."""
    found = find_restricted(text, restricted_terms())
    if found:
        actor, role = _actor(user) if user else ("system", "system")
        with connection() as conn:
            audit(conn, entity_type="restricted_attribute", entity_id=entity, action="RESTRICTED_ATTRIBUTE_BLOCKED",
                  actor_user_id=actor, actor_role=role, detail={"point": point, "terms": found})
    return found


# ---------------------------------------------------------------- seed

def _band_version() -> str:
    from services.model_bands import churn_bands

    b = churn_bands()
    return f"{b.get('version') or BAND_VERSION}:{'/'.join(str(c) for c in b['cuts'][1:-1])}"


def seed_governance() -> None:
    """Idempotent seed of the registries with what the platform actually runs."""
    try:
        _seed_governance()
    finally:
        try:
            sync_pipeline_models()
        except Exception:
            import logging

            logging.getLogger("vteki.governance").exception("Registry sync failed")


def _seed_governance() -> None:
    art = artifacts()
    now = now_iso()
    with connection() as conn:
        if not conn.execute("SELECT count(*) FROM model_registry").fetchone()[0]:
            lr = art.get("models", {}).get("logistic_regression", {})
            churn_evidence = {
                "evaluation": {"test_cutoff": art.get("design", {}).get("test_cutoff"), "metrics": lr,
                               "baselines": {k: v for k, v in art.get("models", {}).items() if k != "logistic_regression"},
                               "rows": art.get("rows"), "cv_roc_auc": art.get("cv_roc_auc")},
                "explainability": {"method": "Koefisien terstandardisasi (global) + kontribusi koefisien x z-score (lokal)",
                                   "global": art.get("coefficients_standardized")},
                "calibration": art.get("calibration_test"),
                "leakage_check": art.get("leakage_test"),
                "segment_performance": art.get("segment_performance_test"),
                "label": art.get("design", {}).get("label"),
            }
            entries = [
                ("churn-lr-legacy", "CHURN", "legacy", "Logistic Regression (fitur dihitung dari 'hari ini')", "RETIRED",
                 90, "data_science", {"evaluation": {"note": "Kode pelatihan tidak tersedia; P = R = F1 = 0,70"}},
                 "Dipensiunkan: kebocoran tanggal (recency/tenure dihitung dari hari ini)."),
                (CHURN_MODEL_ID, "CHURN", "2026-06-29", "Logistic Regression, 8 fitur, C = 10, StandardScaler", "ACTIVE",
                 90, "data_science", churn_evidence, "Divalidasi: evaluasi out-of-time, kalibrasi, uji kebocoran lolos."),
            ]
            team = query_rows("SELECT any_value(propensity_version) AS v, max(as_of_date) AS d FROM propensity_scores") \
                if _table_exists("propensity_scores") else [{"v": None, "d": None}]
            for target, window in (("REPEAT_BUY", 30), ("WINBACK", 60), ("HIGH_VALUE", 30)):
                entries.append((f"propensity-{target.lower()}", f"PROPENSITY_{target}", str(team[0]["v"] or "tim"),
                                "Skor dari output Kelompok A", "PENDING_VALIDATION", window, "data_science",
                                {"source": f"propensity_scores (as_of {team[0]['d']})"},
                                "Belum bisa diaktifkan: laporan evaluasi, kalibrasi dan uji kebocoran belum dilampirkan."))
            entries.append(("clv-historical", "CLV", "tim", "CLV historis dari output tim (frequency x AOV)", "ACTIVE",
                            None, "data_science", {"method": "historis", "note": "Dinyatakan sebagai pendapatan, bukan laba"},
                            "Metode historis (FRD Q-04)."))
            for e in entries:
                conn.execute("INSERT INTO model_registry VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             (e[0], e[1], e[2], e[3], e[4], e[5], e[6], json.dumps(e[7]),
                              "seed-validator" if e[4] == "ACTIVE" else None,
                              "model_validator" if e[4] == "ACTIVE" else None, e[8], now, now))
        if not conn.execute("SELECT count(*) FROM feature_registry").fetchone()[0]:
            for name, dtype, definition, calc, missing in FEATURE_SEED:
                conn.execute("INSERT INTO feature_registry VALUES (?, 1, 'ACTIVE', 'customer', ?, ?, ?, ?, ?, ?, "
                             "'MODEL', 'Kelompok A', ?, ?)",
                             (name, dtype, definition,
                              "transactions (status Completed), transaction_items, crm_customers",
                              calc, "Seluruh riwayat sampai tanggal cutoff (point-in-time)", missing, now, now))
            for name, definition, source in (
                    ("open_complaints", "Jumlah komplain berstatus terbuka", "complaints"),
                    ("consent_channel", "Consent per kanal (email, sms, whatsapp, push)", "customer_consents"),
                    ("commercial_contacts_14d", "Kontak komersial 14 hari terakhir", "nba_executions (platform)")):
                conn.execute("INSERT INTO feature_registry VALUES (?, 1, 'ACTIVE', 'customer', 'INTEGER', ?, ?, ?, ?, "
                             "'Tidak ada = dianggap gagal pemeriksaan', 'RULE', 'Kelompok B', ?, ?)",
                             (name, definition, source, "Dihitung saat keputusan", "Saat keputusan dibuat", now, now))
        if not conn.execute("SELECT count(*) FROM policy_rules").fetchone()[0]:
            engine = "decision_workflow_service.evaluate_policy"
            for rid, rtype, scope, cond, code, enforced in (
                    ("CONSENT", "ELIGIBILITY", "global", "Consent kanal = true dan record consent tunggal", "CONSENT_BLOCKED", engine),
                    ("EXCL_OPEN_COMPLAINT", "EXCLUSION", "aksi komersial", "Komplain terbuka > 0", "EXCL_OPEN_COMPLAINT", engine),
                    ("HOLDOUT", "EXCLUSION", "campaign", "Pelanggan di grup CONTROL kampanye lain", "HELD_OUT", engine),
                    ("FREQUENCY_CAP", "CONTACT_POLICY", "global", "Maks 2 kontak komersial per 14 hari", "FREQUENCY_CAP", engine),
                    ("QUIET_HOURS", "CONTACT_POLICY", "global", "Tidak ada kontak komersial 20:00-08:00 WIB", "QUIET_HOURS", engine),
                    ("INCENTIVE_CAP", "ELIGIBILITY", "campaign", "Diskon > 20% butuh persetujuan; > 30% ditolak",
                     "INCENTIVE_NOT_APPROVED", "decision_workflow_service.set_fact_package")):
                conn.execute("INSERT INTO policy_rules VALUES (?, 1, ?, ?, ?, ?, 'ACTIVE', ?, 'seed', ?)",
                             (rid, rtype, scope, cond, code, enforced, now))


def _table_exists(name: str) -> bool:
    return bool(query_rows("SELECT count(*) AS n FROM information_schema.tables WHERE table_name = ?", [name])[0]["n"])


# ---------------------------------------------------------------- predictions & reason codes

def _churn_artifact() -> dict[str, Any]:
    try:
        found = query_rows("SELECT content_json FROM model_artifacts WHERE artifact = 'churn_model'")
        return json.loads(found[0]["content_json"]) if found else {}
    except Exception:
        return {}


def prediction_date() -> str:
    """Tanggal skor churn di database aktif (perusahaan dari menu Admin) atau data contoh."""
    return _churn_artifact().get("prediction_date") or PREDICTION_DATE


def _stored_reasons(customer_id: str, top: int) -> list[dict[str, Any]]:
    """Alasan yang disimpan saat inferensi (model non-linear: kontribusi SHAP/pred_contrib)."""
    if not _table_exists("churn_predictions"):
        return []
    found = query_rows("SELECT reason_code_1, reason_code_2, reason_code_3 FROM churn_predictions "
                       "WHERE customer_id = ?", [customer_id])
    out = []
    for text in (found[0].values() if found else []):
        if not text:
            continue
        code, _, rest = str(text).partition(": ")
        body, _, arah = rest.rpartition(" — ")
        up = "meningkatkan" in arah or "menaikkan" in arah
        out.append({"feature": code.lower(), "value": None, "contribution": None,
                    "direction": "MENAIKKAN_RISIKO" if up else "MENURUNKAN_RISIKO",
                    "text": f"{body or rest} ({'menaikkan' if up else 'menurunkan'} risiko)"})
    return out[:top]


def _reason_codes(row: dict[str, Any], top: int = 3) -> list[dict[str, Any]]:
    sources = _pipeline_sources()
    if "churn_model" in sources and "coef" not in sources["churn_model"][0]:
        return _stored_reasons(row.get("customer_id"), top)
    if "churn_model" in sources:  # the model that produced the stored scores
        m = sources["churn_model"][0]
        coef = dict(zip(m["features"], m["coef"]))
        mean, scale = dict(zip(m["features"], m["mean"])), dict(zip(m["features"], m["scale"]))
    else:
        art = artifacts().get("artifacts", {})
        coef = artifacts().get("coefficients_standardized", {})
        mean, scale = art.get("scaler_mean", {}), art.get("scaler_scale", {})
    out = []
    for f, c in coef.items():
        value = row.get(f)
        if value is None or not scale.get(f):
            continue
        contribution = c * (float(value) - mean[f]) / scale[f]
        up = contribution > 0
        text = FEATURE_TEXT[f][0 if up else 1].format(v=float(value))
        out.append({"feature": f, "value": float(value), "contribution": round(contribution, 4),
                    "direction": "MENAIKKAN_RISIKO" if up else "MENURUNKAN_RISIKO",
                    "text": f"{text} ({'menaikkan' if up else 'menurunkan'} risiko)"})
    out.sort(key=lambda r: -abs(r["contribution"]))
    return out[:top]


def _model_status(model_type: str) -> dict[str, Any] | None:
    with connection() as conn:
        found = rows(conn, "SELECT * FROM model_registry WHERE model_type = ? ORDER BY "
                           "CASE status WHEN 'ACTIVE' THEN 0 WHEN 'SUSPENDED' THEN 1 ELSE 2 END, updated_at DESC LIMIT 1",
                     [model_type])
    return found[0] if found else None


def churn_model_available() -> bool:
    status = _model_status("CHURN")
    return bool(status) and status["status"] == "ACTIVE"


def churn_predictions(customer_ids: list[str]) -> dict[str, dict[str, Any]]:
    if not customer_ids:
        return {}
    found = query_rows("SELECT * FROM dataset_churn_predicted WHERE list_contains(?, customer_id)", [customer_ids])
    stored_band = {r["customer_id"]: r["band"] for r in query_rows(
        "SELECT customer_id, band FROM churn_predictions WHERE list_contains(?, customer_id)", [customer_ids])} \
        if _table_exists("churn_predictions") else {}
    model = _model_status("CHURN")
    art = _churn_artifact()
    window = int(art.get("outcome_window_days") or 90)
    valid_until = date.fromisoformat(prediction_date()) + timedelta(days=SCORE_VALID_DAYS)
    expired = simulation_date() > valid_until
    out = {}
    for r in found:
        prob = r.get("churn_prob")
        out[r["customer_id"]] = {
            "customer_id": r["customer_id"], "prediction_type": "CHURN",
            "score": prob, "band": stored_band.get(r["customer_id"]) or band(prob), "band_version": _band_version(),
            "reason_codes": _reason_codes(r),
            "model_version": model["model_id"] if model else None,
            "model_status": model["status"] if model else "MISSING",
            "prediction_date": prediction_date(), "valid_until": valid_until.isoformat(),
            "validity": "SCORE_EXPIRED" if expired else "VALID",
            "simulation_date": simulation_date().isoformat(),
            "definition": f"Churn = tidak ada transaksi Completed dalam {window} hari setelah tanggal prediksi",
            "outcome_window_days": window,
        }
    return out


def prediction_for(customer_id: str) -> dict[str, Any]:
    crm_id = _crm_id(customer_id)
    found = churn_predictions([crm_id]).get(crm_id)
    if found and found.get("score") is None:
        found = _rescored_prediction(crm_id, found) or found
    if not found or found.get("score") is None:
        return {"success": True, "data": {"customer_id": crm_id, "status": "NOT_SCORED",
                                          "reason": _not_scored_reason(crm_id, found)},
                "message": "Not scored.", "status": "PARTIAL"}
    return {"success": True, "data": found, "message": "Churn prediction with reason codes.", "status": "OK"}


def _not_scored_reason(crm_id: str, found: dict[str, Any] | None) -> str:
    if not found:
        return "Pelanggan belum punya transaksi sebelum tanggal prediksi."
    try:
        from golden_ids import pending_customer_ids

        if crm_id in set(pending_customer_ids()):
            return "Identitas pelanggan masih dalam antrean review; skor ditahan sampai reviewer memutuskan."
    except Exception:
        pass
    return "Tidak diskor: lebih dari 180 hari tanpa transaksi (di luar populasi model)."


def _rescored_prediction(crm_id: str, base: dict[str, Any]) -> dict[str, Any] | None:
    """Score from the stored model after a manual identity decision (scoring only, no retraining)."""
    try:
        from golden_ids import crm_customers_for_golden_id, get_golden_customer_id_map, pending_customer_ids
        from services import rescore_service

        if crm_id in set(pending_customer_ids()) or not rescore_service.artifacts_available():
            return None
        golden = get_golden_customer_id_map([crm_id]).get(crm_id)
        if not golden:
            return None
        result = rescore_service.latest([golden]).get(golden)
        if result is None:
            crm_ids = crm_customers_for_golden_id(golden) or [crm_id]
            result = rescore_service.score_customer(crm_ids)
        churn = result.get("churn") or {}
        if churn.get("score") is None:
            return None
        return {**base, "score": churn["score"], "band": churn["band"],
                "reason_codes": [{"feature": f"reason_{i}", "text": t}
                                 for i, t in enumerate(churn.get("reasons") or [], start=1)],
                "model_version": churn.get("model_version") or base.get("model_version"),
                "model_status": base.get("model_status") if base.get("model_version") else "ACTIVE",
                "golden_customer_id": golden, "rescored": True,
                "rescore_note": "Diskor ulang dengan model tersimpan setelah keputusan identitas (tanpa melatih ulang)."}
    except Exception:
        return None


def _crm_id(customer_id: str) -> str:
    if customer_id.upper().startswith("GLD") and _table_exists("golden_customer_map"):
        found = query_rows("SELECT crm_customer_id FROM golden_customer_map WHERE golden_customer_id = ? "
                           "ORDER BY crm_customer_id LIMIT 1", [customer_id])
        if found:
            return found[0]["crm_customer_id"]
    return customer_id


# ---------------------------------------------------------------- model registry

PIPELINE_MODELS = (
    # artifact, report, registry type, algorithm text, outcome window
    ("churn_model", "churn_model_report.json", "CHURN", "Logistic Regression (StandardScaler), fitur point-in-time", 90),
    ("svc_booking_model", "svc_booking_report.json", "PROPENSITY_SERVICE_BOOKING",
     "Logistic Regression: peluang booking layanan 30 hari", 30),
    ("retail_purchase_model", "retail_purchase_report.json", "PROPENSITY_RETAIL_PURCHASE",
     "Logistic Regression: peluang beli produk 30 hari", 30),
    ("clv_rules", "clv_report.json", "CLV", "Rumus: nilai historis bersih + nilai 12 bulan ke depan x peluang bertahan", None),
    ("rfm_rules", "rfm_report.json", "RFM", "Skor kuintil R/F/M 12 bulan + aturan segmen", None),
    ("lifecycle_rules", "lifecycle_report.json", "LIFECYCLE", "Aturan stage berdasarkan hari sejak transaksi", None),
    ("nba_rules", "nba_report.json", "NBA_RULES", "Aturan NBA: consent → kelayakan → frekuensi → nilai harapan", None),
)
RULE_TYPES = {"CLV", "RFM", "LIFECYCLE", "NBA_RULES"}


def _db_key() -> str:
    import os

    from database import current_database_path

    path = current_database_path()
    try:
        return f"{path}:{os.path.getmtime(path)}"
    except OSError:
        return str(path)


def _pipeline_sources() -> dict[str, tuple[dict[str, Any], dict[str, Any], str]]:
    """artifact -> (artifact json, report json, sha256) from hasil.duckdb, if it has them (cached per file)."""
    return _pipeline_sources_cached(_db_key())


_SYNCED: set[str] = set()


@lru_cache(maxsize=4)
def _pipeline_sources_cached(_key: str) -> dict[str, tuple[dict[str, Any], dict[str, Any], str]]:
    if not (_table_exists("model_artifacts") and _table_exists("model_reports")):
        return {}
    arts = {r["artifact"]: r for r in query_rows("SELECT artifact, content_json, sha256 FROM model_artifacts")}
    reports = {r["report_file"]: json.loads(r["content_json"])
               for r in query_rows("SELECT report_file, content_json FROM model_reports")}
    out = {}
    for artifact, report, *_ in PIPELINE_MODELS:
        if artifact in arts:
            out[artifact] = (json.loads(arts[artifact]["content_json"]), reports.get(report, {}), arts[artifact]["sha256"])
    return out


def _pipeline_evidence(artifact: str, model: dict[str, Any], report: dict[str, Any], sha: str) -> dict[str, Any]:
    base = {"source": f"hasil.duckdb: model_artifacts/{artifact} + model_reports", "sha256": sha,
            "limitations": report.get("limitations")}
    if "ml_evaluation" in model:            # model dari menu Admin (LightGBM / XGBoost / LR hasil retrain)
        return {**base, "evaluation": model["ml_evaluation"], "label": model.get("labels"),
                "source": model.get("source") or base["source"]}
    if "coef" not in model:
        keys = [k for k in report if k.startswith("validation") or k in ("summary", "formula", "decision_mix",
                                                                           "no_action_share", "rules_first_match")]
        return {**base, "evaluation": {k: report[k] for k in keys}}
    metrics = report.get("metrics_test", {})
    return {**base,
            "evaluation": {"test_months": (report.get("split") or {}).get("test"), "split": report.get("split"),
                           "metrics": metrics.get("logistic_regression"),
                           "baselines": {k: v for k, v in metrics.items()
                                         if k not in ("logistic_regression", "classification_threshold")},
                           "classification_threshold": metrics.get("classification_threshold"),
                           "chosen_C": report.get("chosen_C")},
            "explainability": {"method": "Koefisien pada fitur terstandardisasi (global) + koefisien x z-score (lokal)",
                               "global": dict(zip(model["features"], model["coef"]))},
            "calibration": report.get("calibration_test"),
            "leakage_check": {"features_unchanged": bool(report.get("leakage_test_passed")),
                              "test": "Fitur dihitung ulang dengan data sampai tanggal cutoff saja; hasil harus sama"},
            "segment_performance": report.get("segment_performance_test"),
            "label": report.get("label_definition")}


def sync_pipeline_models() -> None:
    """The registry lists the models hasil.duckdb actually uses. A new or changed artifact is added as
    ACTIVE (its evaluation comes with it from the pipeline report) and the entries it replaces are retired."""
    key = _db_key()
    if key in _SYNCED:
        return
    sources = _pipeline_sources()
    if not sources:
        return
    _SYNCED.add(key)
    now = now_iso()
    with connection() as conn:
        for artifact, _report, mtype, algorithm, window in PIPELINE_MODELS:
            if artifact not in sources:
                continue
            model, report, sha = sources[artifact]
            version = model.get("model_version") or model.get("method_version") or model.get("rule_version") or artifact
            evidence = _pipeline_evidence(artifact, model, report, sha)
            algorithm = model.get("algorithm_text") or algorithm
            found = rows(conn, "SELECT evidence_json, status FROM model_registry WHERE model_id = ?", [version])
            same = bool(found) and json.loads(found[0]["evidence_json"]).get("sha256") == sha
            if same and found[0]["status"] == "ACTIVE":
                continue
            reason = (f"Model yang dipakai aplikasi (hasil.duckdb). Bukti evaluasi dari laporan pipeline; "
                      f"sha256 {sha[:12]}.")
            if found:
                # model yang dipakai database aktif selalu ACTIVE (mis. setelah perusahaan aktif diganti kembali)
                conn.execute("UPDATE model_registry SET evidence_json = ?, status_reason = ?, status = 'ACTIVE', "
                             "updated_at = ? WHERE model_id = ?", (json.dumps(evidence), reason, now, version))
                action = "MODEL_EVIDENCE_REFRESHED" if not same else "MODEL_REACTIVATED"
            else:
                conn.execute("INSERT INTO model_registry VALUES (?, ?, ?, ?, 'ACTIVE', ?, 'data_science', ?, ?, ?, ?, ?, ?)",
                             (version, mtype, version, algorithm, window, json.dumps(evidence),
                              "laporan pipeline", "pipeline", reason, now, now))
                action = "MODEL_REGISTERED_FROM_PIPELINE"
            audit(conn, entity_type="model", entity_id=version, action=action, actor_user_id="system",
                  actor_role="system", detail={"artifact": artifact, "sha256": sha})
            replaced_types = [mtype] + (["PROPENSITY_REPEAT_BUY", "PROPENSITY_WINBACK", "PROPENSITY_HIGH_VALUE"]
                                        if mtype.startswith("PROPENSITY_") else [])
            marks = ",".join("?" * len(replaced_types))
            for other in rows(conn, f"SELECT model_id FROM model_registry WHERE model_type IN ({marks}) "
                                    "AND status IN ('ACTIVE', 'PENDING_VALIDATION', 'EVALUATED', 'TRAINED', 'SUSPENDED') "
                                    "AND model_id <> ?", [*replaced_types, version]):
                conn.execute("UPDATE model_registry SET status = 'RETIRED', status_reason = ?, updated_at = ? "
                             "WHERE model_id = ?", (f"Digantikan {version} (model yang dipakai di hasil.duckdb)", now,
                                                    other["model_id"]))
                audit(conn, entity_type="model", entity_id=other["model_id"], action="MODEL_RETIRED",
                      actor_user_id="system", actor_role="system", detail={"replaced_by": version})


def current_churn_model_id() -> str:
    status = _model_status("CHURN")
    return status["model_id"] if status and status["status"] == "ACTIVE" else CHURN_MODEL_ID


def list_models() -> dict[str, Any]:
    try:
        sync_pipeline_models()
    except Exception:  # the registry still lists what it has
        import logging

        logging.getLogger("vteki.governance").exception("Registry sync failed")
    with connection() as conn:
        items = rows(conn, "SELECT * FROM model_registry ORDER BY model_type, created_at")
    for item in items:
        item["evidence"] = json.loads(item.pop("evidence_json"))
        item["missing_evidence"] = _missing_evidence(item)
    return {"success": True, "data": {"items": items, "lifecycle": [
        "TRAINED", "EVALUATED", "PENDING_VALIDATION", "ACTIVE", "REJECTED", "SUSPENDED", "RETIRED"],
        "rule": "Hanya peran yang berbeda dari pembuat model yang boleh mengaktifkan; satu versi ACTIVE per jenis."},
        "message": "Model registry.", "status": "OK"}


def _missing_evidence(model: dict[str, Any]) -> list[str]:
    if model["model_type"] in RULE_TYPES:
        return []
    ev = model["evidence"] if isinstance(model.get("evidence"), dict) else json.loads(model["evidence_json"])
    missing = [k for k in ("evaluation", "explainability", "calibration", "leakage_check") if not ev.get(k)]
    if ev.get("leakage_check") and not ev["leakage_check"].get("features_unchanged", False):
        missing.append("leakage_check (gagal)")
    return missing


def register_model(payload: dict[str, Any], *, user: AuthUser) -> dict[str, Any]:
    actor, role = _actor(user)
    evidence = payload.get("evidence") or {}
    if payload.get("copy_evidence_from"):
        with connection() as conn:
            src = rows(conn, "SELECT evidence_json FROM model_registry WHERE model_id = ?", [payload["copy_evidence_from"]])
        if not src:
            raise HTTPException(status_code=404, detail="Source model not found.")
        evidence = {**json.loads(src[0]["evidence_json"]), **evidence}
    model_id = f"{payload['model_type'].lower()}-{payload['version']}".replace(" ", "-")
    status = "EVALUATED" if evidence.get("evaluation") else "TRAINED"
    now = now_iso()
    with connection() as conn:
        if conn.execute("SELECT 1 FROM model_registry WHERE model_id = ?", (model_id,)).fetchone():
            raise HTTPException(status_code=409, detail=f"Model {model_id} already registered.")
        conn.execute("INSERT INTO model_registry VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?)",
                     (model_id, payload["model_type"], payload["version"], payload["algorithm"], status,
                      payload.get("outcome_window_days"), role, json.dumps(evidence), "Didaftarkan", now, now))
        audit(conn, entity_type="model", entity_id=model_id, action="MODEL_TRAINING_COMPLETED",
              actor_user_id=actor, actor_role=role, detail={"status": status})
    return _model_detail(model_id, f"Model {model_id} registered as {status}.")


def _model_detail(model_id: str, message: str) -> dict[str, Any]:
    with connection() as conn:
        found = rows(conn, "SELECT * FROM model_registry WHERE model_id = ?", [model_id])
    if not found:
        raise HTTPException(status_code=404, detail="Model not found.")
    item = found[0]
    item["evidence"] = json.loads(item.pop("evidence_json"))
    item["missing_evidence"] = _missing_evidence(item)
    return {"success": True, "data": item, "message": message, "status": "OK"}


def transition_model(model_id: str, *, action: str, reason: str, user: AuthUser) -> dict[str, Any]:
    actor, role = _actor(user)
    with connection() as conn:
        found = rows(conn, "SELECT * FROM model_registry WHERE model_id = ?", [model_id])
        if not found:
            raise HTTPException(status_code=404, detail="Model not found.")
        model = found[0]
        model["evidence"] = json.loads(model["evidence_json"])
        status = model["status"]
        allowed = {
            "submit": ({"TRAINED", "EVALUATED"}, "PENDING_VALIDATION"),
            "promote": ({"PENDING_VALIDATION", "SUSPENDED"}, "ACTIVE"),
            "reject": ({"PENDING_VALIDATION", "EVALUATED", "TRAINED"}, "REJECTED"),
            "suspend": ({"ACTIVE"}, "SUSPENDED"),
            "retire": ({"ACTIVE", "SUSPENDED", "REJECTED", "EVALUATED", "TRAINED"}, "RETIRED"),
        }
        if action not in allowed:
            raise HTTPException(status_code=422, detail="Unknown action.")
        sources, target = allowed[action]
        if status not in sources:
            raise HTTPException(status_code=409, detail=f"Cannot {action} a {status} model.")
        if action == "promote":
            if role == model["author_role"]:
                audit(conn, entity_type="model", entity_id=model_id, action="MODEL_PROMOTION_REFUSED",
                      actor_user_id=actor, actor_role=role, detail={"reason": "author cannot validate own model"})
                raise HTTPException(status_code=403, detail="Pembuat model tidak boleh memvalidasi modelnya sendiri.")
            missing = _missing_evidence(model)
            if missing:
                audit(conn, entity_type="model", entity_id=model_id, action="MODEL_PROMOTION_REFUSED",
                      actor_user_id=actor, actor_role=role, detail={"missing": missing})
                raise HTTPException(status_code=409, detail=f"Promosi ditolak, bukti belum lengkap: {', '.join(missing)}.")
            gate = quality_gate()
            if gate["blocked"]:
                raise HTTPException(status_code=409,
                                    detail="Promosi ditolak: ada peringatan kualitas data yang belum diakui.")
            for other in rows(conn, "SELECT model_id FROM model_registry WHERE model_type = ? AND status = 'ACTIVE' "
                                    "AND model_id <> ?", [model["model_type"], model_id]):
                conn.execute("UPDATE model_registry SET status = 'RETIRED', status_reason = ?, updated_at = ? "
                             "WHERE model_id = ?", (f"Digantikan {model_id}", now_iso(), other["model_id"]))
                audit(conn, entity_type="model", entity_id=other["model_id"], action="MODEL_RETIRED",
                      actor_user_id=actor, actor_role=role, detail={"replaced_by": model_id})
        conn.execute("UPDATE model_registry SET status = ?, status_reason = ?, updated_at = ?"
                     + (", validated_by = ?, validated_role = ?" if action == "promote" else "")
                     + " WHERE model_id = ?",
                     (target, reason, now_iso(), *((actor, role) if action == "promote" else ()), model_id))
        event = {"promote": "MODEL_PROMOTED" if status != "SUSPENDED" else "MODEL_REACTIVATED",
                 "reject": "MODEL_REJECTED", "suspend": "MODEL_SUSPENDED", "retire": "MODEL_RETIRED",
                 "submit": "MODEL_SUBMITTED_FOR_VALIDATION"}[action]
        audit(conn, entity_type="model", entity_id=model_id, action=event, actor_user_id=actor, actor_role=role,
              detail={"from": status, "to": target, "reason": reason})
    return _model_detail(model_id, f"{model_id}: {status} -> {target}.")


# ---------------------------------------------------------------- explainability & drift

def explainability() -> dict[str, Any]:
    sources = _pipeline_sources()
    if "churn_model" in sources and "coef" not in sources["churn_model"][0]:
        model = sources["churn_model"][0]
        imp = model.get("importance") or {}
        total = sum(abs(v) for v in imp.values()) or 1
        signed = model.get("importance_kind") == "coef"
        items = sorted(({"feature": f, "coefficient": v if signed else None, "importance": abs(v) / total,
                         "direction": ("menaikkan risiko bila nilainya naik" if v > 0 else "menurunkan risiko bila nilainya naik")
                         if signed else "arah per pelanggan, lihat alasan di Customer 360"}
                        for f, v in imp.items()), key=lambda r: -r["importance"])
        ev = model.get("ml_evaluation") or {}
        return {"success": True, "data": {
            "model_id": model.get("model_version"), "explainer_method":
                f"{model.get('algorithm_text')}: bobot global = "
                + ("|koefisien| fitur terstandardisasi" if signed else "feature importance model")
                + "; alasan per pelanggan = kontribusi fitur saat inferensi",
            "explainer_version": "admin-v1", "global": items, "calibration": [], "segment_performance": [],
            "evaluation": ev.get("metrics", {}), "leakage_test": {"features_unchanged": True}},
            "message": "Global importance of the active company model.", "status": "OK"}
    if "churn_model" in sources:
        model, report, _sha = sources["churn_model"]
        coef = dict(zip(model["features"], model["coef"]))
        total = sum(abs(v) for v in coef.values()) or 1
        items = sorted(({"feature": f, "coefficient": v, "importance": abs(v) / total,
                         "direction": "menaikkan risiko bila nilainya naik" if v > 0 else "menurunkan risiko bila nilainya naik"}
                        for f, v in coef.items()), key=lambda r: -r["importance"])
        return {"success": True, "data": {
            "model_id": model.get("model_version"), "explainer_method":
                "Koefisien Logistic Regression pada fitur terstandardisasi; lokal = koefisien x z-score per pelanggan",
            "explainer_version": "coef-v1", "global": items,
            "calibration": report.get("calibration_test", []),
            "segment_performance": report.get("segment_performance_test", []),
            "evaluation": report.get("metrics_test", {}),
            "leakage_test": {"features_unchanged": bool(report.get("leakage_test_passed"))}},
            "message": "Global importance, calibration and segment-level performance (model in hasil.duckdb).",
            "status": "OK"}
    coef = artifacts().get("coefficients_standardized", {})
    total = sum(abs(v) for v in coef.values()) or 1
    items = sorted(({"feature": f, "coefficient": v, "importance": abs(v) / total,
                     "direction": "menaikkan risiko bila nilainya naik" if v > 0 else "menurunkan risiko bila nilainya naik"}
                    for f, v in coef.items()), key=lambda r: -r["importance"])
    return {"success": True, "data": {"model_id": CHURN_MODEL_ID, "explainer_method":
            "Koefisien Logistic Regression pada fitur terstandardisasi; lokal = koefisien x z-score per pelanggan",
            "explainer_version": "coef-v1", "global": items,
            "calibration": artifacts().get("calibration_test", []),
            "segment_performance": artifacts().get("segment_performance_test", []),
            "evaluation": artifacts().get("models", {}),
            "leakage_test": artifacts().get("leakage_test")},
            "message": "Global importance, calibration and segment-level performance.", "status": "OK"}


def _psi(expected: list[float], actual: list[float]) -> float:
    total = 0.0
    for e, a in zip(expected, actual):
        e, a = max(e, 1e-4), max(a, 1e-4)
        total += (a - e) * math.log(a / e)
    return total


@lru_cache(maxsize=1)
def _drift_snapshot() -> dict[str, Any]:
    art = artifacts().get("artifacts", {})
    quantiles = art.get("train_feature_quantiles", {})
    features = []
    if quantiles:
        values = query_rows(f"SELECT {', '.join(quantiles)} FROM dataset_churn_predicted WHERE recency IS NOT NULL")
        n = len(values) or 1
        for f, cuts in quantiles.items():
            counts = [0] * (len(cuts) + 1)
            for r in values:
                v = float(r[f] or 0)
                counts[sum(1 for c in cuts if v > c)] += 1
            actual = [c / n for c in counts]
            psi = _psi([0.1] * 10, actual)
            features.append({"feature": f, "psi": round(psi, 4), "reference": "populasi latih (cutoff 2025-12-31)",
                             "current": f"populasi skoring ({prediction_date()})",
                             "status": "ALERT" if psi > PSI_ALERT else "WARNING" if psi > PSI_WARNING else "STABLE",
                             "current_share_by_decile": [round(a, 4) for a in actual]})
    mix = query_rows("SELECT churn_prob FROM dataset_churn_predicted")
    train_h = art.get("train_score_histogram", [])
    # current score histogram from the scores in hasil.duckdb (10 equal bins on [0, 1])
    score_h = [0] * 10
    for r in mix:
        if r["churn_prob"] is not None:
            score_h[min(int(float(r["churn_prob"]) * 10), 9)] += 1
    score_psi = None
    if train_h and sum(score_h):
        score_psi = _psi([c / sum(train_h) for c in train_h], [c / sum(score_h) for c in score_h])
    bands: dict[str, int] = {}
    for r in mix:
        b = band(r["churn_prob"]) or "NOT_SCORED"
        bands[b] = bands.get(b, 0) + 1
    return {"features": features,
            "score_distribution": {"psi": round(score_psi, 4) if score_psi is not None else None,
                                   "status": None if score_psi is None else "ALERT" if score_psi > PSI_ALERT
                                   else "WARNING" if score_psi > PSI_WARNING else "STABLE",
                                   "train_histogram": train_h, "current_histogram": score_h},
            "band_mix": bands, "prediction_volume": len(mix),
            "not_scored_note": "NOT_SCORED = pelanggan yang > 180 hari tidak belanja (di luar populasi model churn) "
                               "atau belum punya transaksi; mereka ditangani lewat reaktivasi, bukan skor churn.",
            "thresholds": {"warning": PSI_WARNING, "alert": PSI_ALERT, "metric": "Population Stability Index"}}


def drift_report() -> dict[str, Any]:
    with connection() as conn:
        last = rows(conn, "SELECT run_id, alerts, run_by, run_at FROM monitoring_runs ORDER BY run_at DESC LIMIT 5")
    snap = _drift_snapshot()
    active = query_rows("""SELECT strftime(transaction_date, '%Y-%m') AS m, count(DISTINCT customer_id) AS n
                           FROM transactions WHERE status = 'Completed' GROUP BY 1 ORDER BY 1""")
    peak = max(active, key=lambda r: r["n"]) if active else None
    explanation = {
        "what": "PSI membandingkan sebaran fitur dan skor pada populasi saat model dilatih (pelanggan per 31 Des 2025) "
                "dengan populasi yang diskor sekarang. PSI > 0,25 berarti populasinya sudah banyak berubah.",
        "why_here": (f"Pelanggan aktif per bulan turun dari {peak['n']:,} ({peak['m']}) menjadi {active[-1]['n']:,} "
                     f"({active[-1]['m']}), sehingga recency, tenure dan jarak antar-transaksi bergeser. Ini perubahan "
                     "nyata pada perilaku pelanggan, bukan kesalahan data.") if peak else None,
        "action": "Tidak otomatis mematikan model. Peringatan ini mewajibkan evaluasi ulang: bandingkan skor dengan churn "
                  "yang benar-benar terjadi, dan latih ulang dengan cutoff terbaru (jalankan pipeline) bila kinerjanya turun.",
    }
    return {"success": True, "data": {**snap, "explanation": explanation, "model_id": current_churn_model_id(),
                                      "recent_runs": last},
            "message": "Drift: training population vs scoring population.", "status": "OK"}


def run_monitoring(*, user: AuthUser) -> dict[str, Any]:
    snap = _drift_snapshot()
    alerts = [f for f in snap["features"] if f["status"] == "ALERT"]
    if snap["score_distribution"]["status"] == "ALERT":
        alerts.append({"feature": "score_distribution", "psi": snap["score_distribution"]["psi"]})
    actor, role = _actor(user)
    run_id = "MON-" + new_id()[:12].upper()
    with connection() as conn:
        conn.execute("INSERT INTO monitoring_runs VALUES (?, ?, ?, ?, ?, ?)",
                     (run_id, current_churn_model_id(), json.dumps(snap), len(alerts), actor, now_iso()))
        for a in alerts:
            audit(conn, entity_type="model", entity_id=current_churn_model_id(), action="DRIFT_ALERT_RAISED",
                  actor_user_id=actor, actor_role=role,
                  detail={"metric": a["feature"], "psi": a["psi"], "threshold": PSI_ALERT, "run_id": run_id})
    return {"success": True, "data": {"run_id": run_id, "alerts": alerts, **snap},
            "message": f"{len(alerts)} drift alert(s). A validator may suspend the model.", "status": "OK"}


# ---------------------------------------------------------------- feature registry

def list_features() -> dict[str, Any]:
    with connection() as conn:
        items = rows(conn, "SELECT * FROM feature_registry ORDER BY feature_name, version")
    return {"success": True, "data": {"items": items, "metadata_required": [
        "definition", "data_source", "calculation", "time_window", "last update", "version", "missing_treatment"]},
            "message": "Feature registry.", "status": "OK"}


def create_feature_version(payload: dict[str, Any], *, user: AuthUser) -> dict[str, Any]:
    actor, role = _actor(user)
    text = " ".join(str(payload.get(k) or "") for k in
                    ("feature_name", "definition", "data_source", "calculation", "time_window"))
    found = check_restricted(text, point="FEATURE_DEFINITION", user=user, entity=payload["feature_name"])
    if found:
        raise HTTPException(status_code=422, detail=f"Feature memakai atribut terbatas: {', '.join(found)}.")
    leak = [w for w in LEAKAGE_WORDS if w in text.casefold()]
    if leak:
        with connection() as conn:
            audit(conn, entity_type="feature", entity_id=payload["feature_name"], action="FEATURE_DEFINITION_REJECTED",
                  actor_user_id=actor, actor_role=role, detail={"leakage_terms": leak})
        raise HTTPException(status_code=422,
                            detail=f"Risiko kebocoran: definisi merujuk data setelah tanggal prediksi ({', '.join(leak)}).")
    with connection() as conn:
        version = (conn.execute("SELECT max(version) FROM feature_registry WHERE feature_name = ?",
                                (payload["feature_name"],)).fetchone()[0] or 0) + 1
        conn.execute("INSERT INTO feature_registry VALUES (?, ?, 'DRAFT', 'customer', ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
                     (payload["feature_name"], version, payload["dtype"], payload["definition"], payload["data_source"],
                      payload["calculation"], payload["time_window"], payload["missing_treatment"],
                      payload["allowed_use"], role, now_iso()))
        audit(conn, entity_type="feature", entity_id=f"{payload['feature_name']}:v{version}", action="FEATURE_DEFINITION_CREATED",
              actor_user_id=actor, actor_role=role, detail={"version": version})
    return {"success": True, "data": {"feature_name": payload["feature_name"], "version": version, "status": "DRAFT"},
            "message": f"Version {version} saved as DRAFT; earlier versions stay readable.", "status": "OK"}


def activate_feature(feature_name: str, version: int, *, user: AuthUser) -> dict[str, Any]:
    actor, role = _actor(user)
    if quality_gate()["blocked"]:
        raise HTTPException(status_code=409, detail="Aktivasi diblokir: peringatan kualitas data belum diakui.")
    with connection() as conn:
        found = conn.execute("SELECT status FROM feature_registry WHERE feature_name = ? AND version = ?",
                             (feature_name, version)).fetchone()
        if not found:
            raise HTTPException(status_code=404, detail="Feature version not found.")
        if found[0] != "DRAFT":
            raise HTTPException(status_code=409, detail=f"Only DRAFT can be activated (this is {found[0]}).")
        conn.execute("UPDATE feature_registry SET status = 'DEPRECATED' WHERE feature_name = ? AND status = 'ACTIVE'",
                     (feature_name,))
        conn.execute("UPDATE feature_registry SET status = 'ACTIVE', activated_at = ? WHERE feature_name = ? AND version = ?",
                     (now_iso(), feature_name, version))
        audit(conn, entity_type="feature", entity_id=f"{feature_name}:v{version}", action="FEATURE_DEFINITION_ACTIVATED",
              actor_user_id=actor, actor_role=role, detail={})
    return {"success": True, "data": {"feature_name": feature_name, "version": version, "status": "ACTIVE"},
            "message": "Activated; the previous active version is DEPRECATED but still readable.", "status": "OK"}


def run_leakage_test(*, user: AuthUser, customers: int = 60) -> dict[str, Any]:
    """Inject transactions dated after the cutoff into a scratch copy and recompute the features."""
    from apply_churn_cutoff_scores import FEATURE_SQL

    cutoff = "2026-03-31"
    mem = duckdb.connect()
    try:
        from database import current_database_path
        mem.execute(f"ATTACH '{current_database_path()}' AS h (READ_ONLY)")
        sample = [r[0] for r in mem.execute(
            f"SELECT DISTINCT customer_id FROM h.transactions WHERE transaction_date <= DATE '{cutoff}' "
            f"ORDER BY customer_id LIMIT {int(customers)}").fetchall()]
        mem.execute("CREATE TABLE crm_customers AS SELECT * FROM h.crm_customers WHERE list_contains(?, customer_id)", [sample])
        mem.execute("CREATE TABLE transactions AS SELECT * FROM h.transactions WHERE list_contains(?, customer_id)", [sample])
        mem.execute("CREATE TABLE transaction_items AS SELECT i.* FROM h.transaction_items i JOIN transactions t "
                    "USING (transaction_id)")
        sql = FEATURE_SQL.format(cutoff=cutoff) + " ORDER BY customer_id"
        before = mem.execute(sql).fetchall()
        mem.execute(f"""INSERT INTO transactions SELECT 'LEAK-' || customer_id, customer_id,
                        DATE '{cutoff}' + INTERVAL 7 DAY, branch_id, channel, payment_method, 9999999, 0, 9999999,
                        'Completed' FROM (SELECT DISTINCT ON (customer_id) * FROM transactions)""")
        injected = mem.execute("SELECT count(*) FROM transactions WHERE transaction_id LIKE 'LEAK-%'").fetchone()[0]
        after = mem.execute(sql).fetchall()
    finally:
        mem.close()
    unchanged = before == after
    actor, role = _actor(user)
    with connection() as conn:
        audit(conn, entity_type="feature", entity_id="churn-feature-set-v1", action="LEAKAGE_TEST_RUN",
              actor_user_id=actor, actor_role=role,
              detail={"customers": len(sample), "injected": injected, "unchanged": unchanged})
    return {"success": True, "data": {"as_of": cutoff, "customers": len(sample), "future_rows_injected": injected,
                                      "features_unchanged": unchanged, "passed": unchanged},
            "message": "Leakage test passed: injected future transactions changed no feature value."
            if unchanged else "Leakage test FAILED.", "status": "OK" if unchanged else "ERROR"}


# ---------------------------------------------------------------- restricted attributes & rules

def list_restricted() -> dict[str, Any]:
    terms = restricted_terms()
    with connection() as conn:
        blocks = rows(conn, "SELECT * FROM audit_log WHERE action = 'RESTRICTED_ATTRIBUTE_BLOCKED' "
                            "ORDER BY created_at DESC LIMIT 50")
    for b in blocks:
        b["detail"] = json.loads(b.pop("detail_json") or "{}")
    return {"success": True, "data": {"terms": [{"term": t, "category": c} for t, c in sorted(terms.items())],
                                      "enforcement_points": ["INGESTION", "FEATURE_DEFINITION", "RULE_DEFINITION",
                                                             "MESSAGE_GENERATION"],
                                      "blocks": blocks},
            "message": "Restricted attributes and recorded blocks.", "status": "OK"}


def add_restricted(term: str, category: str, *, user: AuthUser) -> dict[str, Any]:
    actor, role = _actor(user)
    with connection() as conn:
        conn.execute("INSERT OR IGNORE INTO restricted_attributes VALUES (?, ?, ?, ?)",
                     (term.casefold().strip(), category, actor, now_iso()))
        audit(conn, entity_type="restricted_attribute", entity_id=term, action="RESTRICTED_ATTRIBUTE_ADDED",
              actor_user_id=actor, actor_role=role, detail={"category": category})
    return list_restricted()


def check_text(text: str, *, point: str, user: AuthUser) -> dict[str, Any]:
    found = check_restricted(text, point=point, user=user, entity=point)
    return {"success": True, "data": {"point": point, "blocked": bool(found), "terms": found},
            "message": "Blocked." if found else "No restricted attribute.", "status": "OK"}


def list_rules() -> dict[str, Any]:
    with connection() as conn:
        items = rows(conn, "SELECT * FROM policy_rules ORDER BY rule_type, rule_id, version")
    return {"success": True, "data": {"items": items, "precedence": "Pengecualian selalu mengungguli kelayakan."},
            "message": "Versioned policy rules.", "status": "OK"}


def create_rule(payload: dict[str, Any], *, user: AuthUser) -> dict[str, Any]:
    actor, role = _actor(user)
    found = check_restricted(payload["condition_text"] + " " + payload["rule_id"], point="RULE_DEFINITION",
                             user=user, entity=payload["rule_id"])
    if found:
        raise HTTPException(status_code=422, detail=f"Aturan memakai atribut terbatas: {', '.join(found)}.")
    with connection() as conn:
        version = (conn.execute("SELECT max(version) FROM policy_rules WHERE rule_id = ?",
                                (payload["rule_id"],)).fetchone()[0] or 0) + 1
        conn.execute("INSERT INTO policy_rules VALUES (?, ?, ?, ?, ?, ?, 'DRAFT', ?, ?, ?)",
                     (payload["rule_id"], version, payload["rule_type"], payload["scope"], payload["condition_text"],
                      payload["reason_code"], "belum dijalankan mesin kebijakan (draf)", actor, now_iso()))
        audit(conn, entity_type="rule", entity_id=f"{payload['rule_id']}:v{version}", action="RULE_DRAFTED",
              actor_user_id=actor, actor_role=role, detail={"condition": payload["condition_text"]})
    return {"success": True, "data": {"rule_id": payload["rule_id"], "version": version, "status": "DRAFT"},
            "message": "Rule saved as a versioned draft.", "status": "OK"}


# ---------------------------------------------------------------- data quality & batches

QUALITY_SQL = [
    ("transactions.final_amount_invalid", "Validitas", "transactions",
     "SELECT avg(CASE WHEN final_amount IS NULL OR final_amount < 0 THEN 1.0 ELSE 0 END) AS v FROM transactions", 0.05, "max"),
    ("transactions.duplicate_id", "Keunikan", "transactions",
     "SELECT 1 - count(DISTINCT transaction_id) / count(*) AS v FROM transactions", 0.0, "max"),
    ("transactions.orphan_customer", "Integritas referensial", "transactions",
     "SELECT avg(CASE WHEN c.customer_id IS NULL THEN 1.0 ELSE 0 END) AS v FROM transactions t "
     "LEFT JOIN crm_customers c USING (customer_id)", 0.0, "max"),
    ("transactions.orphan_branch", "Integritas referensial", "transactions",
     "SELECT avg(CASE WHEN b.branch_id IS NULL THEN 1.0 ELSE 0 END) AS v FROM transactions t "
     "LEFT JOIN branches b USING (branch_id)", 0.0, "max"),
    ("crm_customers.email_missing", "Kelengkapan", "crm_customers",
     "SELECT avg(CASE WHEN email IS NULL OR email = '' THEN 1.0 ELSE 0 END) AS v FROM crm_customers", 0.05, "max"),
    ("crm_customers.duplicate_id", "Keunikan", "crm_customers",
     "SELECT 1 - count(DISTINCT customer_id) / count(*) AS v FROM crm_customers", 0.0, "max"),
    ("customer_consents.coverage", "Kelengkapan", "customer_consents",
     "SELECT count(DISTINCT customer_id) / (SELECT count(*) FROM crm_customers) AS v FROM customer_consents", 0.99, "min"),
]


@lru_cache(maxsize=1)
def _quality_values() -> list[dict[str, Any]]:
    out = []
    for metric, dim, entity, sql, threshold, kind in QUALITY_SQL:
        value = float(query_rows(sql)[0]["v"] or 0)
        ok = (value <= threshold) if kind == "max" else (value >= threshold)
        out.append({"metric": metric, "dimension": dim, "entity": entity, "value": round(float(value or 0), 6),
                    "threshold": threshold, "comparison": "<=" if kind == "max" else ">=",
                    "status": "PASS" if ok else "QUALITY_WARNING"})
    data_end = query_rows("SELECT max(transaction_date) AS d FROM transactions")[0]["d"]
    lag = (datetime.now(timezone.utc).date() - data_end).days if data_end else None
    out.append({"metric": "transactions.timeliness_days", "dimension": "Ketepatan waktu", "entity": "transactions",
                "value": lag, "threshold": 30, "comparison": "<=",
                "status": "PASS" if lag is not None and lag <= 30 else "QUALITY_WARNING",
                "note": f"Data transaksi terakhir {data_end}"})
    return out


def quality_report() -> dict[str, Any]:
    with connection() as conn:
        acks = rows(conn, "SELECT * FROM quality_acknowledgements ORDER BY acknowledged_at DESC")
    acked = {a["metric"] for a in acks}
    metrics = [{**m, "acknowledged": m["metric"] in acked} for m in _quality_values()]
    blocked = [m["metric"] for m in metrics if m["status"] == "QUALITY_WARNING" and not m["acknowledged"]]
    batches = []
    for table, label in (("team_output_imports", "Output tim (CSV)"), ("nba_decision_imports", "Keputusan NBA"),
                         ("churn_model_info", "Skor churn cutoff")):
        if _table_exists(table):
            for r in query_rows(f"SELECT * FROM {table}"):
                batches.append({"source": label, **{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}})
    return {"success": True, "data": {"metrics": metrics, "acknowledgements": acks, "blocked_by": blocked,
                                      "gate": "BLOCKED" if blocked else "OPEN", "batches": batches,
                                      "gate_rule": "Peringatan yang belum diakui memblokir aktivasi feature dan promosi model."},
            "message": "Data quality per entity.", "status": "OK"}


def quality_gate() -> dict[str, Any]:
    data = quality_report()["data"]
    return {"blocked": bool(data["blocked_by"]), "metrics": data["blocked_by"]}


def acknowledge_quality(metric: str, reason: str, *, user: AuthUser) -> dict[str, Any]:
    actor, role = _actor(user)
    found = next((m for m in _quality_values() if m["metric"] == metric), None)
    if not found:
        raise HTTPException(status_code=404, detail="Unknown metric.")
    with connection() as conn:
        conn.execute("INSERT INTO quality_acknowledgements VALUES (?, ?, ?, ?, ?, ?, ?)",
                     ("ACK-" + new_id()[:12].upper(), metric, str(found["value"]), reason, actor, role, now_iso()))
        audit(conn, entity_type="data_quality", entity_id=metric, action="QUALITY_ACKNOWLEDGED",
              actor_user_id=actor, actor_role=role, detail={"value": found["value"], "reason": reason})
    return quality_report()


# ---------------------------------------------------------------- access log & trace

def log_access(customer_id: str, *, view: str, purpose: str, user: AuthUser) -> None:
    actor, role = _actor(user)
    with connection() as conn:
        conn.execute("INSERT INTO customer_access_log (customer_id, view, purpose_code, viewed_by, viewed_role, viewed_at) "
                     "VALUES (?, ?, ?, ?, ?, ?)", (customer_id, view, purpose, actor, role, now_iso()))


def access_log(customer_id: str | None, limit: int) -> dict[str, Any]:
    with connection() as conn:
        where, params = ("WHERE customer_id = ?", [customer_id]) if customer_id else ("", [])
        items = rows(conn, f"SELECT * FROM customer_access_log {where} ORDER BY access_id DESC LIMIT ?", [*params, limit])
    return {"success": True, "data": {"items": items, "purposes": PURPOSES,
                                      "rule": "Append-only: baris log tidak bisa diubah atau dihapus."},
            "message": "Customer access log.", "status": "OK"}


def decision_trace(customer_id: str, *, user: AuthUser, purpose: str) -> dict[str, Any]:
    """'Why did this happen': data -> feature -> prediction -> decision -> treatment -> outcome."""
    from services import decision_workflow_service as workflow

    crm_id = _crm_id(customer_id)
    log_access(crm_id, view="DECISION_TRACE", purpose=purpose, user=user)
    customer = query_rows("SELECT customer_id, full_name, registration_date, membership_tier FROM crm_customers "
                          "WHERE customer_id = ?", [crm_id])
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found.")
    golden = query_rows("SELECT golden_customer_id, identity_status FROM golden_customer_map WHERE crm_customer_id = ?",
                        [crm_id]) if _table_exists("golden_customer_map") else []
    tx = query_rows("SELECT count(*) AS n, max(transaction_date) AS last, sum(final_amount) AS revenue FROM transactions "
                    "WHERE customer_id = ? AND status = 'Completed'", [crm_id])[0]
    consent = query_rows("SELECT * FROM customer_consents WHERE customer_id = ?", [crm_id])
    feats = query_rows("SELECT * FROM dataset_churn_predicted WHERE customer_id = ?", [crm_id])
    with connection() as conn:
        fversions = {r["feature_name"]: r["version"] for r in rows(
            conn, "SELECT feature_name, version FROM feature_registry WHERE status = 'ACTIVE'")}
    _pred = prediction_for(crm_id)["data"]
    prediction = _pred if _pred.get("score") is not None else None
    decisions = workflow._fetch_decisions(" WHERE d.crm_customer_id = ?", [crm_id], limit=1)
    decision = decisions[0] if decisions else None
    policy = workflow.evaluate_policy([decision])[decision["decision_id"]] if decision else None
    with connection() as conn:
        overrides = rows(conn, "SELECT * FROM decision_overrides WHERE decision_id = ? ORDER BY created_at",
                         [decision["decision_id"]]) if decision else []
        treatments = rows(conn, "SELECT a.campaign_id, c.name, c.status, a.arm, a.selected_action, a.recommended_channel, "
                                "c.measurement_start, c.measurement_end FROM campaign_audience a "
                                "JOIN campaigns c USING (campaign_id) WHERE a.crm_customer_id = ?", [crm_id])
        executions = rows(conn, "SELECT decision_id, campaign_id, execution_status, execution_channel, execution_timestamp "
                                "FROM nba_executions WHERE decision_id = ?", [decision["decision_id"]]) if decision else []
        outcomes = rows(conn, "SELECT * FROM nba_outcomes WHERE decision_id = ?",
                        [decision["decision_id"]]) if decision else []
    for t in treatments:
        if t["measurement_start"] and t["measurement_end"]:
            conv = query_rows("SELECT count(*) AS n, sum(final_amount) AS revenue FROM transactions WHERE customer_id = ? "
                              "AND status = 'Completed' AND transaction_date BETWEEN CAST(? AS DATE) AND CAST(? AS DATE)",
                              [crm_id, t["measurement_start"], t["measurement_end"]])[0]
            t["conversion"] = {"transactions": conv["n"], "revenue": conv["revenue"]}
    steps = [
        {"step": "1. Data", "summary": f"{tx['n']} transaksi, terakhir {tx['last']}",
         "detail": {"golden_id": golden[0] if golden else None, "consent": consent[0] if consent else None,
                    "revenue": tx["revenue"]}},
        {"step": "2. Feature", "summary": f"{len(fversions)} feature aktif, dihitung per {prediction_date()}",
         "detail": {"values": {k: v for k, v in (feats[0] if feats else {}).items()
                               if k not in ("customer_id", "churn_prob", "churn_pred")}, "versions": fversions}},
        {"step": "3. Prediksi", "summary": (f"Churn {prediction['score']:.0%} ({prediction['band']}), model "
                                            f"{prediction['model_version']}")
                                           if prediction and prediction.get("score") is not None else "Belum diskor",
         "detail": prediction},
        {"step": "4. Keputusan", "summary": (f"NBA: {decision['selected_action']} via {decision['recommended_channel']}"
                                             + (f"; override ke {overrides[-1]['new_action']}" if overrides and
                                                overrides[-1]['status'] == 'APPLIED' else ""))
         if decision else "Tidak ada keputusan",
         "detail": {"decision": decision, "policy_now": policy, "overrides": overrides}},
        {"step": "5. Treatment", "summary": "; ".join(f"{t['campaign_id']} ({t['arm']})" for t in treatments)
         or "Belum masuk kampanye", "detail": {"campaigns": treatments, "executions": executions}},
        {"step": "6. Outcome", "summary": "; ".join(
            f"{t['campaign_id']}: {t.get('conversion', {}).get('transactions', 0)} transaksi di jendela ukur"
            for t in treatments) or ("Hasil dicatat" if outcomes else "Belum ada hasil"),
         "detail": {"recorded_outcomes": outcomes}},
    ]
    return {"success": True, "data": {"customer": customer[0], "steps": steps},
            "message": "Decision trace reconstructed from stored records.", "status": "OK"}


# ---------------------------------------------------------------- identity merge / unmerge

def _identity_image(golden_ids: list[str]) -> dict[str, Any]:
    links = query_rows("SELECT * FROM golden_customer_map WHERE list_contains(?, golden_customer_id) "
                       "ORDER BY golden_customer_id, crm_customer_id", [golden_ids])
    crm = [l["crm_customer_id"] for l in links]
    consents = query_rows("SELECT * FROM customer_consents WHERE list_contains(?, customer_id) ORDER BY customer_id", [crm])
    tx = query_rows("SELECT customer_id, count(*) AS n FROM transactions WHERE list_contains(?, customer_id) "
                    "GROUP BY 1 ORDER BY 1", [crm])
    return {"links": links, "consents": consents, "transactions": tx}


def _hash(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def active_merge_alias() -> dict[str, str]:
    with connection() as conn:
        return {r["absorbed_id"]: r["surviving_id"]
                for r in rows(conn, "SELECT absorbed_id, surviving_id FROM identity_merges WHERE status = 'MERGED'")}


def merge_identities(payload: dict[str, Any], *, user: AuthUser) -> dict[str, Any]:
    actor, role = _actor(user)
    surviving, absorbed = payload["surviving_id"], payload["absorbed_id"]
    if surviving == absorbed:
        raise HTTPException(status_code=422, detail="Pick two different Golden IDs.")
    alias = active_merge_alias()
    if surviving in alias or absorbed in alias:
        raise HTTPException(status_code=409, detail="One of the IDs is already merged into another ID.")
    image = _identity_image([surviving, absorbed])
    found = {l["golden_customer_id"] for l in image["links"]}
    if {surviving, absorbed} - found:
        raise HTTPException(status_code=404, detail=f"Unknown Golden ID: {sorted({surviving, absorbed} - found)}")
    flags = ("consent_email", "consent_sms", "consent_whatsapp", "consent_push", "consent_personalization")
    resolved = {f: all(bool(c.get(f)) for c in image["consents"]) for f in flags}
    merge_id = "MRG-" + new_id()[:12].upper()
    with connection() as conn:
        existing = conn.execute("SELECT merge_id FROM identity_merges WHERE request_id = ?",
                                (payload["request_id"],)).fetchone()
        if existing:
            return merge_detail(existing[0])
        conn.execute("INSERT INTO identity_merges VALUES (?, ?, ?, ?, ?, ?, ?, 'MERGED', ?, ?, ?, NULL, NULL, NULL)",
                     (merge_id, payload["request_id"], surviving, absorbed, json.dumps(image, default=str), _hash(image),
                      json.dumps(resolved), payload["reason"], actor, now_iso()))
        audit(conn, entity_type="identity", entity_id=merge_id, action="IDENTITY_MERGE", actor_user_id=actor,
              actor_role=role, detail={"surviving": surviving, "absorbed": absorbed,
                                       "records_repointed": {"links": len(image["links"]),
                                                             "transactions": sum(t["n"] for t in image["transactions"])},
                                       "consent_resolution": resolved})
    return merge_detail(merge_id)


def unmerge_identities(merge_id: str, reason: str, *, user: AuthUser) -> dict[str, Any]:
    actor, role = _actor(user)
    with connection() as conn:
        found = rows(conn, "SELECT * FROM identity_merges WHERE merge_id = ?", [merge_id])
        if not found:
            raise HTTPException(status_code=404, detail="Merge not found.")
        m = found[0]
        if m["status"] != "MERGED":
            raise HTTPException(status_code=409, detail="Already unmerged.")
        if not m["before_image_json"]:
            audit(conn, entity_type="identity", entity_id=merge_id, action="IDENTITY_UNMERGE_REFUSED",
                  actor_user_id=actor, actor_role=role, detail={"reason": "before-image missing"})
            raise HTTPException(status_code=409, detail="Before-image missing; unmerge refused.")
    restored = _identity_image([m["surviving_id"], m["absorbed_id"]])
    restored_hash = _hash(json.loads(json.dumps(restored, default=str)))
    with connection() as conn:
        conn.execute("UPDATE identity_merges SET status = 'UNMERGED', unmerged_by = ?, unmerged_at = ?, restored_hash = ? "
                     "WHERE merge_id = ?", (actor, now_iso(), restored_hash, merge_id))
        audit(conn, entity_type="identity", entity_id=merge_id, action="IDENTITY_UNMERGE", actor_user_id=actor,
              actor_role=role, detail={"reason": reason, "identical_to_before": restored_hash == m["before_hash"]})
    return merge_detail(merge_id)


def merge_detail(merge_id: str) -> dict[str, Any]:
    with connection() as conn:
        m = rows(conn, "SELECT * FROM identity_merges WHERE merge_id = ?", [merge_id])[0]
    m["before_image"] = json.loads(m.pop("before_image_json"))
    m["consent_resolution"] = json.loads(m.pop("consent_resolution_json"))
    m["identical_after_unmerge"] = (m["restored_hash"] == m["before_hash"]) if m["restored_hash"] else None
    return {"success": True, "data": m, "message": f"Identity merge {m['status']}.", "status": "OK"}


def list_merges() -> dict[str, Any]:
    with connection() as conn:
        items = rows(conn, "SELECT merge_id, surviving_id, absorbed_id, status, reason, performed_by, performed_at, "
                           "unmerged_at, before_hash, restored_hash FROM identity_merges ORDER BY performed_at DESC")
    return {"success": True, "data": {"items": items}, "message": "Identity merges.", "status": "OK"}


# ---------------------------------------------------------------- revenue adjustments

def record_adjustment(payload: dict[str, Any], *, user: AuthUser) -> dict[str, Any]:
    actor, role = _actor(user)
    tx = query_rows("SELECT transaction_id, customer_id, final_amount FROM transactions WHERE transaction_id = ?",
                    [payload["transaction_id"]])
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found.")
    gross = float(tx[0]["final_amount"] or 0)
    with connection() as conn:
        done = conn.execute("SELECT coalesce(sum(adjustment_amount), 0) FROM revenue_adjustments WHERE transaction_id = ?",
                            (payload["transaction_id"],)).fetchone()[0]
        amount = float(payload["amount"])
        if amount <= 0 or done + amount > gross + 1e-6:
            raise HTTPException(status_code=422, detail=f"Adjustment must be > 0 and at most {gross - done:,.0f}.")
        adj_id = "ADJ-" + new_id()[:12].upper()
        reversed_flag = abs(done + amount - gross) < 1e-6
        conn.execute("INSERT INTO revenue_adjustments VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (adj_id, payload["request_id"], payload["transaction_id"], tx[0]["customer_id"], gross, amount,
                      payload["reason"], 1 if reversed_flag else 0, actor, now_iso()))
        audit(conn, entity_type="revenue", entity_id=payload["transaction_id"], action="REVENUE_ADJUSTED",
              actor_user_id=actor, actor_role=role, detail={"amount": amount, "reason": payload["reason"],
                                                            "reversed": reversed_flag})
    return {"success": True, "data": {"adjustment_id": adj_id, "gross_revenue": gross, "adjustment_amount": amount,
                                      "net_revenue": gross - done - amount,
                                      "conversion_status": "REVERSED" if reversed_flag else "ADJUSTED"},
            "message": "Revenue adjustment recorded as a separate line.", "status": "OK"}


def adjustments_by_customer() -> dict[str, list[dict[str, Any]]]:
    with connection() as conn:
        out: dict[str, list[dict[str, Any]]] = {}
        for r in rows(conn, "SELECT * FROM revenue_adjustments"):
            out.setdefault(r["customer_id"], []).append(r)
    return out


# ---------------------------------------------------------------- manual identity review (FR-IDR-002)

COMPARE_FIELDS = ("full_name", "phone", "email", "birth_date", "gender", "city", "registration_date", "membership_tier")
SOURCE_FIELDS = ("source_name", "source_phone", "source_email")


def _digits(value: Any) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def _customer_cards(crm_ids: list[str]) -> dict[str, dict[str, Any]]:
    if not crm_ids:
        return {}
    found = query_rows(f"""
        SELECT c.customer_id, {', '.join('c.' + f for f in COMPARE_FIELDS)},
               m.golden_customer_id, m.identity_status,
               (SELECT count(*) FROM transactions t WHERE t.customer_id = c.customer_id) AS transactions,
               (SELECT max(transaction_date) FROM transactions t WHERE t.customer_id = c.customer_id) AS last_transaction
        FROM crm_customers c LEFT JOIN golden_customer_map m ON m.crm_customer_id = c.customer_id
        WHERE list_contains(?, c.customer_id)""", [crm_ids])
    manual = store.manual_identity_resolutions()
    out = {}
    for r in found:
        r = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}
        if r["customer_id"] in manual:
            r["golden_customer_id"] = manual[r["customer_id"]]["golden_customer_id"]
            r["identity_status"] = "RESOLVED_MANUAL"
        out[r["customer_id"]] = r
    return out


def _compare(a: dict[str, Any], b: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    fields = (SOURCE_FIELDS if "source_name" in a else ()) + COMPARE_FIELDS
    for f in fields:
        va, vb = a.get(f), b.get(f)
        if f in ("phone", "source_phone"):
            same = bool(_digits(va)) and _digits(va)[-10:] == _digits(vb)[-10:]
        elif f in ("full_name", "email", "city", "source_name", "source_email"):
            same = bool(va) and str(va).strip().casefold() == str(vb or "").strip().casefold()
        else:
            same = va is not None and va == vb
        out.append({"field": f, "left": va, "right": vb, "match": same})
    return out


def _similar(card: dict[str, Any], exclude: set[str]) -> list[dict[str, Any]]:
    digits = _digits(card.get("phone"))[-10:]
    candidates = query_rows("""
        SELECT customer_id FROM crm_customers
        WHERE customer_id <> ? AND (
              right(regexp_replace(coalesce(phone, ''), '[^0-9]', '', 'g'), 10) = ?
           OR lower(trim(email)) = lower(trim(?))
           OR lower(trim(full_name)) = lower(trim(?)))
        LIMIT 10""", [card["customer_id"], digits or "-", card.get("email") or "-", card.get("full_name") or "-"])
    ids = [c["customer_id"] for c in candidates if c["customer_id"] not in exclude]
    cards = _customer_cards(ids)
    return [{**cards[i], "comparison": _compare(card, cards[i]),
             "matches": sum(1 for c in _compare(card, cards[i]) if c["match"])} for i in ids if i in cards]


CONTACT_FIELDS = ("phone", "email", "source_phone", "source_email")


def _mask(value: Any) -> Any:
    if not value:
        return value
    text = str(value)
    if "@" in text:
        name, _, domain = text.partition("@")
        return f"{name[:1]}***@{domain}"
    return "*" * max(len(text) - 3, 0) + text[-3:]


def _mask_card(card: dict[str, Any]) -> dict[str, Any]:
    return {k: (_mask(v) if k in CONTACT_FIELDS else v) for k, v in card.items()}


def _mask_item(item: dict[str, Any]) -> dict[str, Any]:
    item["left"], item["right"] = _mask_card(item["left"]), _mask_card(item["right"])
    item["comparison"] = [{**c, "left": _mask(c["left"]), "right": _mask(c["right"])} if c["field"] in CONTACT_FIELDS else c
                          for c in item["comparison"]]
    item["similar"] = {cid: [{**_mask_card(s), "comparison": []} for s in lst] for cid, lst in item["similar"].items()}
    item["contact_masked"] = True
    return item


def pending_identities(show_contact: bool = True) -> dict[str, Any]:
    from golden_ids import pending_customer_ids

    pending = pending_customer_ids()
    queue = query_rows("SELECT * FROM identity_review_queue ORDER BY review_id") if _table_exists("identity_review_queue") else []
    manual = store.manual_identity_resolutions()
    items = []
    for q in queue:
        pair = [q["candidate_customer_id"], q["other_customer_id"]]
        cards = _customer_cards(pair)
        if len(cards) < 2:
            continue
        left = {**cards[pair[0]], "source_name": q["candidate_name"], "source_phone": q["candidate_phone"],
                "source_email": q["candidate_email"]}
        right = {**cards[pair[1]], "source_name": q["other_name"], "source_phone": q["other_phone"],
                 "source_email": q["other_email"]}
        decided = [manual[c] for c in pair if c in manual]
        items.append({
            "review_id": q["review_id"], "status": "DECIDED" if decided else "PENDING",
            "decision": decided[0] if decided else None,
            "match_score": q["match_score"], "match_reason": q["match_reason"],
            "matching_attributes": q["matching_attributes"], "proposed_golden_id": q["candidate_golden_id"],
            "left": left, "right": right, "comparison": _compare(left, right),
            "similar": {c: _similar(cards[c], set(pair)) for c in pair},
        })
    if not show_contact:
        items = [_mask_item(i) for i in items]
    return {"success": True, "data": {"pending_customers": pending, "items": items, "contact_masked": not show_contact,
                                      "rule": ("Keyakinan rendah tidak pernah digabung otomatis. Peninjau memutuskan: "
                                               "orang yang sama -> satu Golden ID; orang berbeda -> Golden ID baru masing-masing.")},
            "message": f"{len(pending)} customer(s) waiting for manual identity review.", "status": "OK"}


def _golden_in_use(golden_id: str, except_ids: set[str]) -> bool:
    used = query_rows("SELECT crm_customer_id FROM golden_customer_map WHERE golden_customer_id = ?", [golden_id])
    manual = store.manual_identity_resolutions()
    owners = {r["crm_customer_id"] for r in used if r["crm_customer_id"] not in manual}
    owners |= {c for c, d in manual.items() if d["golden_customer_id"] == golden_id}
    return bool(owners - except_ids)


def resolve_identity(review_id: str, payload: dict[str, Any], *, user: AuthUser) -> dict[str, Any]:
    # One place for review decisions: with the FRD identity tables loaded, this widget
    # writes through the same service as the CRM Identity Resolution page.
    from services import identity_frd_service

    if identity_frd_service.available():
        from uuid import uuid4

        result = identity_frd_service.record_decision(
            review_id, {"request_id": str(uuid4()), "decision": payload["decision"],
                        "reason": payload["reason"], "reviewer_name": None}, user=user)
        data = result["data"]
        assignments = {l["record_id"]: l["golden_customer_id"] for l in data.get("resulting_links", [])
                       if l["source_system"] == "CRM"}
        return {"success": True, "data": {"review_id": review_id, "decision": payload["decision"],
                                          "assignments": assignments, "match_method": "MANUAL",
                                          "match_confidence": 1.0 if payload["decision"] == "SAME_PERSON" else 0.0},
                "message": result["message"], "status": "OK"}
    actor, role = _actor(user)
    queue = query_rows("SELECT * FROM identity_review_queue WHERE review_id = ?", [review_id]) \
        if _table_exists("identity_review_queue") else []
    if not queue:
        raise HTTPException(status_code=404, detail="Review item not found.")
    q = queue[0]
    pair = [q["candidate_customer_id"], q["other_customer_id"]]
    manual = store.manual_identity_resolutions()
    if any(c in manual for c in pair):
        raise HTTPException(status_code=409, detail="This review has already been decided.")
    assignments: dict[str, str] = {}
    if payload["decision"] == "SAME_PERSON":
        target = payload.get("target_golden_id") or q["candidate_golden_id"]
        exists = query_rows("SELECT 1 FROM golden_customer_map WHERE golden_customer_id = ? LIMIT 1", [target])
        if not exists:
            raise HTTPException(status_code=404, detail=f"Golden ID {target} not found.")
        assignments = {c: target for c in pair}
        confidence = 1.0
    else:
        for c in pair:
            proposed = "GLD" + c[4:] if c.upper().startswith("CUST") else f"GLD-{c}"
            if _golden_in_use(proposed, {c}):
                proposed = f"GLD-M{c[-5:]}"
            assignments[c] = proposed
        confidence = 0.0
    now = now_iso()
    with connection() as conn:
        for c, g in assignments.items():
            conn.execute("INSERT INTO identity_resolutions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (c, review_id, payload["decision"], g, confidence, payload["reason"], actor, role, now))
        audit(conn, entity_type="identity_review_queue", entity_id=review_id,
              action="IDENTITY_REVIEW_DECIDED", actor_user_id=actor, actor_role=role,
              detail={"decision": payload["decision"], "assignments": assignments, "match_method": "MANUAL",
                      "match_confidence": confidence, "reason": payload["reason"],
                      "time_in_queue_from": str(q.get("created_at"))})
    return {"success": True, "data": {"review_id": review_id, "decision": payload["decision"],
                                      "assignments": assignments, "match_method": "MANUAL",
                                      "match_confidence": confidence},
            "message": ("Disamakan ke " + next(iter(assignments.values()))) if payload["decision"] == "SAME_PERSON"
            else "Disetujui sebagai orang berbeda; masing-masing mendapat Golden ID sendiri.", "status": "OK"}
