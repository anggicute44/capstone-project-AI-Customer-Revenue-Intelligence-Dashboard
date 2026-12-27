"""Pengaturan aturan per perusahaan.

Nilai bawaan = aturan lama (default_rules/*.json, hasil pipeline prediksi lama):
RFM kuintil + segmen lama, lifecycle lama, CLV clv_formula_v1, NBA nba_rules_v1.
Admin boleh mengubahnya per perusahaan. Setiap perubahan disimpan sebagai versi baru.

Yang DIKUNCI (tidak bisa diubah): tanpa consent marketing -> NO_ACTION,
keluhan berat yang masih terbuka -> COMPLAINT_RESOLUTION (bukan aksi komersial).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

RULES_DIR = Path(__file__).resolve().parent / "default_rules"

# definisi label: mengubah salah satunya berarti model target itu harus dilatih ulang
LABEL_KEYS = {
    "churn": ["churn_days", "active_days"],
    "purchase": ["purchase_days", "active_days"],
    "upsell": ["upsell_days", "upsell_pct", "active_days"],
}


def _load(name: str) -> dict:
    return json.loads((RULES_DIR / f"{name}.json").read_text(encoding="utf-8"))


def default_config() -> dict:
    rfm, life, clv, nba = _load("rfm_rules"), _load("lifecycle_rules"), _load("clv_rules"), _load("nba_rules")
    return {
        "labels": {"churn_days": 90, "active_days": 180, "purchase_days": 30,
                   "upsell_days": 90, "upsell_pct": 20},
        "bands": {"cuts": [0.3, 0.5, 0.7], "names": ["LOW", "MEDIUM", "HIGH", "VERY_HIGH"],
                  "yes_threshold": 0.5},
        "rfm": {"window_days": rfm["window_days"], "new_days": rfm["new_days"],
                "method": "kuintil dihitung ulang dari data perusahaan (rfm_quintile_v1)",
                "segments": rfm["segments"], "segment_meaning": rfm.get("segment_meaning", {})},
        "lifecycle": {"new_days": life["new_days"], "active_days": life["active_days"],
                      "lapsed_days": life["lapsed_days"]},
        "clv": {"horizon_months": clv["horizon_months"], "min_active_months": clv["min_active_months"],
                "min_transactions": clv["min_transactions"],
                "churn_periods_per_year": clv["churn_periods_per_year"],
                "cap_percentile": clv["cap_percentile"],
                "tier_rule": clv["tier_rule"]},
        "nba": {"min_ev_threshold": nba["min_ev_threshold"], "epsilon": nba["epsilon"],
                "high_value_percentile": nba["high_value"]["percentile"],
                "incentive_bands": nba["incentive_bands"], "global_max_incentive": nba["global_max_incentive"],
                "reactivation_rate": nba["reactivation_base_rate"]["rate"],
                "service_categories": ["Facial Treatment", "Spa & Massage", "Hair Treatment", "Nail Care",
                                       "Servis & Garansi"],
                "catalog": _nba_catalog(nba)},
    }


def _nba_catalog(nba: dict) -> list[dict]:
    """Katalog aksi lama + aturan kelayakannya. Upsell ditambahkan karena sekarang ada model upsell."""
    rules = nba.get("action_rules", {})
    out = []
    for a in nba["catalog"]:
        if a["action_weight"] <= 0 or a["propensity_source"] == "-":
            continue   # aksi tanpa model peluang (bobot 0) tidak pernah terpilih di aturan lama
        src = {"churn_score": "churn", "retail_purchase_score": "purchase",
               "service_booking_score": "purchase", "reactivation_base_rate": "reactivation"}[a["propensity_source"]]
        out.append({"action_id": a["action_id"], "category": a["category"], "description": a["description"],
                    "allowed_channels": a["allowed_channels"], "incentive_band": a["incentive_band"],
                    "incentive_pct": a["incentive_pct"], "action_weight": a["action_weight"],
                    "propensity": src, "active": True, "rule": rules.get(a["action_id"], {})})
    out.append({"action_id": "UPSELL_PREMIUM_OFFER", "category": "GROWTH",
                "description": "Tawaran produk premium / paket untuk pelanggan yang belanjanya diprediksi naik",
                "allowed_channels": ["EMAIL", "WHATSAPP", "PUSH"], "incentive_band": "RENDAH",
                "incentive_pct": 0.05, "action_weight": 1.0, "propensity": "upsell", "active": True,
                "rule": {"eligibility": {"field": "upsell_band", "op": "in", "value": ["MEDIUM", "HIGH", "VERY_HIGH"]}},
                "note": "Tambahan baru: memakai model upsell"})
    return out


def merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (patch or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def validate(cfg: dict) -> list[str]:
    err = []
    L = cfg["labels"]
    for k, lo, hi in (("churn_days", 7, 730), ("active_days", 30, 1095), ("purchase_days", 7, 365),
                      ("upsell_days", 30, 365), ("upsell_pct", 1, 500)):
        v = L.get(k)
        if not isinstance(v, (int, float)) or not lo <= v <= hi:
            err.append(f"{k} harus angka {lo}–{hi}")
    cuts = cfg["bands"]["cuts"]
    if len(cuts) != 3 or not all(0 < c < 1 for c in cuts) or sorted(cuts) != list(cuts):
        err.append("batas band harus 3 angka naik antara 0 dan 1")
    if not 0 < cfg["bands"]["yes_threshold"] < 1:
        err.append("batas YA harus antara 0 dan 1")
    lc = cfg["lifecycle"]
    if not lc["new_days"] > 0 or not lc["active_days"] < lc["lapsed_days"]:
        err.append("lifecycle: hari aktif harus lebih kecil dari hari lapsed")
    if cfg["clv"]["min_transactions"] < 1:
        err.append("CLV: minimal transaksi >= 1")
    return err


def label_signature(cfg: dict, target: str) -> dict:
    return {k: cfg["labels"][k] for k in LABEL_KEYS[target]}
