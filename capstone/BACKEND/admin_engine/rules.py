"""RFM, lifecycle, dan CLV dengan aturan yang bisa diatur (nilai bawaan = aturan lama).

    RFM       : rfm_quintile_v1. Skor R/F/M 1–5 dari kuintil data perusahaan ini (dihitung ulang tiap
                inferensi), kode "R-F-M", segmen dari aturan segmen (bawaan: Champions, Loyal, Potential,
                At Risk, Hibernating, Need Attention). Belum dinilai bila belum pernah belanja, transaksi
                pertama < new_days, atau tidak ada transaksi dalam window_days.
    Lifecycle : NEW (belum belanja / transaksi pertama < new_days), REACTIVATED (kembali setelah jeda
                > lapsed_days), ACTIVE (<= active_days), AT_RISK (<= lapsed_days), LAPSED.
    CLV       : clv_formula_v1. clv_total = nilai historis + laju belanja/bulan x 12 x rata-rata nilai
                x (1 - skor churn)^4, dibatasi persentil 99. Tier: INSUFFICIENT_HISTORY bila transaksi
                < minimum; BRONZE bila proyeksi < 1 transaksi; sisanya tersil SILVER / GOLD / PLATINUM.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .nba import cond_mask


def customer_base(P: dict, cfg: dict) -> pd.DataFrame:
    beli, T = P["beli"], P["T"]
    window = cfg["rfm"]["window_days"]
    lapsed = cfg["lifecycle"]["lapsed_days"]
    b = beli.loc[beli.tanggal <= T].sort_values(["customer_id", "tanggal"])
    g = b.groupby("customer_id")
    base = pd.DataFrame({"first_purchase": g.tanggal.min(), "last_purchase": g.tanggal.max(),
                         "n_transactions": g.size(), "historical_value": g.net.sum()})
    w = b.loc[b.tanggal > T - pd.Timedelta(days=window)].groupby("customer_id")
    base["frequency_12m"] = w.size()
    base["monetary_12m"] = w.net.sum()
    base[["frequency_12m", "monetary_12m"]] = base[["frequency_12m", "monetary_12m"]].fillna(0)
    base["recency"] = (T - base.last_purchase).dt.days
    base["days_since_first"] = (T - base.first_purchase).dt.days
    # transaksi "kembali": belanja setelah jeda > lapsed_days dari belanja sebelumnya
    gap = b.groupby("customer_id").tanggal.diff().dt.days
    ret = b.loc[gap > lapsed].groupby("customer_id").tanggal.max()
    base["days_since_last_return"] = (T - ret).dt.days.reindex(base.index)
    months = (base.days_since_first / 30.44).clip(lower=cfg["clv"]["min_active_months"])
    base["purchase_rate_per_month"] = base.n_transactions / months
    base["avg_net_value"] = base.historical_value / base.n_transactions.clip(lower=1)

    # produk vs layanan (untuk kelayakan aksi NBA)
    items, prods = P["item"], P["products"]
    base["product_trx_12m"], base["service_trx_12m"] = 0.0, 0.0
    base["avg_product_value"], base["avg_service_value"] = np.nan, np.nan
    if items is not None and len(items) and prods is not None and len(prods):
        svc = set(cfg["nba"]["service_categories"])
        cat = prods.set_index("product_id")["category"]
        it = items.merge(b.loc[b.tanggal > T - pd.Timedelta(days=365), ["transaction_id", "customer_id"]],
                         on="transaction_id")
        it = it.assign(is_service=it.product_id.map(cat).isin(svc))
        per = it.groupby(["customer_id", "transaction_id", "is_service"])["line_amount"].sum().reset_index()
        for flag, n_col, v_col in ((False, "product_trx_12m", "avg_product_value"),
                                   (True, "service_trx_12m", "avg_service_value")):
            x = per.loc[per.is_service == flag].groupby("customer_id")["line_amount"].agg(["size", "mean"])
            base[n_col] = x["size"].reindex(base.index).fillna(0)
            base[v_col] = x["mean"].reindex(base.index)
            base[v_col] = base[v_col].fillna(x["mean"].median() if len(x) else 0)
    return base


def _quintile(s: pd.Series) -> pd.Series:
    r = s.rank(method="first")
    return pd.qcut(r, 5, labels=[1, 2, 3, 4, 5]).astype(int)


def rfm(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    c = cfg["rfm"]
    out = pd.DataFrame(index=df.index)
    has = df["n_transactions"].fillna(0) > 0
    new = has & (df["days_since_first"] < c["new_days"])
    no12 = has & ~new & (df["frequency_12m"].fillna(0) == 0)
    scored = has & ~new & ~no12
    out["rfm_status"] = np.select([~has, new, no12], ["NOT_SCORED_NO_TRANSACTION", "NOT_SCORED_NEW",
                                                       "NOT_SCORED_NO_TRX_12M"], "SCORED")
    s = df.loc[scored]
    if len(s) >= 5:
        R = _quintile(-s["recency"])           # recency kecil = skor tinggi
        Fq = _quintile(s["frequency_12m"])
        M = _quintile(s["monetary_12m"])
        sc = pd.DataFrame({"R": R, "F": Fq, "M": M})
        seg = pd.Series("Need Attention", index=sc.index, dtype=object)
        done = pd.Series(False, index=sc.index)
        for rule in c["segments"]:
            m = cond_mask(rule["when"], sc) & ~done
            seg[m] = rule["segment"]
            done |= m
        out = out.join(sc)
        out.loc[sc.index, "rfm_code"] = sc.R.astype(str) + "-" + sc.F.astype(str) + "-" + sc.M.astype(str)
        out.loc[sc.index, "rfm_segment"] = seg
    out["rfm_segment"] = out.get("rfm_segment", pd.Series(index=out.index, dtype=object)).fillna("Not Scored")
    return out


def lifecycle(df: pd.DataFrame, cfg: dict) -> pd.Series:
    c = cfg["lifecycle"]
    last, first, ret = df["recency"], df["days_since_first"], df["days_since_last_return"]
    stage = np.select(
        [df["n_transactions"].fillna(0) == 0, first < c["new_days"],
         (last <= c["active_days"]) & (ret <= c["active_days"]),
         last <= c["active_days"], last <= c["lapsed_days"]],
        ["NEW", "NEW", "REACTIVATED", "ACTIVE", "AT_RISK"], "LAPSED")
    return pd.Series(stage, index=df.index)


def clv(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    c = cfg["clv"]
    out = pd.DataFrame(index=df.index)
    has = df["n_transactions"].fillna(0) > 0
    churn = df.get("churn_probability")
    retention = ((1 - churn) ** c["churn_periods_per_year"]).fillna(0.0) if churn is not None else 0.0
    raw = (df["purchase_rate_per_month"] * c["horizon_months"] * df["avg_net_value"] * retention).where(has)
    cap = float(np.nanpercentile(raw.dropna(), c["cap_percentile"])) if raw.notna().any() else 0.0
    forward = raw.clip(upper=cap).round(0)
    out["clv_historical"] = df["historical_value"].where(has).round(0)
    out["clv_forward"] = forward
    out["clv_total"] = (out["clv_historical"] + forward).round(0)
    insuff = has & (df["n_transactions"] < c["min_transactions"])
    bronze = has & ~insuff & (forward < df["avg_net_value"])
    rest = has & ~insuff & ~bronze
    tier = pd.Series(np.where(~has, "NO_TRANSACTION", np.where(insuff, "INSUFFICIENT_HISTORY",
                                                                np.where(bronze, "BRONZE", ""))), index=df.index)
    if rest.any():
        q1, q2 = np.nanpercentile(forward[rest], [100 / 3, 200 / 3])
        tier[rest] = np.select([forward[rest] < q1, forward[rest] < q2], ["SILVER", "GOLD"], "PLATINUM")
        out.attrs["tier_cutoffs"] = {"SILVER_below": float(q1), "GOLD_below": float(q2), "forward_cap": cap}
    out["clv_tier"] = tier
    return out
