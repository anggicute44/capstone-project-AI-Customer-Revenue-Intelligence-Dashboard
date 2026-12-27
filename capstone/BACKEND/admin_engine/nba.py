"""Next Best Action dengan aturan lama (nba_rules_v1), memakai skor model baru.

Urutan pemeriksaan per pelanggan (aturan lama, disesuaikan dengan data upload):
    1. CONSENT     tanpa consent marketing -> NO_ACTION (CONSENT_BLOCKED)                 [dikunci]
    2. EXCLUSION   keluhan prioritas HIGH yang belum selesai -> COMPLAINT_RESOLUTION       [dikunci]
    3. SUITABILITY / ELIGIBILITY per aksi di katalog (mis. churn HIGH + pelanggan bernilai tinggi)
    4. CHANNEL     kanal preferensi pelanggan bila diizinkan aksi, kalau tidak kanal pertama yang diizinkan
    5. NILAI HARAPAN (EV) = peluang x kontribusi pendapatan x bobot aksi − biaya insentif
                   biaya insentif = insentif x peluang x bobot (hanya terjadi bila pelanggan merespons)
    6. EV < ambang minimum -> gugur. Pilih EV tertinggi; selisih < epsilon -> insentif terkecil.
Batas frekuensi kontak (14 hari) dari aturan lama tidak dipakai karena data upload tidak memuat
riwayat kontak.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

REASON_TEXT = {
    "CONSENT_BLOCKED": "tidak ada consent marketing",
    "OPEN_SEVERE_COMPLAINT": "ada keluhan prioritas tinggi yang belum selesai",
    "BELOW_MIN_EV": "nilai harapan semua kandidat di bawah ambang minimum",
    "ALL_CANDIDATES_BLOCKED": "tidak ada aksi yang sesuai/layak untuk pelanggan ini",
}


def cond_mask(cond: dict, df: pd.DataFrame) -> pd.Series:
    """Versi tervektorisasi dari eval_condition aturan lama (all / any / field-op-value)."""
    if cond.get("always"):
        return pd.Series(True, index=df.index)
    if "all" in cond:
        m = pd.Series(True, index=df.index)
        for c in cond["all"]:
            m &= cond_mask(c, df)
        return m
    if "any" in cond:
        m = pd.Series(False, index=df.index)
        for c in cond["any"]:
            m |= cond_mask(c, df)
        return m
    col = df[cond["field"]] if cond["field"] in df.columns else pd.Series(np.nan, index=df.index)
    op, v = cond["op"], cond.get("value")
    if op == "not_null":
        return col.notna()
    if op == "in":
        return col.isin(v)
    if op == "==":
        return col == v
    num = pd.to_numeric(col, errors="coerce")
    return {">=": num >= v, "<=": num <= v, ">": num > v, "<": num < v}[op].fillna(False)


def decide(df: pd.DataFrame, P: dict, cfg: dict) -> pd.DataFrame:
    n = cfg["nba"]
    T = P["T"]
    d = pd.DataFrame(index=df.index)
    d["lifecycle_stage"] = df["lifecycle"]
    d["churn_score"] = df.get("churn_probability")
    d["churn_band"] = df.get("churn_band")
    d["purchase_band"] = df.get("purchase_band")
    d["retail_band"] = d["svc_band"] = d["purchase_band"]          # nama lama -> model purchase baru
    d["upsell_band"] = df.get("upsell_band")
    d["product_trx_12m"] = df["product_trx_12m"]
    d["service_trx_12m"] = df["service_trx_12m"]
    d["avg_net_value"] = df["avg_net_value"]
    cut = np.nanpercentile(df["monetary_12m"].dropna(), n["high_value_percentile"]) if df["monetary_12m"].notna().any() else np.inf
    d["high_value"] = df["monetary_12m"] >= cut

    consent = df.get("marketing_consent", pd.Series(True, index=df.index)).astype(str).str.lower().isin(["true", "1", "yes"])
    comp = P["complaint"]
    severe = pd.Series(False, index=df.index)
    if comp is not None and len(comp):
        k = comp.loc[(comp.opened_at <= T) & (comp.closed_at.isna() | (comp.closed_at > T))]
        severe = df.index.to_series().isin(set(k.loc[k.severity.astype(str).str.upper() == "HIGH", "customer_id"]))

    revenue_90d = (df["purchase_rate_per_month"] * 3 * df["avg_net_value"]).fillna(0)
    rate = n["reactivation_rate"]
    rec = df["recency"]
    react_p = np.select([rec.between(181, 270), rec.between(271, 365), rec > 365],
                        [rate.get("181-270 hari", 0), rate.get("271-365 hari", 0), rate.get(">365 hari", 0)], 0)
    pref = df.get("preferred_channel", pd.Series("", index=df.index)).astype(str).str.upper()

    cand = []
    for a in [x for x in n["catalog"] if x.get("active", True)]:
        rule = a.get("rule", {})
        ok = pd.Series(True, index=df.index)
        if rule.get("suitability"):
            ok &= cond_mask(rule["suitability"], d)
        if rule.get("eligibility"):
            ok &= cond_mask(rule["eligibility"], d)
        src = a["propensity"]
        if src == "churn":
            p, rev = d["churn_score"], revenue_90d
        elif src == "purchase":
            p = df.get("purchase_probability", pd.Series(np.nan, index=df.index))
            rev = df["avg_service_value"] if a["action_id"] == "BRANCH_APPOINTMENT_SUGGESTION" else df["avg_product_value"]
        elif src == "upsell":
            p = df.get("upsell_probability", pd.Series(np.nan, index=df.index))
            rev = revenue_90d * cfg["labels"]["upsell_pct"] / 100.0      # tambahan belanja yang diharapkan
        else:
            p, rev = pd.Series(react_p, index=df.index), df["avg_net_value"]
        ok &= p.notna()
        p, rev = p.fillna(0), rev.fillna(0)
        band_max = min(n["incentive_bands"].get(a["incentive_band"], 0), n["global_max_incentive"])
        incentive = np.minimum(a["incentive_pct"] * df["avg_net_value"].fillna(0), band_max).round(-3)
        cost = incentive * p * a["action_weight"]
        ev = p * rev * a["action_weight"] - cost
        allowed = [c.upper() for c in a["allowed_channels"]]
        channel = np.where(pref.isin(allowed), pref, allowed[0] if allowed else "")
        cand.append(pd.DataFrame({"customer_id": df.index, "action_id": a["action_id"], "eligible": ok.values,
                                  "ev": ev.round(0).values, "incentive": incentive.values,
                                  "propensity": p.round(4).values, "channel": channel}))
    c = pd.concat(cand, ignore_index=True)
    c["above"] = c.eligible & (c.ev >= n["min_ev_threshold"])
    surv = c.loc[c.above].copy()
    surv["bucket"] = surv.ev // n["epsilon"]
    surv = surv.sort_values(["customer_id", "bucket", "incentive", "ev"], ascending=[True, False, True, False])
    surv["rank"] = surv.groupby("customer_id").cumcount() + 1
    top = surv.loc[surv["rank"] == 1].set_index("customer_id")
    second = surv.loc[surv["rank"] == 2].set_index("customer_id")
    any_elig = c.groupby("customer_id").eligible.any()

    out = pd.DataFrame(index=df.index)
    out["nba_action"] = top.action_id.reindex(df.index)
    out["nba_channel"] = top.channel.reindex(df.index)
    out["nba_expected_value"] = top.ev.reindex(df.index)
    out["nba_incentive"] = top.incentive.reindex(df.index)
    out["nba_propensity"] = top.propensity.reindex(df.index)
    out["nba_second_action"] = second.action_id.reindex(df.index)
    code = np.where(out.nba_action.notna(), "SELECTED",
                    np.where(any_elig.reindex(df.index).fillna(False), "BELOW_MIN_EV", "ALL_CANDIDATES_BLOCKED"))
    code = np.where(severe, "OPEN_SEVERE_COMPLAINT", code)
    code = np.where(~consent, "CONSENT_BLOCKED", code)                 # paling awal, dikunci
    out["nba_reason_code"] = code
    out.loc[code == "OPEN_SEVERE_COMPLAINT", "nba_action"] = "COMPLAINT_RESOLUTION"
    blocked = np.isin(code, ["CONSENT_BLOCKED", "BELOW_MIN_EV", "ALL_CANDIDATES_BLOCKED"])
    out.loc[blocked, "nba_action"] = "NO_ACTION"
    out.loc[np.isin(code, ["CONSENT_BLOCKED", "OPEN_SEVERE_COMPLAINT", "BELOW_MIN_EV", "ALL_CANDIDATES_BLOCKED"]),
            ["nba_channel", "nba_expected_value", "nba_incentive", "nba_propensity", "nba_second_action"]] = np.nan
    out.loc[code == "OPEN_SEVERE_COMPLAINT", "nba_channel"] = "CUSTOMER SERVICE"
    rp = lambda v: "Rp " + f"{v:,.0f}".replace(",", ".")
    out["nba_reason"] = [
        REASON_TEXT.get(cd) if cd != "SELECTED" else
        f"EV tertinggi {rp(ev)} (peluang {pr:.0%}, insentif {rp(inc) if inc else 'tidak ada'})"
        for cd, ev, pr, inc in zip(code, out.nba_expected_value.fillna(0), out.nba_propensity.fillna(0),
                                   out.nba_incentive.fillna(0))]
    return out
