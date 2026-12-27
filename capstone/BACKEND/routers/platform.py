"""Upload data: buat perusahaan -> upload file CSV -> validasi -> data tersimpan per perusahaan.

Butuh pandas & python-multipart (ada di requirements.txt). Kalau belum terpasang,
endpoint menjawab 503 dengan penjelasan tanpa mengganggu menu lain.
"""

from __future__ import annotations

import io
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from auth_service import require_roles
from auth_store import AuthUser
from routers.common import ApiEnvelope
from services.common import response

PLATFORM_ROLES = ("marketing", "crm", "sales", "product")
ACCESS = require_roles(*PLATFORM_ROLES, allow_demo_dashboard_access=True, demo_allowed_roles=PLATFORM_ROLES)
router = APIRouter(prefix="/api/platform", tags=["Upload Data"])
UPLOAD_LIMIT_BYTES = 200 * 1024 * 1024


def _engine():
    try:
        import pandas  # noqa: F401
        from platform_engine import contract, store
    except Exception as exc:
        raise HTTPException(503, "Fitur upload butuh library pandas (jalankan ulang START_VTEKI.bat "
                                 f"supaya library terpasang). Detail: {exc.__class__.__name__}") from exc
    return contract, store


def _company(company_id: str):
    _, store = _engine()
    try:
        return store.Company(company_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc


def _actor(user: AuthUser) -> str:
    return f"{getattr(user, 'email', 'user')} ({getattr(user, 'role', '-')})"


class CompanyIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    industry: str = Field(default="", max_length=60)


@router.get("/status", response_model=ApiEnvelope)
def status(_: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    try:
        contract, store = _engine()
    except HTTPException as exc:
        return response({"available": False, "reason": exc.detail}, "Belum tersedia.", status="UNAVAILABLE")
    return response({"available": True, "contract": contract.CONTRACT}, "Siap.")


@router.get("/companies", response_model=ApiEnvelope)
def companies(_: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    _, store = _engine()
    return response(store.list_companies(), "Daftar perusahaan.")


@router.post("/companies", response_model=ApiEnvelope)
def create_company(body: CompanyIn, user: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    _, store = _engine()
    return response(store.create_company(body.name, body.industry, _actor(user)), "Perusahaan dibuat.")


@router.get("/companies/{company_id}", response_model=ApiEnvelope)
def company_detail(company_id: str, _: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    c = _company(company_id)
    return response({"info": c.info, "data": c.data_summary(), "uploads": c.uploads()[:20],
                     "inference": c.inference_summary(), "audit": c.audit_log(60)}, "Detail perusahaan.")


@router.post("/companies/{company_id}/upload", response_model=ApiEnvelope)
async def upload(
    company_id: str,
    label: str = Form(default=""),
    customers: UploadFile | None = File(default=None),
    products: UploadFile | None = File(default=None),
    services: UploadFile | None = File(default=None),
    transactions: UploadFile | None = File(default=None),
    transaction_items: UploadFile | None = File(default=None),
    refunds: UploadFile | None = File(default=None),
    complaints: UploadFile | None = File(default=None),
    user: AuthUser = Depends(ACCESS),
) -> dict[str, Any]:
    import pandas as pd

    c = _company(company_id)
    given = {"customers": customers, "products": products, "services": services, "transactions": transactions,
             "transaction_items": transaction_items, "refunds": refunds, "complaints": complaints}
    frames, total = {}, 0
    for name, f in given.items():
        if f is None or not f.filename:
            continue
        raw = await f.read()
        total += len(raw)
        if total > UPLOAD_LIMIT_BYTES:
            raise HTTPException(413, "Total file terlalu besar (maks 200 MB per upload).")
        if not raw.strip():
            continue
        try:
            frames[name] = pd.read_csv(io.BytesIO(raw), low_memory=False)
        except Exception as exc:
            raise HTTPException(400, f"{f.filename}: bukan file CSV yang valid ({exc.__class__.__name__}).") from exc
    if not frames:
        raise HTTPException(400, "Pilih minimal satu file CSV.")
    result = c.upload(frames, _actor(user), label)
    if result["status"] != "ACCEPTED":
        raise HTTPException(400, "Upload ditolak: " + "; ".join(result["errors"]))
    return response(result, "Upload diterima.")


@router.post("/companies/{company_id}/infer", response_model=ApiEnvelope)
def infer(company_id: str, user: AuthUser = Depends(ACCESS)) -> dict[str, Any]:
    """Hitung fitur dari data yang di-upload lalu jalankan inferensi churn, CLV, RFM, lifecycle."""
    from platform_engine import inference

    c = _company(company_id)
    tables = c.tables()
    if "customers" not in tables or "transactions" not in tables:
        raise HTTPException(400, "Upload minimal crm_customers.csv dan transactions.csv dulu.")
    try:
        df, summary = inference.run(tables)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    c.save_results(df, summary, _actor(user))
    return response(c.inference_summary(), "Inferensi selesai.")


SORTS = {"churn": ("churn_score", False), "clv": ("clv_total", False), "rfm": ("rfm_code", False),
         "recency": ("recency", True), "name": ("full_name", True)}


@router.get("/companies/{company_id}/results", response_model=ApiEnvelope)
def results(
    company_id: str,
    q: str = "",
    churn_band: str = "",
    value_tier: str = "",
    rfm_segment: str = "",
    lifecycle: str = "",
    sort: str = "churn",
    limit: int = 50,
    offset: int = 0,
    _: AuthUser = Depends(ACCESS),
) -> dict[str, Any]:
    c = _company(company_id)
    df = c.results()
    if df is None:
        return response({"rows": [], "total": 0, "facets": {}}, "Belum ada hasil inferensi.", status="EMPTY")
    facets = {k: df[k].dropna().value_counts().to_dict() for k in ("churn_band", "value_tier", "rfm_segment", "lifecycle")}
    if q:
        m = df.customer_id.astype(str).str.contains(q, case=False, regex=False)
        if "full_name" in df.columns:
            m |= df.full_name.astype(str).str.contains(q, case=False, regex=False)
        df = df.loc[m]
    for col, val in (("churn_band", churn_band), ("value_tier", value_tier), ("rfm_segment", rfm_segment),
                     ("lifecycle", lifecycle)):
        if val:
            df = df.loc[df[col].isin(val.split(","))]
    col, asc = SORTS.get(sort, SORTS["churn"])
    if col in df.columns:
        df = df.sort_values(col, ascending=asc, na_position="last")
    limit = max(1, min(int(limit), 500))
    page = df.iloc[max(0, int(offset)): max(0, int(offset)) + limit]
    rows = page.astype(object).where(page.notna(), None).to_dict(orient="records")
    return response({"rows": rows, "total": int(len(df)), "facets": facets}, "Hasil inferensi.")
