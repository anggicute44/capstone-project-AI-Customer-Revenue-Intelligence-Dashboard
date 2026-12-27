"""Menu Admin: perusahaan, upload data (format baru 5 CSV), pengaturan aturan, retrain/inferensi, hasil.

Hanya role admin. Data dan hasil disimpan per perusahaan di BACKEND/admin_data/ dan TIDAK mengubah
data dashboard CRM, Marketing, Sales, dan Product (hasil.duckdb tetap read-only).
Butuh pandas, scikit-learn, LightGBM, XGBoost, joblib (lihat requirements.txt).
"""

from __future__ import annotations

import io
import os
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from auth_service import require_roles
from auth_store import AuthUser
from routers.common import ApiEnvelope
from services.common import response

ACCESS = require_roles("admin", allow_demo_dashboard_access=True, demo_allowed_roles=("admin",))
# Versi online (Vercel): data perusahaan dibaca saja, karena penyimpanan server tidak permanen.
READONLY = os.getenv("VTEKI_READONLY_ADMIN", "false").strip().casefold() == "true"
READONLY_MESSAGE = ("Versi online hanya untuk melihat hasil. Upload data, inferensi, retrain, dan perubahan aturan "
                    "dilakukan di aplikasi lokal (START_VTEKI.bat), lalu hasilnya di-deploy ulang ke Vercel.")


def _writable() -> None:
    if READONLY:
        raise HTTPException(status_code=403, detail=READONLY_MESSAGE)
router = APIRouter(prefix="/api/admin", tags=["Admin Data & Model"])
UPLOAD_LIMIT_BYTES = 150 * 1024 * 1024
TABLES = ("customers", "products", "transactions", "transaction_items", "complaints")


def _engine():
    try:
        import pandas  # noqa: F401
        from admin_engine import config, contract, pipeline, store
    except Exception as exc:
        raise HTTPException(503, "Menu Admin butuh library pandas, scikit-learn, LightGBM, XGBoost. "
                                 "Jalankan START_VTEKI.bat supaya terpasang otomatis. "
                                 f"Detail: {exc.__class__.__name__}: {exc}") from exc
    return config, contract, pipeline, store


def _company(company_id: str):
    *_, store = _engine()
    try:
        return store.Company(company_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc


def _actor(user: AuthUser) -> str:
    return f"{getattr(user, 'email', 'user')} ({getattr(user, 'role', '-')})"


class CompanyIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    industry: str = Field(default="", max_length=60)


class RulesIn(BaseModel):
    values: dict[str, Any]
    note: str = Field(default="", max_length=300)


class TrainIn(BaseModel):
    targets: list[str] = Field(default_factory=lambda: ["churn", "purchase", "upsell"])
    algorithms: list[str] | None = None


class ModelIn(BaseModel):
    model_id: str | None = None
    target: str | None = None


@router.get("/status", response_model=ApiEnvelope)
def status(_: AuthUser = Depends(ACCESS)) -> dict[str, Any]:  # noqa: D401
    try:
        config, contract, pipeline, store = _engine()
    except HTTPException as exc:
        return response({"available": False, "reason": exc.detail}, "Menu Admin belum siap.", status="UNAVAILABLE")
    return response({"available": True, "algorithms": pipeline.available_algorithms(),
                     "contract": {t: contract.CONTRACT[t] for t in TABLES},
                     "baseline_models": {t: pipeline.bawaan_info(t) for t in pipeline.TARGETS},
                     "defaults": config.default_config(), "label_keys": config.LABEL_KEYS,
                     "readonly": READONLY, "readonly_message": READONLY_MESSAGE if READONLY else None}, "Siap.")


@router.get("/companies", response_model=ApiEnvelope)
def companies(_: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    *_, store = _engine()
    return response(store.list_companies(), "Daftar perusahaan.")


@router.post("/companies", response_model=ApiEnvelope)
def create_company(body: CompanyIn, user: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    _writable()
    *_, store = _engine()
    return response(store.create_company(body.name, body.industry, _actor(user)), "Perusahaan dibuat.")


@router.get("/companies/{company_id}", response_model=ApiEnvelope)
def company_detail(company_id: str, _: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    _, _, pipeline, _ = _engine()
    c = _company(company_id)
    return response({"info": c.info, "data": c.data_summary(), "uploads": c.uploads()[:20],
                     "models": list(reversed(c.registry())), "model_status": pipeline.model_status(c),
                     "rules_meta": c.config_meta(), "inference": c.inference_summary(),
                     "audit": c.audit_log(80)}, "Detail perusahaan.")


@router.post("/companies/{company_id}/upload", response_model=ApiEnvelope)
async def upload(
    company_id: str,
    label: str = Form(default=""),
    customers: UploadFile | None = File(default=None),
    products: UploadFile | None = File(default=None),
    transactions: UploadFile | None = File(default=None),
    transaction_items: UploadFile | None = File(default=None),
    complaints: UploadFile | None = File(default=None),
    user: AuthUser = Depends(ACCESS),
) -> dict[str, Any]:
    _writable()
    import pandas as pd

    c = _company(company_id)
    given = {"customers": customers, "products": products, "transactions": transactions,
             "transaction_items": transaction_items, "complaints": complaints}
    frames, total, empty = {}, 0, []
    for name, f in given.items():
        if f is None or not f.filename:
            continue
        raw = await f.read()
        total += len(raw)
        if total > UPLOAD_LIMIT_BYTES:
            raise HTTPException(413, "Total file terlalu besar (maks 150 MB per upload).")
        if not raw.strip():
            continue
        try:
            df = pd.read_csv(io.BytesIO(raw), low_memory=False)
        except Exception as exc:
            raise HTTPException(400, f"{f.filename}: bukan file CSV yang valid ({exc.__class__.__name__}).") from exc
        if df.empty:
            empty.append(f.filename)        # hanya judul kolom (mis. file template), dilewati
            continue
        frames[name] = df
    if not frames:
        if empty:
            raise HTTPException(400, "Semua file yang dipilih kosong (hanya judul kolom, 0 baris): " + ", ".join(empty)
                                + ". Kemungkinan yang terpilih file template. Pilih file data, mis. dari "
                                  "New Data/output/batch_1_training.")
        raise HTTPException(400, "Pilih minimal satu file CSV.")
    result = c.upload(frames, _actor(user), label)
    if empty:
        result["skipped_empty_files"] = empty
    if result["status"] != "ACCEPTED":
        raise HTTPException(400, "Upload ditolak: " + "; ".join(result["errors"]))
    return response(result, "Upload diterima.")


@router.get("/companies/{company_id}/rules", response_model=ApiEnvelope)
def get_rules(company_id: str, _: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    config, *_ = _engine()
    c = _company(company_id)
    return response({"values": c.config(), "meta": c.config_meta(), "history": c.config_history()[:30],
                     "defaults": config.default_config(), "label_keys": config.LABEL_KEYS}, "Pengaturan aturan.")


@router.post("/companies/{company_id}/rules", response_model=ApiEnvelope)
def put_rules(company_id: str, body: RulesIn, user: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    _writable()
    _engine()
    c = _company(company_id)
    try:
        entry = c.save_config(body.values, _actor(user), body.note)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return response({"version": entry["version"]}, "Pengaturan disimpan.")


@router.post("/companies/{company_id}/rules/reset", response_model=ApiEnvelope)
def reset_rules(company_id: str, user: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    _writable()
    _engine()
    _company(company_id).reset_config(_actor(user))
    return response({}, "Pengaturan kembali ke nilai bawaan (aturan lama).")


@router.post("/companies/{company_id}/retrain", response_model=ApiEnvelope)
def retrain(company_id: str, body: TrainIn, user: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    _writable()
    _, _, pipeline, _ = _engine()
    c = _company(company_id)
    bad = [t for t in body.targets if t not in pipeline.TARGETS]
    if bad or not body.targets:
        raise HTTPException(400, "Pilih target churn, purchase, dan/atau upsell.")
    try:
        return response(pipeline.train(c, _actor(user), body.targets, body.algorithms), "Retrain selesai.")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/companies/{company_id}/activate", response_model=ApiEnvelope)
def activate(company_id: str, body: ModelIn, user: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    _writable()
    _, _, pipeline, _ = _engine()
    c = _company(company_id)
    if body.target and not body.model_id:
        if body.target not in pipeline.TARGETS:
            raise HTTPException(400, "Target tidak dikenal.")
        pipeline.use_baseline(c, body.target, _actor(user))
        return response({}, "Kembali memakai model bawaan.")
    try:
        return response(pipeline.activate(c, body.model_id or "", _actor(user)), "Model diaktifkan.")
    except KeyError as exc:
        raise HTTPException(404, f"Model tidak ditemukan: {body.model_id}") from exc


@router.post("/companies/{company_id}/infer", response_model=ApiEnvelope)
def infer(company_id: str, user: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    _writable()
    _, _, pipeline, _ = _engine()
    from admin_engine import dashboard_db
    c = _company(company_id)
    try:
        summary = pipeline.infer(c, _actor(user))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    active = dashboard_db.active_info()
    if active and active.get("company_id") == company_id:     # dashboard ikut diperbarui
        summary["dashboard"] = dashboard_db.build(c, _actor(user))
    return response(summary, "Inferensi selesai.")


@router.get("/active", response_model=ApiEnvelope)
def active_company(_: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    _engine()
    from admin_engine import dashboard_db
    return response(dashboard_db.active_info(), "Perusahaan aktif untuk dashboard.")


@router.post("/companies/{company_id}/activate-dashboard", response_model=ApiEnvelope)
def activate_dashboard(company_id: str, user: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    _writable()
    _engine()
    from admin_engine import dashboard_db
    c = _company(company_id)
    try:
        return response(dashboard_db.build(c, _actor(user)), "Dashboard CRM, Marketing, dan Sales sekarang memakai perusahaan ini.")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/active/clear", response_model=ApiEnvelope)
def clear_active(user: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    _writable()
    _engine()
    from admin_engine import dashboard_db
    dashboard_db.clear_active(_actor(user))
    return response({}, "Dashboard kembali memakai data contoh (hasil.duckdb).")


FILTERS = ("churn_band", "purchase_flag", "upsell_flag", "rfm_segment", "lifecycle", "clv_tier", "nba_action")
SORTS = {"churn": ("churn_probability", False), "purchase": ("purchase_probability", False),
         "upsell": ("upsell_probability", False), "clv": ("clv_total", False), "ev": ("nba_expected_value", False),
         "recency": ("recency", True), "name": ("full_name", True)}


@router.get("/companies/{company_id}/results", response_model=ApiEnvelope)
def results(
    company_id: str,
    q: str = Query(default="", max_length=80),
    churn_band: str = Query(default=""),
    purchase_flag: str = Query(default=""),
    upsell_flag: str = Query(default=""),
    rfm_segment: str = Query(default=""),
    lifecycle: str = Query(default=""),
    clv_tier: str = Query(default=""),
    nba_action: str = Query(default=""),
    sort: str = Query(default="churn"),
    limit: int = Query(default=25, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: AuthUser = Depends(ACCESS),
) -> dict[str, Any]:
    c = _company(company_id)
    df = c.results()
    if df is None:
        return response({"rows": [], "total": 0, "facets": {}, "inference": None}, "Belum ada hasil.", status="EMPTY")
    facets = {k: df[k].dropna().value_counts().to_dict() for k in FILTERS if k in df.columns}
    if q:
        m = df.full_name.astype(str).str.contains(q, case=False, na=False) | \
            df.customer_id.astype(str).str.contains(q, case=False, na=False)
        df = df.loc[m]
    args = {"churn_band": churn_band, "purchase_flag": purchase_flag, "upsell_flag": upsell_flag,
            "rfm_segment": rfm_segment, "lifecycle": lifecycle, "clv_tier": clv_tier, "nba_action": nba_action}
    for col, val in args.items():
        if val and col in df.columns:
            df = df.loc[df[col].isin(val.split(","))]
    col, asc = SORTS.get(sort, SORTS["churn"])
    df = df.sort_values(col, ascending=asc, na_position="last")
    page = df.iloc[offset: offset + limit]
    rows = page.astype(object).where(page.notna(), None).to_dict(orient="records")
    return response({"rows": rows, "total": int(len(df)), "facets": facets, "inference": c.inference_summary()},
                    "Hasil per pelanggan.")
