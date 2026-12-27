"""Hitung fitur dari data upload, lalu inferensi churn, CLV, RFM dan lifecycle.

Model dan aturan diambil dari model_artifacts di hasil.duckdb (churn_lr_v1, clv_rules,
rfm_rules, lifecycle_rules), jadi cara hitungnya sama persis dengan pipeline prediksi.
Tanggal potong T = tanggal transaksi terakhir di data yang di-upload.

Fitur churn (sama dengan prediksi/churn.py):
    transaksi valid = status Completed, tanggal <= T, bukan refund penuh (per T)
    nilai bersih    = final_amount dikurangi refund yang sudah terjadi <= T
    recency, frequency & monetary 365 hari terakhir, rata-rata nilai belanja, tenure,
    jumlah produk/layanan berbeda, rata-rata jarak antar-belanja, jeda dibanding kebiasaan.
Populasi churn: pernah belanja dan belanja terakhir <= 180 hari sebelum T.
"""

from __future__ import annotations

import json
import os
import time

import numpy as np
import pandas as pd

from . import rules as R

ARTIFACTS = ("churn_model", "clv_rules", "rfm_rules", "lifecycle_rules")


def load_artifacts() -> dict[str, dict]:
    import duckdb

    try:
        from config import DATABASE_PATH
    except Exception:
        DATABASE_PATH = os.environ.get("DATABASE_PATH", "hasil.duckdb")
    con = duckdb.connect(str(DATABASE_PATH), read_only=True)
    try:
        rows = con.execute("SELECT artifact, content_json FROM model_artifacts WHERE artifact IN (?, ?, ?, ?)",
                           list(ARTIFACTS)).fetchall()
    finally:
        con.close()
    out = {a: json.loads(c) for a, c in rows}
    missing = [a for a in ARTIFACTS if a not in out]
    if missing:
        raise ValueError("Model/aturan belum ada di hasil.duckdb: " + ", ".join(missing))
    return out


def _fmt(template: str, v: float) -> str:
    return template.format(v=v).replace(",", ".")


def build_features(tables: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.Timestamp]:
    tx = tables["transactions"].copy()
    tx["d"] = pd.to_datetime(tx.transaction_date).dt.normalize()
    T = tx["d"].max()
    tx = tx.loc[(tx.status.astype(str).str.lower() == "completed") & (tx.d <= T)]

    ref = tables.get("refunds")
    if ref is not None and len(ref):
        r = ref.loc[pd.to_datetime(ref.refund_date).dt.normalize() <= T]
        agg = r.groupby("transaction_id").agg(refund_amount=("refund_amount", "sum"),
                                              full=("refund_type", lambda s: (s.astype(str).str.upper() == "FULL").any()))
        tx = tx.merge(agg, left_on="transaction_id", right_index=True, how="left")
    else:
        tx["refund_amount"], tx["full"] = 0.0, False
    tx["refund_amount"] = tx["refund_amount"].fillna(0.0)
    tx["full"] = tx["full"].eq(True)
    v = tx.loc[~tx.full].copy()
    v["net"] = v.final_amount.astype(float) - v.refund_amount

    g = v.groupby("customer_id")
    f = pd.DataFrame({"first_d": g.d.min(), "last_d": g.d.max(), "n_all": g.size(), "historical_value": g.net.sum()})
    w = v.loc[v.d > T - pd.Timedelta(days=365)].groupby("customer_id")
    f["frequency"] = w.size()
    f["monetary"] = w.net.sum()
    f[["frequency", "monetary"]] = f[["frequency", "monetary"]].fillna(0.0)

    items = tables.get("transaction_items")
    if items is not None and len(items):
        up = items.loc[items.transaction_id.isin(set(v.transaction_id))].merge(
            v[["transaction_id", "customer_id"]], on="transaction_id").groupby("customer_id").item_code.nunique()
        f["unique_products"] = up
    f["unique_products"] = f.get("unique_products", pd.Series(dtype=float)).fillna(0.0)

    # pelanggan kembali setelah jeda > 180 hari (untuk lifecycle)
    vs = v.sort_values(["customer_id", "d"])
    gap = vs.groupby("customer_id").d.diff().dt.days
    ret = vs.loc[gap > 180].groupby("customer_id").d.max()
    f["last_return_d"] = ret

    cust = tables["customers"][["customer_id", "registration_date"]].copy()
    cust["registration_date"] = pd.to_datetime(cust.registration_date).dt.normalize()
    out = cust.merge(f, left_on="customer_id", right_index=True, how="left")
    out["has_transaction"] = out.n_all.notna()
    out["recency"] = (T - out.last_d).dt.days
    out["tenure_days"] = (T - out.registration_date).dt.days
    out["days_since_first"] = (T - out.first_d).dt.days
    out["days_since_last_return"] = (T - out.last_return_d).dt.days
    out["avg_order_value"] = np.where(out.frequency > 0, out.monetary / out.frequency.where(out.frequency > 0, 1), 0.0)
    span = (out.last_d - out.first_d).dt.days
    out["avg_days_between_trx"] = np.maximum(
        np.where(out.n_all > 1, span / (out.n_all - 1).where(out.n_all > 1, 1), out.tenure_days), 1)
    out["recency_to_avg_gap"] = out.recency / out.avg_days_between_trx
    return out, T


def run(tables: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, dict]:
    t0 = time.time()
    art = load_artifacts()
    model, clv_r, rfm_r, life_r = (art[a] for a in ARTIFACTS)
    feat, T = build_features(tables)

    # ---------------- churn
    elig = feat.has_transaction & (feat.recency <= model["population"]["max_days_since_last_transaction"]) \
        & (feat.tenure_days >= 0)
    X = feat.loc[elig, model["features"]].astype(float)
    score = R.score_from_json(model, X.values)
    contrib = R.contributions(model, X.values)
    defs = model["feature_rules"]["definitions"]
    reasons = []
    for k in range(len(X)):
        order = np.argsort(-np.abs(contrib[k]))[:3]
        reasons.append([f"{_fmt(defs[model['features'][j]], float(X.iat[k, j]))} "
                        f"({'menaikkan' if contrib[k, j] > 0 else 'menurunkan'} risiko)" for j in order])
    feat["churn_score"] = np.nan
    feat.loc[elig, "churn_score"] = np.round(score, 4)
    feat["churn_band"] = None
    feat.loc[elig, "churn_band"] = [R.band_from_json(model, s) for s in score]
    for i in range(3):
        feat[f"churn_reason_{i + 1}"] = None
        feat.loc[elig, f"churn_reason_{i + 1}"] = [r[i] if len(r) > i else None for r in reasons]
    feat["churn_status"] = np.select([elig, ~feat.has_transaction], ["SCORED", "NOT_SCORED_NO_TRANSACTION"],
                                     "NOT_SCORED_LAPSED")

    # ---------------- CLV, RFM, lifecycle
    clv_rows, rfm_rows, life = [], [], []
    for r in feat.itertuples(index=False):
        has = bool(r.has_transaction)
        if has:
            cs = None if pd.isna(r.churn_score) else float(r.churn_score)
            clv_rows.append(R.clv_from_rules(clv_r, historical_value=float(r.historical_value),
                                             n_transactions=int(r.n_all), days_since_first=int(r.days_since_first),
                                             churn_score=cs))
        else:
            clv_rows.append({"value_tier": "NO_TRANSACTION"})
        rfm_rows.append(R.rfm_from_rules(rfm_r, has_transaction=has,
                                         days_since_first=None if not has else int(r.days_since_first),
                                         recency_days=None if not has else int(r.recency),
                                         frequency_12m=0 if not has else int(r.frequency),
                                         monetary_12m=0.0 if not has else float(r.monetary)))
        life.append(R.lifecycle_from_rules(
            life_r, days_since_first=None if not has else int(r.days_since_first),
            days_since_last=None if not has else int(r.recency),
            days_since_last_return=None if pd.isna(r.days_since_last_return) else int(r.days_since_last_return)))
    clv = pd.DataFrame(clv_rows, index=feat.index)
    rfm = pd.DataFrame(rfm_rows, index=feat.index)
    feat = pd.concat([feat, clv[["value_tier", "forward_value", "clv_total"]].reindex(columns=["value_tier", "forward_value", "clv_total"]),
                      rfm.reindex(columns=["rfm_status", "R", "F", "M", "rfm_code", "rfm_segment"])], axis=1)
    feat["lifecycle"] = life

    names = tables["customers"].set_index("customer_id")
    extra = [c for c in ("full_name", "city", "membership_tier") if c in names.columns]
    out = feat.merge(names[extra], left_on="customer_id", right_index=True, how="left")
    cols = ["customer_id", *extra, "registration_date", "lifecycle", "recency", "frequency", "monetary",
            "avg_order_value", "tenure_days", "unique_products", "avg_days_between_trx", "recency_to_avg_gap",
            "historical_value", "churn_status", "churn_score", "churn_band", "churn_reason_1", "churn_reason_2",
            "churn_reason_3", "forward_value", "clv_total", "value_tier", "rfm_status", "R", "F", "M",
            "rfm_code", "rfm_segment"]
    out = out[cols]
    out["cutoff_date"] = str(T.date())
    out["model_version"] = model.get("model_version", "churn_model")
    scored = out.loc[out.churn_status == "SCORED"]
    summary = {
        "cutoff": str(T.date()),
        "prediction_window": f"{(T + pd.Timedelta(days=1)).date()} s.d. {(T + pd.Timedelta(days=model.get('horizon_days', 90))).date()}",
        "customers": int(len(out)), "churn_scored": int(len(scored)),
        "churn_status": out.churn_status.value_counts().to_dict(),
        "churn_bands": scored.churn_band.value_counts().to_dict(),
        "avg_churn_score": round(float(scored.churn_score.mean()), 4) if len(scored) else None,
        "clv_tiers": out.value_tier.value_counts().to_dict(),
        "total_clv": float(out.clv_total.fillna(0).sum()),
        "rfm_segments": out.rfm_segment.value_counts().to_dict(),
        "lifecycle": out.lifecycle.value_counts().to_dict(),
        "models": {"churn": model.get("model_version"), "clv": clv_r.get("method_version"),
                   "rfm": rfm_r.get("method_version"), "lifecycle": life_r.get("rule_version")},
        "seconds": round(time.time() - t0, 1),
    }
    return out, summary
