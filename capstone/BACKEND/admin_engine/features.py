"""Fitur dan label untuk churn, purchase, upsell.

Cara hitungnya SAMA PERSIS dengan script latihan di New Data/output/batch_1_training
(churn.py, purchase.py, upsell.py), supaya model bawaan (.joblib dari script itu) bisa
dipakai langsung, dan model hasil retrain di aplikasi memakai fitur yang sama.

    tanggal potong T
    FITUR  = hanya dari data dengan tanggal <= T
    LABEL  = dilihat dari periode SESUDAH T (jumlah harinya diatur di Pengaturan Aturan)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

BASE_FEATURES = ["recency_days", "frequency_365", "monetary_365", "monetary_90", "avg_order_value",
                 "avg_days_between", "recency_to_avg_gap", "tenure_days", "unique_products",
                 "complaints_90d", "open_complaints"]
UPSELL_FEATURES = ["recency_days", "frequency_365", "monetary_365", "monetary_90", "spend_trend",
                   "avg_order_value", "avg_days_between", "recency_to_avg_gap", "tenure_days",
                   "unique_products", "complaints_90d", "open_complaints"]
FEATURES = {"churn": BASE_FEATURES, "purchase": BASE_FEATURES, "upsell": UPSELL_FEATURES}

TEXT = {
    "recency_days": "Belanja terakhir {:.0f} hari lalu",
    "frequency_365": "{:.0f} transaksi dalam 12 bulan",
    "monetary_365": "Total belanja 12 bulan Rp {:,.0f}",
    "monetary_90": "Belanja 90 hari terakhir Rp {:,.0f}",
    "spend_trend": "Belanja 90 hari terakhir {:.1f}x rata-rata biasanya",
    "avg_order_value": "Rata-rata belanja Rp {:,.0f}",
    "avg_days_between": "Biasanya belanja tiap {:.0f} hari",
    "recency_to_avg_gap": "Jeda belanja {:.1f}x dari kebiasaannya",
    "tenure_days": "Menjadi pelanggan selama {:.0f} hari",
    "unique_products": "Pernah membeli {:.0f} produk berbeda",
    "complaints_90d": "{:.0f} keluhan dalam 90 hari terakhir",
    "open_complaints": "{:.0f} keluhan masih terbuka",
}
DIRECTION = {"churn": ("meningkatkan risiko", "menurunkan risiko"),
             "purchase": ("meningkatkan peluang", "menurunkan peluang"),
             "upsell": ("meningkatkan peluang", "menurunkan peluang")}


def reason_text(feature: str, value: float, positive: bool, target: str) -> str:
    up, down = DIRECTION[target]
    return TEXT[feature].format(value).replace(",", ".") + f" ({up if positive else down})"


def prepare(tables: dict[str, pd.DataFrame]) -> dict:
    """Bersihkan data sekali: pembelian bersih setelah refund (sama seperti script)."""
    tx = tables["transactions"].drop_duplicates().copy()
    tx["transaction_datetime"] = pd.to_datetime(tx["transaction_datetime"])
    beli = tx.loc[(tx.transaction_type == "PURCHASE") & (tx.status == "COMPLETED")].copy()
    refund = tx.loc[(tx.transaction_type == "REFUND") & (tx.status == "COMPLETED")]
    total_refund = refund.groupby("reference_transaction_id")["amount"].sum()
    beli["refund"] = beli["transaction_id"].map(total_refund).fillna(0.0)
    beli["net"] = beli["amount"].astype(float) - beli["refund"]
    beli = beli.loc[beli["net"] > 0].copy()                      # refund penuh tidak dihitung
    beli["tanggal"] = beli["transaction_datetime"].dt.normalize()
    cust = tables["customers"].copy()
    cust["registration_date"] = pd.to_datetime(cust["registration_date"])
    items = tables.get("transaction_items")
    comp = tables.get("complaints")
    if comp is not None and len(comp):
        comp = comp.copy()
        comp["opened_at"] = pd.to_datetime(comp["opened_at"])
        comp["closed_at"] = pd.to_datetime(comp["closed_at"])
    return {"beli": beli, "customer": cust, "item": items, "complaint": comp,
            "products": tables.get("products"),
            "T": beli["tanggal"].max(), "start": beli["tanggal"].min()}


def hitung_fitur(P: dict, T: pd.Timestamp, active_days: int = 180, upsell_population: bool = False) -> pd.DataFrame:
    beli, customer, item, complaint = P["beli"], P["customer"], P["item"], P["complaint"]
    b = beli.loc[beli.tanggal <= T]
    b12 = b.loc[b.tanggal > T - pd.Timedelta(days=365)]
    b90 = b.loc[b.tanggal > T - pd.Timedelta(days=90)]
    f = b.groupby("customer_id").agg(terakhir=("tanggal", "max"), pertama=("tanggal", "min"),
                                     n_semua=("transaction_id", "count"))
    f["recency_days"] = (T - f["terakhir"]).dt.days
    f["frequency_365"] = b12.groupby("customer_id").size()
    f["monetary_365"] = b12.groupby("customer_id")["net"].sum()
    f["monetary_90"] = b90.groupby("customer_id")["net"].sum()
    f = f.fillna({"frequency_365": 0, "monetary_365": 0, "monetary_90": 0})
    f["avg_order_value"] = f["monetary_365"] / f["frequency_365"].clip(lower=1)
    rentang = (f["terakhir"] - f["pertama"]).dt.days
    f["avg_days_between"] = (rentang / (f["n_semua"] - 1).clip(lower=1)).clip(lower=1)
    f["recency_to_avg_gap"] = f["recency_days"] / f["avg_days_between"]
    f["spend_trend"] = (f["monetary_90"] / (f["monetary_365"] / 4).clip(lower=1)).clip(upper=4)
    reg = customer.set_index("customer_id")["registration_date"]
    f["tenure_days"] = (T - f.index.map(reg)).days
    if item is not None and len(item):
        it = item.merge(b[["transaction_id", "customer_id"]], on="transaction_id")
        f["unique_products"] = it.groupby("customer_id")["product_id"].nunique()
    else:
        f["unique_products"] = 0
    if complaint is not None and len(complaint):
        k = complaint.loc[complaint.opened_at <= T]
        f["complaints_90d"] = k.loc[k.opened_at > T - pd.Timedelta(days=90)].groupby("customer_id").size()
        masih_buka = k.loc[k.closed_at.isna() | (k.closed_at > T)]
        f["open_complaints"] = masih_buka.groupby("customer_id").size()
    else:
        f["complaints_90d"] = 0
        f["open_complaints"] = 0
    f = f.fillna(0)
    m = f["recency_days"] <= active_days
    if upsell_population:
        m &= f["monetary_90"] > 0
    f = f.loc[m]
    return f.drop(columns=["terakhir", "pertama", "n_semua"]).astype(float)


def hitung_label(P: dict, T: pd.Timestamp, ids: pd.Series, target: str, cfg: dict) -> pd.Series:
    beli = P["beli"]
    if target == "churn":
        depan = beli.loc[(beli.tanggal > T) & (beli.tanggal <= T + pd.Timedelta(days=cfg["churn_days"]))]
        return (~ids.isin(set(depan["customer_id"]))).astype(int)
    if target == "purchase":
        depan = beli.loc[(beli.tanggal > T) & (beli.tanggal <= T + pd.Timedelta(days=cfg["purchase_days"]))]
        return ids.isin(set(depan["customer_id"])).astype(int)
    days = cfg["upsell_days"]
    ratio = 1 + cfg["upsell_pct"] / 100.0
    sebelum = beli.loc[(beli.tanggal > T - pd.Timedelta(days=days)) & (beli.tanggal <= T)]
    sesudah = beli.loc[(beli.tanggal > T) & (beli.tanggal <= T + pd.Timedelta(days=days))]
    b = ids.map(sebelum.groupby("customer_id")["net"].sum()).fillna(0)
    a = ids.map(sesudah.groupby("customer_id")["net"].sum()).fillna(0)
    return ((b > 0) & (a >= ratio * b)).astype(int)


def horizon(target: str, cfg: dict) -> int:
    return {"churn": cfg["churn_days"], "purchase": cfg["purchase_days"], "upsell": cfg["upsell_days"]}[target]


def snapshot_dates(P: dict, target: str, cfg: dict, n: int = 9) -> list[pd.Timestamp]:
    akhir, awal = P["T"], P["start"]
    return list(pd.date_range(awal + pd.Timedelta(days=180),
                              akhir - pd.Timedelta(days=horizon(target, cfg)), freq="ME")[-n:])
