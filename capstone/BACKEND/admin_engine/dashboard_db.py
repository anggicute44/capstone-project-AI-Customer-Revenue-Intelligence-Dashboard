"""Database dashboard per perusahaan.

Semua halaman CRM, Marketing, dan Sales membaca tabel di hasil.duckdb. Supaya tampilannya tidak berubah
tetapi isinya mengikuti perusahaan yang dipilih Admin, modul ini membuat file DuckDB baru dengan STRUKTUR
TABEL YANG SAMA PERSIS (diambil dari hasil.duckdb), lalu mengisinya dari data upload + hasil inferensi Admin.

    - ID pelanggan diberi format lama (CUST00001 / GLD00001) supaya semua halaman tetap bekerja;
      ID asli perusahaan disimpan di tabel id_map dan kolom source_customer_id.
    - Tabel yang datanya tidak ada di 5 CSV (riwayat campaign, interaksi digital, riwayat membership,
      identity resolution) dibuat kosong. Halaman campaign terisi setelah perusahaan membuat campaign
      di aplikasi.
    - Database perusahaan aktif dicatat di admin_data/active.json; database.py membaca file itu.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .store import ROOT, Company, _read_json, _write_json, now

ACTIVE_FILE = ROOT / "active.json"
CHANNEL_MAP = {"STORE": "POS", "MOBILE_APP": "APP", "ECOMMERCE": "ECOM"}
PREF_MAP = {"WHATSAPP": "WhatsApp", "EMAIL": "Email", "SMS": "SMS", "PUSH": "Push Notification"}
LIFECYCLE_LABEL = {"NEW": "New Customers", "ACTIVE": "Active Customers", "AT_RISK": "At Risk Customers",
                   "LAPSED": "Dormant Customers", "REACTIVATED": "Reactivated Customers"}
TIER_TITLE = {"PLATINUM": "Platinum", "GOLD": "Gold", "SILVER": "Silver", "BRONZE": "Bronze",
              "INSUFFICIENT_HISTORY": "Insufficient History"}
NBA_CATEGORY = {"RETENTION_CALL_OFFER": "RETENTION_OUTREACH", "RETENTION_DISCOUNT_OFFER": "RETENTION_OUTREACH",
                "REACTIVATION_OFFER": "RETENTION_OUTREACH", "REPLENISH_REMINDER": "CROSS_SELL",
                "CROSS_CATEGORY_INTRO": "CROSS_SELL", "BRANCH_APPOINTMENT_SUGGESTION": "UPSELL",
                "UPSELL_PREMIUM_OFFER": "UPSELL", "COMPLAINT_RESOLUTION": "COMPLAINT_RESOLUTION",
                "NO_ACTION": "NO_ACTION"}
VARCHAR_OVERRIDES = {("rfm_results", "rfm_code")}


def template_path() -> Path:
    from config import DATABASE_PATH
    return Path(DATABASE_PATH)


def active_info() -> dict | None:
    info = _read_json(ACTIVE_FILE, None)
    if not info:
        return None
    path = Path(info.get("db_path", ""))
    if not path.is_absolute():                  # paket deploy (Vercel) menyimpan path relatif
        path = ACTIVE_FILE.parent / path
        info = {**info, "db_path": str(path)}
    return info if path.exists() else None


def active_db_path() -> Path | None:
    info = active_info()
    return Path(info["db_path"]) if info else None


def clear_active(actor: str) -> None:
    if ACTIVE_FILE.exists():
        ACTIVE_FILE.unlink()
    _clear_caches()


def _clear_caches() -> None:
    """Fungsi ber-cache di services menyimpan hasil per database; dikosongkan saat database berganti."""
    import importlib
    import sys
    for name, mod in list(sys.modules.items()):
        if not name.startswith("services.") or mod is None:
            continue
        for attr in dir(mod):
            fn = getattr(mod, attr, None)
            if callable(fn) and hasattr(fn, "cache_clear"):
                try:
                    fn.cache_clear()
                except Exception:
                    pass
    importlib.invalidate_caches()


# ----------------------------------------------------------------------------- pembangunan tabel

def _ids(cust: pd.DataFrame) -> pd.DataFrame:
    src = sorted(cust["customer_id"].astype(str).unique())
    width = max(5, len(str(len(src))))
    return pd.DataFrame({"source_customer_id": src,
                         "customer_id": [f"CUST{i + 1:0{width}d}" for i in range(len(src))],
                         "golden_customer_id": [f"GLD{i + 1:0{width}d}" for i in range(len(src))]})


def build_tables(company: Company) -> dict[str, pd.DataFrame]:
    tables = company.tables()
    res = company.results()
    if res is None:
        raise ValueError("Jalankan inferensi dulu sebelum dijadikan perusahaan aktif.")
    inf = company.inference_summary() or {}
    cfg = company.config()
    T = pd.Timestamp(inf.get("cutoff") or res["cutoff_date"].iloc[0])
    cust = tables["customers"].copy()
    tx = tables["transactions"].drop_duplicates().copy()
    items = tables.get("transaction_items", pd.DataFrame(columns=["transaction_id", "line_no", "product_id",
                                                                   "quantity", "unit_price", "discount_pct",
                                                                   "line_amount"])).copy()
    prods = tables.get("products", pd.DataFrame(columns=["product_id", "product_name", "category", "unit_price",
                                                         "is_active"])).copy()
    comp = tables.get("complaints", pd.DataFrame(columns=["complaint_id", "customer_id", "opened_at", "category",
                                                          "severity", "status", "closed_at"])).copy()
    out: dict[str, pd.DataFrame] = {}

    idm = _ids(cust)
    cid = dict(zip(idm.source_customer_id, idm.customer_id))
    gid = dict(zip(idm.source_customer_id, idm.golden_customer_id))
    out["id_map"] = idm

    # ---------------- produk, layanan, cabang
    svc_cats = set(cfg["nba"]["service_categories"])
    prods["is_service"] = prods["category"].isin(svc_cats)
    p_retail = prods.loc[~prods.is_service].reset_index(drop=True)
    p_svc = prods.loc[prods.is_service].reset_index(drop=True)
    code = {}
    code.update({p: f"PR{i + 1:03d}" for i, p in enumerate(p_retail.product_id)})
    code.update({p: f"SV{i + 1:03d}" for i, p in enumerate(p_svc.product_id)})
    out["products"] = pd.DataFrame({"product_id": [code[p] for p in p_retail.product_id],
                                    "product_name": p_retail.product_name, "category": p_retail.category,
                                    "price": p_retail.unit_price, "is_active": p_retail.is_active.fillna(True)})
    out["services"] = pd.DataFrame({"service_id": [code[p] for p in p_svc.product_id],
                                    "service_name": p_svc.product_name, "category": p_svc.category,
                                    "price": p_svc.unit_price, "duration_minutes": 60,
                                    "is_active": p_svc.is_active.fillna(True)})
    branches = sorted(tx["branch"].dropna().astype(str).unique()) if "branch" in tx.columns else []
    bid = {b: f"BR{i + 1:03d}" for i, b in enumerate(branches)}
    out["branches"] = pd.DataFrame({"branch_id": [bid[b] for b in branches],
                                    "branch_name": [f"Cabang {b}" for b in branches], "city": branches,
                                    "address": "-", "region": branches, "status": "Active"})

    # ---------------- transaksi, item, refund
    tx["transaction_datetime"] = pd.to_datetime(tx["transaction_datetime"])
    pur = tx.loc[tx.transaction_type == "PURCHASE"].copy()
    ref = tx.loc[tx.transaction_type == "REFUND"].copy()
    items = items.loc[items.transaction_id.isin(set(pur.transaction_id))].copy()
    disc = items.get("discount_pct", pd.Series(0.0, index=items.index)).fillna(0.0).clip(upper=0.95)
    items["list_amount"] = items["line_amount"] / (1 - disc)
    gross = items.groupby("transaction_id")["list_amount"].sum()
    pur = pur.loc[pur.customer_id.isin(cid)]
    total = pur.transaction_id.map(gross).fillna(pur.amount)
    out["transactions"] = pd.DataFrame({
        "transaction_id": pur.transaction_id.values, "customer_id": pur.customer_id.map(cid).values,
        "transaction_date": pur.transaction_datetime.dt.normalize().values,
        "branch_id": pur.get("branch", pd.Series(index=pur.index, dtype=object)).map(bid).values,
        "channel": pur.get("channel", pd.Series("STORE", index=pur.index)).map(lambda c: CHANNEL_MAP.get(str(c), str(c))).values,
        "payment_method": "Tidak tercatat", "total_amount": total.round(0).values,
        "discount_amount": (total - pur.amount).clip(lower=0).round(0).values, "final_amount": pur.amount.round(0).values,
        "status": np.where(pur.status == "COMPLETED", "Completed", "Cancelled")})
    pcat = prods.set_index("product_id")
    out["transaction_items"] = pd.DataFrame({
        "transaction_id": items.transaction_id.values,
        "item_type": np.where(items.product_id.map(pcat["is_service"]).fillna(False), "SERVICE", "PRODUCT"),
        "item_code": items.product_id.map(code).values, "item_name": items.product_id.map(pcat["product_name"]).values,
        "quantity": items.quantity.values, "unit_price": items.unit_price.round(0).values,
        "subtotal": items.line_amount.round(0).values})
    orig = pur.set_index("transaction_id")["amount"]
    ref = ref.loc[ref.customer_id.isin(cid)]
    out["refunds"] = pd.DataFrame({
        "refund_id": ref.transaction_id.values, "transaction_id": ref.reference_transaction_id.values,
        "customer_id": ref.customer_id.map(cid).values, "refund_date": ref.transaction_datetime.dt.normalize().values,
        "refund_amount": ref.amount.round(0).values,
        "refund_type": np.where(ref.amount >= ref.reference_transaction_id.map(orig).fillna(np.inf) - 0.5, "FULL", "PARTIAL"),
        "reason": "Tidak tercatat",
        "channel": ref.get("channel", pd.Series("STORE", index=ref.index)).map(lambda c: CHANNEL_MAP.get(str(c), str(c))).values})

    # ---------------- pelanggan
    r = res.set_index("customer_id")
    cust = cust.set_index("customer_id")
    reg = pd.to_datetime(cust["registration_date"])
    last = pd.to_datetime(r["last_purchase"]).reindex(cust.index)
    spend = r["historical_value"].reindex(cust.index).fillna(0).round(0)
    ntx = r["n_transactions"].reindex(cust.index).fillna(0).astype(int)
    days_reg = (T - reg).dt.days
    days_last = (T - last).dt.days
    tier = cust.get("membership_tier", pd.Series("Basic", index=cust.index)).fillna("Basic")
    mstatus = np.where(days_last <= 60, "Active", "Inactive")
    consent = cust.get("marketing_consent", pd.Series(True, index=cust.index)).astype(str).str.lower().isin(["true", "1", "yes"])
    pref = cust.get("preferred_channel", pd.Series("WHATSAPP", index=cust.index)).fillna("WHATSAPP").astype(str).str.upper()
    gender = cust.get("gender", pd.Series("", index=cust.index)).map({"F": "P", "M": "L"}).fillna("P")
    base = pd.DataFrame({
        "customer_id": cust.index.map(cid), "full_name": cust["full_name"].values,
        "birth_date": pd.to_datetime(cust.get("birth_date"), errors="coerce").values if "birth_date" in cust else pd.NaT,
        "gender": gender.values, "phone": cust.get("phone", pd.Series("", index=cust.index)).values,
        "email": cust.get("email", pd.Series("", index=cust.index)).values,
        "city": cust.get("city", pd.Series("", index=cust.index)).values, "registration_date": reg.values,
        "membership_tier": tier.values, "total_spend": spend.values, "loyalty_points": (spend // 1000).astype(int).values,
        "last_transaction_date": last.values, "days_since_registration": days_reg.values,
        "months_since_registration": (days_reg / 30.44).round(1).values, "days_since_last_transaction": days_last.values,
        "validity_rule": "Rolling 60 hari", "membership_status": mstatus,
        "tier_note": [f"{t}: Rp{s:,.0f}" for t, s in zip(tier, spend)]}, index=cust.index)
    out["crm_customers"] = base.reset_index(drop=True)

    comp["opened_at"] = pd.to_datetime(comp["opened_at"])
    comp["closed_at"] = pd.to_datetime(comp["closed_at"])
    comp = comp.loc[comp.customer_id.isin(cid)]
    sev_map = {"HIGH": "High", "MEDIUM": "Medium", "LOW": "Low"}
    out["complaints"] = pd.DataFrame({
        "ticket_id": comp.complaint_id.values, "customer_id": comp.customer_id.map(cid).values,
        "category": comp.get("category", pd.Series("Lainnya", index=comp.index)).fillna("Lainnya").values,
        "opened_date": comp.opened_at.dt.normalize().values, "resolved_date": comp.closed_at.dt.normalize().values,
        "status": np.where(comp.status.astype(str).str.upper() == "CLOSED", "Resolved", "In Progress"),
        "priority": comp.severity.astype(str).str.upper().map(sev_map).fillna("Low").values})
    open_c = comp.loc[comp.closed_at.isna() | (comp.closed_at > T)]
    n_comp = comp.groupby("customer_id").size()
    n_open = open_c.groupby("customer_id").size()
    n_sev = open_c.loc[open_c.severity.astype(str).str.upper() == "HIGH"].groupby("customer_id").size()

    out["customer_consents"] = pd.DataFrame({"customer_id": cust.index.map(cid), "consent_email": consent.values,
                                             "consent_sms": consent.values, "consent_whatsapp": consent.values,
                                             "consent_push": consent.values, "consent_personalization": consent.values})
    out["communication_preferences"] = pd.DataFrame({
        "customer_id": cust.index.map(cid), "preferred_channel": pref.values, "max_contact_per_14d": 2, "language": "id",
        "quiet_hours_start": "20:00:00", "quiet_hours_end": "09:00:00", "preferred_time": "MORNING", "source": "CRM",
        "updated_at": reg.values})
    ev = []
    for ch in ("EMAIL", "SMS", "WHATSAPP", "PUSH"):
        ev.append(pd.DataFrame({"customer_id": cust.index.map(cid), "channel": ch, "purpose": "MARKETING",
                                "state": np.where(consent, "OPT_IN", "OPT_OUT"), "source": "CRM",
                                "captured_at": reg.values, "expires_at": pd.NaT}))
    ev = pd.concat(ev, ignore_index=True)
    ev.insert(0, "event_id", [f"CE{i + 1:08d}" for i in range(len(ev))])
    out["consent_events"] = ev

    refund_n = ref.groupby("customer_id").size()
    refund_amt = ref.groupby("customer_id")["amount"].sum()
    aov = r["avg_net_value"].reindex(cust.index)
    golden = pd.DataFrame({
        "golden_customer_id": cust.index.map(gid), "identity_status": "RESOLVED", "linked_customer_count": 1,
        "customer_ids": cust.index.map(cid), "source_systems": "CRM", "source_link_count": 1,
        "full_name": cust["full_name"].values, "phone": base.phone.values, "email": base.email.values,
        "city": base.city.values, "registration_date": reg.values, "total_transactions": ntx.values,
        "total_spend": spend.values, "loyalty_points": base.loyalty_points.values, "last_transaction_date": last.values,
        "days_since_registration": days_reg.values, "months_since_registration": base.months_since_registration.values,
        "days_since_last_transaction": days_last.values, "membership_tier": tier.values,
        "membership_status": mstatus, "tier_note": base.tier_note.values}, index=cust.index)
    out["golden_customers"] = golden.reset_index(drop=True)
    out["golden_customers_all"] = golden.reset_index(drop=True)
    c360 = golden.copy()
    c360["c360_total_transactions"] = ntx.values
    c360["c360_gross_spend"] = spend.values
    c360["c360_net_spend"] = spend.values
    c360["c360_avg_order_value"] = aov.round(0).values
    c360["c360_last_transaction_date"] = last.values
    c360["total_refunds"] = cust.index.map(refund_n).fillna(0).astype(int)
    c360["total_refund_amount"] = cust.index.map(refund_amt).fillna(0).round(0)
    c360["total_digital_interactions"] = 0
    c360["total_complaints"] = cust.index.map(n_comp).fillna(0).astype(int)
    c360["open_complaints"] = cust.index.map(n_open).fillna(0).astype(int)
    c360["open_severe_complaints"] = cust.index.map(n_sev).fillna(0).astype(int)
    for ch in ("email", "sms", "whatsapp", "push", "personalization"):
        c360[f"consent_{ch}"] = consent.values
    c360["last_consent_change"] = reg.values
    c360["consent_event_count"] = 4
    c360["preferred_channel"] = pref.values
    c360["max_contact_per_14d"] = 2
    c360["language"] = "id"
    c360["preferred_time"] = "MORNING"
    c360["total_campaign_exposures"] = 0
    c360["campaign_responses"] = 0
    c360["campaign_conversions"] = 0
    out["customer_360"] = c360.reset_index(drop=True)
    out["golden_customer_map"] = pd.DataFrame({"crm_customer_id": cust.index.map(cid), "golden_customer_id": cust.index.map(gid),
                                               "identity_status": "RESOLVED", "linked_customer_count": 1, "review_id": None})
    out["customer_identities"] = pd.DataFrame({"customer_id": cust.index.map(cid), "source_system": "CRM",
                                               "source_id": cust.index.astype(str), "registered_at": reg.values})
    out["identity_resolution"] = pd.DataFrame({"customer_id": cust.index.map(cid), "golden_customer_id": cust.index.map(gid),
                                               "identity_status": "RESOLVED", "match_method": "CUSTOMER_ID_UNIK",
                                               "match_score": 1.0, "match_reason": "customer_id unik dari sistem sumber",
                                               "resolved_at": T})

    # ---------------- hasil model
    rr = r.copy()
    rr["cid"] = rr.index.map(cid)
    rr["gid"] = rr.index.map(gid)
    rr = rr.loc[rr.cid.notna()]
    day = T.strftime("%Y%m%d")
    L = cfg["labels"]

    def reason_fmt(text, code):
        if not isinstance(text, str):
            return None
        feat, _, arah = (code or "|").partition("|")
        body = text.rsplit(" (", 1)[0]
        word = text.rsplit(" (", 1)[1].rstrip(")") if " (" in text else ""
        return f"{feat}: {body} — {word}"

    sc = rr.loc[rr.churn_probability.notna()]
    out["churn_predictions"] = pd.DataFrame({
        "prediction_id": [f"CHN-{day}-{i + 1:06d}" for i in range(len(sc))], "customer_id": sc.cid.values,
        "golden_customer_id": sc.gid.values, "prediction_type": "CHURN", "score": sc.churn_probability.values,
        "band": sc.churn_band.values,
        **{f"reason_code_{k}": [reason_fmt(t, c) for t, c in zip(sc[f"churn_reason_{k}"], sc.get(f"churn_reason_code_{k}", [None] * len(sc)))]
           for k in (1, 2, 3)},
        "model_version": sc.churn_model.values, "feature_set_version": "admin_features_v1",
        "label_definition_version": f"churn_{L['churn_days']}d", "prediction_date": T,
        "outcome_window_end": T + pd.Timedelta(days=L["churn_days"]), "valid_until": T + pd.Timedelta(days=30)})
    has_tx = rr.loc[rr.n_transactions.fillna(0) > 0]
    feat = lambda col, alt: has_tx[col].fillna(alt) if col in has_tx.columns else alt
    cf = pd.DataFrame({
        "customer_id": has_tx.cid.values, "golden_customer_id": has_tx.gid.values,
        "first_trx": pd.to_datetime(has_tx.first_purchase).values, "last_trx": pd.to_datetime(has_tx.last_purchase).values,
        "recency": has_tx.recency.values, "frequency": feat("cf_frequency_365", has_tx.frequency_12m).values,
        "monetary": feat("cf_monetary_365", has_tx.monetary_12m).round(0).values,
        "avg_order_value": feat("cf_avg_order_value", has_tx.avg_net_value).round(0).values,
        "tenure_days": feat("cf_tenure_days", has_tx.days_since_first).values,
        "unique_products": feat("cf_unique_products", pd.Series(0, index=has_tx.index)).values,
        "avg_days_between_trx": feat("cf_avg_days_between", pd.Series(np.nan, index=has_tx.index)).round(1).values,
        "recency_to_avg_gap": feat("cf_recency_to_avg_gap", pd.Series(np.nan, index=has_tx.index)).round(1).values,
        "scored": has_tx.churn_probability.notna().values, "churn_score": has_tx.churn_probability.values,
        "feature_as_of_date": T, "feature_set_version": "admin_features_v1"})
    out["churn_features"] = cf
    dcf = cf[["customer_id", "recency", "frequency", "monetary", "avg_order_value", "tenure_days", "unique_products",
              "avg_days_between_trx", "recency_to_avg_gap"]].copy()
    dcf["churn_probability"] = cf.churn_score.values
    dcf["churn_prediction"] = (cf.churn_score.fillna(0) >= 0.5).astype(int).values
    out["dataset_churn_features"] = dcf
    dcp = dcf.rename(columns={"churn_probability": "churn_prob", "churn_prediction": "churn_pred"})
    out["dataset_churn_predicted"] = dcp

    out["clv_results"] = pd.DataFrame({
        "golden_customer_id": has_tx.gid.values, "customer_id": has_tx.cid.values,
        "historical_value": has_tx.clv_historical.values, "forward_value": has_tx.clv_forward.values,
        "clv_total": has_tx.clv_total.values, "value_tier": has_tx.clv_tier.values,
        "value_horizon_months": cfg["clv"]["horizon_months"], "n_transactions": has_tx.n_transactions.values,
        "purchase_rate_per_month": has_tx.purchase_rate_per_month.round(3).values,
        "avg_net_value": has_tx.avg_net_value.round(0).values, "churn_score": has_tx.churn_probability.values,
        "churn_band": has_tx.churn_band.values,
        "retention_factor_12m": ((1 - has_tx.churn_probability) ** cfg["clv"]["churn_periods_per_year"]).fillna(0).round(4).values,
        "capped_flag": False, "method_version": "clv_formula_v1", "computed_at": T,
        "limitation": "Pendapatan, bukan laba; horizon 12 bulan; data sintetis"})
    out["clv_scores"] = pd.DataFrame({
        "golden_customer_id": has_tx.gid.values, "frequency": has_tx.n_transactions.values,
        "aov": has_tx.avg_net_value.round(0).values, "recency_days": has_tx.recency.values,
        "clv": has_tx.clv_total.values, "tier": has_tx.clv_tier.map(TIER_TITLE).values,
        "forward_value": has_tx.clv_forward.values, "historical_value": has_tx.clv_historical.values,
        "value_tier_frd": has_tx.clv_tier.values})
    out["hasil_clv_per_pelanggan"] = pd.DataFrame({
        "customer_id": has_tx.cid.values, "last_trx": pd.to_datetime(has_tx.last_purchase).values,
        "first_trx": pd.to_datetime(has_tx.first_purchase).values, "frequency": has_tx.n_transactions.values,
        "monetary": has_tx.historical_value.round(0).values, "unique_products": cf.unique_products.values,
        "registration_date": pd.to_datetime(has_tx.registration_date).values, "recency": has_tx.recency.values,
        "tenure_days": has_tx.days_since_first.values, "avg_order_value": has_tx.avg_net_value.round(0).values,
        "avg_days_between_trx": cf.avg_days_between_trx.values, "recency_to_avg_gap": cf.recency_to_avg_gap.values,
        "return_rate": (has_tx.index.map(refund_n).fillna(0) / has_tx.n_transactions.clip(lower=1)).values,
        "AOV": has_tx.avg_net_value.round(0).values, "tenure_years": (has_tx.days_since_first / 365).values,
        "freq_per_year": (has_tx.purchase_rate_per_month * 12).values, "CLV": has_tx.clv_total.values})

    stage_reason = {"NEW": "Belum belanja atau transaksi pertama baru", "ACTIVE": f"Belanja terakhir <= {cfg['lifecycle']['active_days']} hari",
                    "AT_RISK": f"Belanja terakhir {cfg['lifecycle']['active_days'] + 1}–{cfg['lifecycle']['lapsed_days']} hari",
                    "LAPSED": f"Tidak belanja > {cfg['lifecycle']['lapsed_days']} hari",
                    "REACTIVATED": f"Kembali belanja setelah jeda > {cfg['lifecycle']['lapsed_days']} hari"}
    out["lifecycle_results"] = pd.DataFrame({
        "customer_id": rr.cid.values, "golden_customer_id": rr.gid.values,
        "first_trx_date": pd.to_datetime(rr.first_purchase).values, "last_trx_date": pd.to_datetime(rr.last_purchase).values,
        "transactions": rr.n_transactions.fillna(0).astype(int).values, "longest_gap_days": np.nan,
        "last_return_date": (T - pd.to_timedelta(rr.days_since_last_return, unit="D")).values,
        "days_since_first": rr.days_since_first.values, "days_since_last": rr.recency.values,
        "lifecycle_stage": rr.lifecycle.values, "stage_reason": rr.lifecycle.map(stage_reason).values,
        "computed_at": T, "rule_version": "lifecycle_rules_v1"})
    loyal = rr.rfm_segment.isin(["Champions", "Loyal"]) & (rr.lifecycle == "ACTIVE")
    out["lifecycle_segments"] = pd.DataFrame({
        "golden_customer_id": rr.gid.values,
        "lifecycle_status": np.where(loyal, "Loyal Customers", rr.lifecycle.map(LIFECYCLE_LABEL)),
        "recency_days": rr.recency.values, "frequency": rr.n_transactions.fillna(0).astype(int).values,
        "monetary": rr.historical_value.fillna(0).round(0).values,
        "churn_prediction": (rr.churn_probability.fillna(0) >= 0.5).astype(int).values,
        "lifecycle_stage_frd": rr.lifecycle.values, "stage_reason": rr.lifecycle.map(stage_reason).values})

    win = cfg["rfm"]["window_days"]
    out["rfm_results"] = pd.DataFrame({
        "customer_id": has_tx.cid.values, "golden_customer_id": has_tx.gid.values,
        "first_trx_date": pd.to_datetime(has_tx.first_purchase).values, "last_trx_date": pd.to_datetime(has_tx.last_purchase).values,
        "recency_days": has_tx.recency.values, "frequency_12m": has_tx.frequency_12m.values,
        "monetary_12m": has_tx.monetary_12m.round(0).values, "rfm_status": has_tx.rfm_status.values,
        "R": has_tx.R.values, "F": has_tx.F.values, "M": has_tx.M.values, "rfm_code": has_tx.rfm_code.values,
        "rfm_total": (has_tx.R + has_tx.F + has_tx.M).values, "rfm_segment": has_tx.rfm_segment.values,
        "window_start": T - pd.Timedelta(days=win - 1), "window_end": T, "computed_at": T, "method_version": "rfm_quintile_v1"})
    scored_rfm = has_tx.loc[has_tx.rfm_status == "SCORED"]
    out["rfm_scores"] = pd.DataFrame({
        "golden_customer_id": scored_rfm.gid.values, "recency_days": scored_rfm.recency.values,
        "frequency": scored_rfm.frequency_12m.values, "monetary": scored_rfm.monetary_12m.round(0).values,
        "r_score": scored_rfm.R.values, "f_score": scored_rfm.F.values, "m_score": scored_rfm.M.values,
        "rfm_code": scored_rfm.rfm_code.values, "rfm_total_score": (scored_rfm.R + scored_rfm.F + scored_rfm.M).values,
        "rfm_segment": scored_rfm.rfm_segment.values})

    # propensity: purchase -> kolom "retail purchase", upsell -> kolom "service booking" (label disesuaikan di tampilan)
    def preds(target, prefix, ptype, days):
        s = rr.loc[rr.get(f"{target}_probability", pd.Series(dtype=float)).notna()] if f"{target}_probability" in rr else rr.iloc[0:0]
        return pd.DataFrame({
            "prediction_id": [f"{prefix}-{day}-{i + 1:06d}" for i in range(len(s))], "customer_id": s.cid.values,
            "golden_customer_id": s.gid.values, "prediction_type": ptype,
            "score": s.get(f"{target}_probability", pd.Series(dtype=float)).values,
            "band": s.get(f"{target}_band", pd.Series(dtype=object)).values,
            "reason_code_1": [reason_fmt(t, c) for t, c in zip(s.get(f"{target}_reason", []), s.get(f"{target}_reason_code_1", []))],
            "model_version": (inf.get("models", {}).get(target) or {}).get("model_id"),
            "feature_set_version": "admin_features_v1", "label_definition_version": f"{target}_{days}d",
            "prediction_date": T, "outcome_window_end": T + pd.Timedelta(days=days), "valid_until": T + pd.Timedelta(days=14)})
    rp = preds("purchase", "PRP", "PROPENSITY_RETAIL_PURCHASE", L["purchase_days"])
    up = preds("upsell", "PSB", "PROPENSITY_SERVICE_BOOKING", L["upsell_days"])
    out["retail_purchase_predictions"] = rp
    out["svc_booking_predictions"] = up
    out["propensity_predictions"] = pd.concat([up, rp], ignore_index=True)
    ps = rr.loc[rr.get("purchase_probability", pd.Series(dtype=float)).notna() | rr.get("upsell_probability", pd.Series(dtype=float)).notna()] \
        if "purchase_probability" in rr else rr.iloc[0:0]
    out["propensity_scores"] = pd.DataFrame({
        "golden_customer_id": ps.gid.values, "propensity_repeat_buy": ps.get("purchase_probability").values,
        "propensity_winback": np.nan, "propensity_high_value": ps.get("upsell_probability").values,
        "propensity_version": f"{(inf.get('models', {}).get('upsell') or {}).get('model_id')}|{(inf.get('models', {}).get('purchase') or {}).get('model_id')}",
        "as_of_date": T, "propensity_service_booking": ps.get("upsell_probability").values,
        "service_booking_band": ps.get("upsell_band").values, "propensity_retail_purchase": ps.get("purchase_probability").values,
        "retail_purchase_band": ps.get("purchase_band").values})

    # ---------------- NBA
    act = rr.nba_action.fillna("NO_ACTION")
    code_ = rr.nba_reason_code.fillna("ALL_CANDIDATES_BLOCKED")
    chan = rr.nba_channel
    rec_channel = np.where(act == "NO_ACTION", "No contact",
                           np.where(act == "RETENTION_CALL_OFFER", "Relationship-Manager Task",
                                    chan.map(lambda c: PREF_MAP.get(str(c), str(c) if isinstance(c, str) else "No contact"))))
    cat_of = {a["action_id"]: a["category"] for a in cfg["nba"]["catalog"]}
    dec_ids = [f"NBA-{day}-{i + 1:06d}" for i in range(len(rr))]
    out["nba_decisions"] = pd.DataFrame({
        "decision_id": dec_ids, "customer_id": rr.cid.values, "golden_customer_id": rr.gid.values, "decision_date": T,
        "selected_action_id": act.values, "action_category": act.map(lambda a: cat_of.get(a, "SERVICE" if a == "COMPLAINT_RESOLUTION" else None)).values,
        "channel": chan.values, "send_window": np.where(act == "NO_ACTION", None, "09:00-12:00"),
        "expected_value": rr.nba_expected_value.values, "propensity_used": rr.nba_propensity.values,
        "incentive_value": rr.nba_incentive.values, "second_action_id": rr.nba_second_action.values,
        "no_action_reason": np.where(act == "NO_ACTION", code_, None), "rationale": rr.nba_reason.values,
        "lifecycle_stage": rr.lifecycle.values, "rfm_segment": rr.rfm_segment.values, "value_tier": rr.clv_tier.values,
        "churn_score": rr.churn_probability.values, "churn_band": rr.churn_band.values,
        "svc_score": rr.get("upsell_probability").values, "retail_score": rr.get("purchase_probability").values,
        "contacts_14d": 0, "freq_cap": 2, "degraded_input": False, "min_ev_threshold": cfg["nba"]["min_ev_threshold"],
        "rule_version": "nba_rules_v1", "parameter_version": f"rules_v{company.config_meta()['version']}",
        "model_versions": "|".join(str((inf.get("models", {}).get(t) or {}).get("model_id")) for t in ("churn", "purchase", "upsell"))})
    out["nba_decisions_v2"] = pd.DataFrame({
        "decision_id": dec_ids, "golden_customer_id": rr.gid.values, "crm_customer_id": rr.cid.values,
        "lifecycle_status": rr.lifecycle.map(LIFECYCLE_LABEL).values, "clv_tier": rr.clv_tier.map(TIER_TITLE).fillna("Insufficient History").values,
        "contact_frequency_30d": 0, "contact_source": "tidak ada riwayat kontak",
        "selected_action": act.map(NBA_CATEGORY).fillna("NO_ACTION").values,
        "reason_code": np.where(code_ == "SELECTED", "SELECTED_" + act, code_),
        "reason_detail": rr.nba_reason.values, "expected_value": rr.nba_expected_value.values,
        "recommended_channel": rec_channel, "decision_version": "nba_rules_v1", "as_of_date": T,
        "decision_timestamp": pd.Timestamp.now().floor("s"), "source_reference": "inferensi admin",
        "source_sha256": "-", "imported_at": pd.Timestamp.now().floor("s"), "frd_action_id": act.values,
        "incentive_value": rr.nba_incentive.values, "send_window": np.where(act == "NO_ACTION", None, "09:00-12:00")})
    out["nba_decision_imports"] = pd.DataFrame([{
        "decision_version": "nba_rules_v1", "source_reference": "inferensi admin", "source_sha256": "-",
        "source_row_count": len(rr), "id_mapping_method": "CUSTOMER_ID_FROM_SOURCE", "imported_at": pd.Timestamp.now().floor("s"),
        "as_of_date": T, "decision_timestamp": pd.Timestamp.now().floor("s")}])
    out["nba_action_catalog"] = pd.DataFrame([{
        "action_id": a["action_id"], "category": a["category"], "description": a["description"],
        "allowed_channels": ",".join(a["allowed_channels"]), "incentive_band": a["incentive_band"],
        "incentive_pct": a["incentive_pct"], "action_weight": a["action_weight"], "propensity_source": a["propensity"],
        "revenue_source": "-", "status": "ACTIVE" if a.get("active", True) else "INACTIVE",
        "suitability_rule": json.dumps(a.get("rule", {}).get("suitability"), ensure_ascii=False),
        "eligibility_rule": json.dumps(a.get("rule", {}).get("eligibility"), ensure_ascii=False),
        "incentive_max": cfg["nba"]["incentive_bands"].get(a["incentive_band"], 0), "action_version": "nba_rules_v1"}
        for a in cfg["nba"]["catalog"]])

    # ---------------- info model
    cm = (inf.get("models") or {}).get("churn") or {}
    from . import pipeline as P
    st = P.model_status(company)["churn"]["model"] or {}
    metrics = {"model_version": cm.get("model_id"), "algorithm": cm.get("algorithm"), "status": cm.get("status"),
               "label_definition": {"version": f"churn_{L['churn_days']}d",
                                    "text": f"Churn = tidak ada pembelian bersih dalam {L['churn_days']} hari setelah tanggal prediksi.",
                                    "horizon_days": L["churn_days"], "population": f"belanja terakhir <= {L['active_days']} hari"},
               "metrics_test": {"model": {"roc_auc": st.get("valid_auc")}}, "source": st.get("source")}
    out["churn_model_info"] = pd.DataFrame([{"model_version": cm.get("model_id"), "score_cutoff": T, "rows": cm.get("scored"),
                                             "source_file": "inferensi admin", "source_sha256": "-",
                                             "metrics_json": json.dumps(metrics, ensure_ascii=False), "applied_at": pd.Timestamp.now().floor("s")}])
    out["model_artifacts"], out["model_reports"] = _model_meta(company, cfg, inf, T)
    out["churn_scores_by_cutoff"] = _churn_by_cutoff(company, tables, out["transactions"], cid, cfg)
    out["data_load_log"] = pd.DataFrame([{"group": "upload admin", "file_name": f"{t}.csv", "table_name": t,
                                          "rows": int(len(df)), "sha256": "-", "load_version": company.id,
                                          "loaded_at": pd.Timestamp.now().floor("s")} for t, df in tables.items()])
    out["data_load_notes"] = pd.DataFrame([{"object": "perusahaan", "note": f"{company.info.get('name')} · data s.d. {T.date()}"}])
    return out


def _churn_by_cutoff(company: Company, tables: dict, tx_old: pd.DataFrame, cid: dict, cfg: dict) -> pd.DataFrame:
    """Peluang churn model aktif pada tanggal potong yang dipakai Revenue Forecasting (T, T-91, T-183 hari)."""
    import joblib
    from . import features as F
    from . import pipeline as P
    m = P.model_for(company, "churn")
    if not m:
        return pd.DataFrame(columns=["cutoff", "customer_id", "p"])
    model = joblib.load(m["file"])
    Pd = F.prepare(tables)
    done = tx_old.loc[tx_old.status == "Completed", "transaction_date"]
    T = pd.Timestamp(done.max()).normalize()
    parts = []
    for back in (0, 1, 2):
        cut = T - pd.Timedelta(days=round(30.44 * 3 * back))
        X = F.hitung_fitur(Pd, cut, cfg["labels"]["active_days"])
        if X.empty:
            continue
        p = model.predict_proba(X[m["features"]])[:, 1]
        parts.append(pd.DataFrame({"cutoff": cut.date(), "customer_id": X.index.map(cid), "p": np.round(p, 4)}))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["cutoff", "customer_id", "p"])


def _importance(company: Company, target: str) -> dict:
    """Fitur dan bobot global model (LR: |koefisien|, LightGBM/XGBoost: feature_importances_)."""
    import joblib
    from . import pipeline as P
    m = P.model_for(company, target)
    try:
        model = joblib.load(m["file"])
        est = model.steps[-1][1] if hasattr(model, "steps") else model
        if hasattr(est, "coef_"):
            raw, kind = np.ravel(est.coef_), "coef"
        else:
            raw, kind = np.asarray(est.feature_importances_, dtype=float), "importance"
        return {"features": list(m["features"]), "importance_kind": kind,
                "importance": {f: float(v) for f, v in zip(m["features"], raw)}}
    except Exception:
        return {"features": list((m or {}).get("features") or [])}


def _model_meta(company: Company, cfg: dict, inf: dict, T: pd.Timestamp) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Artefak & laporan model yang dipakai perusahaan ini (dibaca AI Governance dan halaman propensity)."""
    import hashlib
    from . import pipeline as P
    L = cfg["labels"]
    st = P.model_status(company)
    titles = {"churn": f"Peluang churn: tidak belanja dalam {L['churn_days']} hari",
              "purchase": f"Peluang belanja lagi dalam {L['purchase_days']} hari",
              "upsell": f"Peluang belanja naik ≥ {L['upsell_pct']}% dalam {L['upsell_days']} hari (upsell)"}
    arts, reps = [], []
    for target, artifact, report in (("churn", "churn_model", "churn_model_report.json"),
                                     ("upsell", "svc_booking_model", "svc_booking_report.json"),
                                     ("purchase", "retail_purchase_model", "retail_purchase_report.json")):
        m = (st.get(target) or {}).get("model") or {}
        if not m:
            continue
        reg = next((r for r in company.registry() if r["model_id"] == m.get("model_id")), {})
        content = {"model_version": m.get("model_id"), "title": titles[target],
                   "algorithm_text": f"{m.get('algorithm_label')} ({'model bawaan' if m.get('status') == 'BASELINE' else 'retrain dari data perusahaan'})",
                   "labels": m.get("labels"), "trained_until": m.get("trained_until"),
                   "ml_evaluation": {"metrics": {"roc_auc": reg.get("test_auc") or m.get("valid_auc"),
                                                 "valid_auc": m.get("valid_auc"), "test_auc": reg.get("test_auc")},
                                     "split": reg.get("snapshots")},
                   "source": m.get("source") or "retrain di menu Admin"}
        if target == "churn":
            content["bands"] = {"method": "fixed_cuts", "names": cfg["bands"]["names"], "cuts": [0.0, *cfg["bands"]["cuts"], 1.0]}
        content.update(_importance(company, target))
        if target == "churn":
            content["prediction_date"] = str(T.date())
            content["outcome_window_days"] = L["churn_days"]
        js = json.dumps(content, ensure_ascii=False, default=str)
        arts.append({"artifact": artifact, "version": m.get("model_id"), "schema_version": "admin_v1",
                     "created_at": pd.Timestamp.now().floor("s"), "content_json": js,
                     "sha256": hashlib.sha256(js.encode()).hexdigest()})
        reps.append({"report_file": report, "content_json": json.dumps(
            {"summary": content["ml_evaluation"], "label_definition": m.get("labels")}, ensure_ascii=False, default=str)})
    rules = {"clv_rules": ("clv_report.json", {"method_version": "clv_formula_v1", **cfg["clv"]}),
             "rfm_rules": ("rfm_report.json", {"method_version": "rfm_quintile_v1", **cfg["rfm"]}),
             "lifecycle_rules": ("lifecycle_report.json", {"rule_version": "lifecycle_rules_v1", **cfg["lifecycle"]}),
             "nba_rules": ("nba_report.json", {"rule_version": "nba_rules_v1",
                                               **{k: v for k, v in cfg["nba"].items() if k != "catalog"}})}
    ver = company.config_meta()["version"]
    for artifact, (report, content) in rules.items():
        content = {**content, "rules_version": ver, "computed_at": str(T.date())}
        js = json.dumps(content, ensure_ascii=False, default=str)
        arts.append({"artifact": artifact, "version": f"{content.get('method_version') or content.get('rule_version')}",
                     "schema_version": "admin_v1", "created_at": pd.Timestamp.now().floor("s"), "content_json": js,
                     "sha256": hashlib.sha256(js.encode()).hexdigest()})
        reps.append({"report_file": report, "content_json": json.dumps({"summary": content}, ensure_ascii=False, default=str)})
    return pd.DataFrame(arts), pd.DataFrame(reps)


def build(company: Company, actor: str, activate: bool = True) -> dict:
    import duckdb
    t0 = time.time()
    tabs = build_tables(company)
    out_dir = company.dir / "dashboard"
    out_dir.mkdir(exist_ok=True)
    path = out_dir / f"dashboard_{time.strftime('%Y%m%d-%H%M%S')}.duckdb"
    tpl = template_path()
    con = duckdb.connect(str(path))
    try:
        con.execute(f"ATTACH '{tpl.as_posix()}' AS tpl (READ_ONLY)")
        names = [r[0] for r in con.execute(
            "SELECT table_name FROM duckdb_tables() WHERE database_name = 'tpl' AND schema_name = 'main'").fetchall()]
        for t in names:
            con.execute(f'CREATE TABLE "{t}" AS SELECT * FROM tpl.main."{t}" LIMIT 0')
            for (tb, col) in VARCHAR_OVERRIDES:
                if tb == t:
                    con.execute(f'ALTER TABLE "{t}" ALTER "{col}" TYPE VARCHAR')
        if "lifecycle_transitions" in names:
            con.execute('INSERT INTO "lifecycle_transitions" SELECT * FROM tpl.main."lifecycle_transitions" LIMIT 0')
        con.execute("DETACH tpl")
        counts = {}
        for t, df in tabs.items():
            if t in ("id_map", "churn_scores_by_cutoff"):
                con.register("_df", df)
                con.execute(f'CREATE TABLE "{t}" AS SELECT * FROM _df')
                con.unregister("_df")
                continue
            if t not in names:
                continue
            cols = [r[0] for r in con.execute(f"SELECT column_name FROM information_schema.columns WHERE table_name = '{t}'").fetchall()]
            df = df[[c for c in df.columns if c in cols]]
            con.register("_df", df)
            con.execute(f'INSERT INTO "{t}" BY NAME SELECT * FROM _df')
            con.unregister("_df")
            counts[t] = int(len(df))
        from services.recommendation_sql import RECO_SQL, RECO_TABLE
        con.execute(f'CREATE TABLE "{RECO_TABLE}" AS {RECO_SQL}')
        counts[RECO_TABLE] = con.execute(f'SELECT count(*) FROM "{RECO_TABLE}"').fetchone()[0]
        con.execute("CHECKPOINT")
    finally:
        con.close()
    info = {"company_id": company.id, "company_name": company.info.get("name"), "db_path": str(path),
            "built_at": now(), "built_by": actor, "cutoff": (company.inference_summary() or {}).get("cutoff"),
            "inference_at": (company.inference_summary() or {}).get("at"),
            "rows": counts, "seconds": round(time.time() - t0, 1)}
    _write_json(company.dir / "dashboard" / "latest.json", info)
    if activate:
        old = active_info()
        _write_json(ACTIVE_FILE, info)
        _clear_caches()
        company.audit("COMPANY_ACTIVATED", actor, {"db": path.name, "cutoff": info["cutoff"]})
        if old and old.get("db_path") != str(path):           # bersihkan file lama perusahaan yang sama
            try:
                op = Path(old["db_path"])
                if op.parent == path.parent:
                    op.unlink()
            except Exception:
                pass
    return info
