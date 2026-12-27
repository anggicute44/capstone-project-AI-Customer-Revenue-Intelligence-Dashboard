"""Menu Admin: latih ulang (retrain) -> aktifkan -> inferensi.

Model per target (churn, purchase, upsell):
    - model BAWAAN   : .joblib hasil script di New Data/output/batch_1_training (disalin ke model_bawaan/).
                       Dipakai selama perusahaan belum punya model hasil retrain yang ACTIVE.
    - model RETRAIN  : dilatih dari data perusahaan itu sendiri (3 algoritma, split berdasarkan waktu),
                       lalu salah satunya diaktifkan admin.
Model hanya boleh dipakai bila definisi labelnya sama dengan Pengaturan Aturan yang berlaku;
kalau definisi diubah, target itu wajib dilatih ulang dulu.

Setelah skor model: RFM, lifecycle, CLV, dan NBA dihitung dengan aturan (nilai bawaan = aturan lama).
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from . import features as F
from . import nba as N
from . import rules as R
from .config import label_signature
from .store import Company, _write_json, now

TARGETS = ["churn", "purchase", "upsell"]
TARGET_LABEL = {"churn": "Churn", "purchase": "Purchase", "upsell": "Upsell"}
BAWAAN_DIR = Path(__file__).resolve().parent / "model_bawaan"
BAWAAN_LABELS = {"churn": {"churn_days": 90, "active_days": 180},
                 "purchase": {"purchase_days": 30, "active_days": 180},
                 "upsell": {"upsell_days": 90, "upsell_pct": 20, "active_days": 180}}
ALGOS = {"logistic_regression": "Logistic Regression", "lightgbm": "LightGBM", "xgboost": "XGBoost"}


# ----------------------------------------------------------------------------- model bawaan

def bawaan_info(target: str) -> dict | None:
    p = BAWAAN_DIR / f"model_{target}_info.json"
    if not p.exists():
        return None
    info = json.loads(p.read_text(encoding="utf-8"))
    act = next((m for m in info["model"] if m["status"] == "ACTIVE"), info["model"][0])
    return {"model_id": f"bawaan_{target}_{act['algoritma'].replace(' ', '_').lower()}", "task": target,
            "algorithm_label": act["algoritma"], "algorithm": _algo_key(act["algoritma"]), "status": "BASELINE",
            "file": str(BAWAAN_DIR / act["file"]), "features": info["fitur"], "labels": BAWAAN_LABELS[target],
            "trained_until": info.get("dilatih_sampai"), "valid_auc": act.get("auc_validasi"),
            "label_definition": info.get("label"), "source": "New Data/output/batch_1_training (script)",
            "all": info["model"]}


def _algo_key(label: str) -> str:
    return {v: k for k, v in ALGOS.items()}.get(label, label.replace(" ", "_").lower())


def model_for(company: Company, target: str) -> dict | None:
    """Model yang akan dipakai inferensi: hasil retrain ACTIVE, kalau tidak ada pakai bawaan."""
    act = company.active_model(target)
    if act:
        return {**act, "file": str(company.model_path(act["model_id"]))}
    return bawaan_info(target)


def model_status(company: Company) -> dict:
    cfg = company.config()
    out = {}
    for t in TARGETS:
        m = model_for(company, t)
        sig = label_signature(cfg, t)
        ok = bool(m) and all(m["labels"].get(k) == v for k, v in sig.items())
        out[t] = {"model": {k: m.get(k) for k in ("model_id", "algorithm_label", "status", "trained_until",
                                                    "valid_auc", "labels", "source")} if m else None,
                  "current_labels": sig, "matches_rules": ok,
                  "message": None if ok else "Definisi label di Pengaturan Aturan berbeda dengan model ini. "
                                              "Latih ulang target ini sebelum inferensi."}
    return out


# ----------------------------------------------------------------------------- training

def make_model(name: str, target: str):
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    if name == "logistic_regression":
        lr = LogisticRegression(max_iter=2000, class_weight="balanced") if target == "churn" \
            else LogisticRegression(max_iter=2000)
        return make_pipeline(StandardScaler(), lr)
    if name == "lightgbm":
        from lightgbm import LGBMClassifier
        return LGBMClassifier(n_estimators=300, learning_rate=0.05, verbose=-1)
    if name == "xgboost":
        from xgboost import XGBClassifier
        return XGBClassifier(n_estimators=300, learning_rate=0.05, max_depth=4)
    raise ValueError(name)


def available_algorithms() -> dict[str, str]:
    out = {"logistic_regression": ALGOS["logistic_regression"]}
    for k in ("lightgbm", "xgboost"):
        try:
            __import__(k)
            out[k] = ALGOS[k]
        except Exception:
            pass
    return out


def train(company: Company, actor: str, targets: list[str], algorithms: list[str] | None = None) -> dict:
    from sklearn.metrics import roc_auc_score
    t0 = time.time()
    tables = company.tables()
    if "customers" not in tables or "transactions" not in tables:
        raise ValueError("Upload minimal customers dan transactions dulu.")
    cfg = company.config()
    L = cfg["labels"]
    P = F.prepare(tables)
    algos = [a for a in (algorithms or list(available_algorithms())) if a in available_algorithms()]
    reg = company.registry()
    version = 1 + max([m.get("version", 0) for m in reg] or [0])
    run_id = time.strftime("run%Y%m%d-%H%M%S")
    cache: dict = {}
    results, per_target = [], {}
    for target in [t for t in TARGETS if t in targets]:
        dates = F.snapshot_dates(P, target, L)
        if len(dates) < 3:
            per_target[target] = {"skipped": True, "reason":
                                  f"Riwayat data terlalu pendek untuk target ini (butuh 6 bulan riwayat + "
                                  f"{F.horizon(target, L)} hari label + 3 snapshot). Periode data: "
                                  f"{P['start'].date()} s.d. {P['T'].date()}. Model bawaan tetap dipakai."}
            continue
        parts = []
        for T in dates:
            key = (T, target == "upsell")
            if key not in cache:
                cache[key] = F.hitung_fitur(P, T, L["active_days"], upsell_population=target == "upsell")
            f = cache[key].copy()
            f["y"] = F.hitung_label(P, T, f.index.to_series(), target, L).values
            f["snapshot"] = T
            parts.append(f)
        data = pd.concat(parts)
        fitur = F.FEATURES[target]
        T_uji, T_valid = dates[-1], dates[-2]
        latih, valid, uji = data[data.snapshot < T_valid], data[data.snapshot == T_valid], data[data.snapshot == T_uji]
        if latih.y.nunique() < 2 or valid.y.nunique() < 2 or uji.y.nunique() < 2:
            per_target[target] = {"skipped": True, "reason": "Label hanya satu kelas; data belum cukup bervariasi."}
            continue
        entries = []
        for name in algos:
            m = make_model(name, target)
            m.fit(latih[fitur], latih["y"])
            auc_v = float(roc_auc_score(valid["y"], m.predict_proba(valid[fitur])[:, 1]))
            auc_u = float(roc_auc_score(uji["y"], m.predict_proba(uji[fitur])[:, 1]))
            final = make_model(name, target)
            final.fit(data[fitur], data["y"])                      # latih ulang dengan semua snapshot
            model_id = f"{target}_{name}_v{version}"
            version += 1
            company.model_path(model_id).parent.mkdir(parents=True, exist_ok=True)
            joblib.dump(final, company.model_path(model_id))
            entries.append({"model_id": model_id, "version": version - 1, "run_id": run_id, "task": target,
                            "algorithm": name, "algorithm_label": ALGOS[name], "status": "CANDIDATE",
                            "trained_at": now(), "trained_by": actor, "features": fitur,
                            "labels": label_signature(cfg, target), "trained_until": str(P["T"].date()),
                            "snapshots": {"train": [str(d.date()) for d in dates[:-2]],
                                          "valid": str(T_valid.date()), "test": str(T_uji.date())},
                            "rows": {"train": int(len(latih)), "valid": int(len(valid)), "test": int(len(uji))},
                            "positive_rate": round(float(data.y.mean()), 4),
                            "valid_auc": round(auc_v, 4), "test_auc": round(auc_u, 4)})
        best = max(entries, key=lambda e: e["valid_auc"])
        best["recommended"] = True
        if target == "churn":
            base, rule = roc_auc_score(uji["y"], uji["recency_days"]), "hanya recency"
        elif target == "purchase":
            base, rule = roc_auc_score(uji["y"], -uji["recency_days"]), "hanya recency"
        else:
            base, rule = roc_auc_score(uji["y"], -uji["spend_trend"]), "hanya tren belanja"
        per_target[target] = {"recommended": best["model_id"], "baseline_auc": round(float(base), 4),
                              "baseline_rule": rule, "positive_rate": round(float(data.y.mean()), 4)}
        results.extend(entries)
    if results:
        reg.extend(results)
        company.save_registry(reg)
    company.audit("MODEL_RETRAINED", actor, {"run_id": run_id, "targets": per_target})
    return {"run_id": run_id, "seconds": round(time.time() - t0, 1), "targets": per_target, "models": results,
            "period": [str(P["start"].date()), str(P["T"].date())]}


def activate(company: Company, model_id: str, actor: str) -> dict:
    reg = company.registry()
    target = next((m for m in reg if m["model_id"] == model_id), None)
    if not target:
        raise KeyError(model_id)
    for m in reg:
        if m["status"] == "ACTIVE" and m["task"] == target["task"] and m["model_id"] != model_id:
            m["status"], m["retired_at"] = "RETIRED", now()
    target.update(status="ACTIVE", activated_at=now(), activated_by=actor)
    company.save_registry(reg)
    company.audit("MODEL_ACTIVATED", actor, {"model_id": model_id, "task": target["task"]})
    company.mark_stale("model aktif diganti")
    return target


def use_baseline(company: Company, target: str, actor: str) -> None:
    """Kembali ke model bawaan untuk satu target (model retrain yang aktif dijadikan RETIRED)."""
    reg = company.registry()
    for m in reg:
        if m["status"] == "ACTIVE" and m["task"] == target:
            m["status"], m["retired_at"] = "RETIRED", now()
    company.save_registry(reg)
    company.audit("MODEL_BASELINE_USED", actor, {"task": target})
    company.mark_stale("kembali ke model bawaan")


# ----------------------------------------------------------------------------- inferensi

def _contrib(model, algo: str, X: pd.DataFrame) -> np.ndarray:
    if algo == "lightgbm":
        return np.asarray(model.predict(X, pred_contrib=True))[:, :-1]
    if algo == "xgboost":
        import xgboost as xgb
        return model.get_booster().predict(xgb.DMatrix(X), pred_contribs=True)[:, :-1]
    return model[0].transform(X) * model[1].coef_[0]


def _band(p: np.ndarray, cuts: list[float], names: list[str]) -> np.ndarray:
    """Sama dengan aturan band lama: <= 0,3 LOW; <= 0,5 MEDIUM; <= 0,7 HIGH; sisanya VERY_HIGH."""
    return np.select([p <= cuts[0], p <= cuts[1], p <= cuts[2]], names[:3], names[3])


def _score(company: Company, target: str, P: dict, cfg: dict, n_reasons: int) -> tuple[pd.DataFrame, dict]:
    m = model_for(company, target)
    st = model_status(company)[target]
    if not m or not st["matches_rules"]:
        return pd.DataFrame(), {"skipped": True, "reason": st["message"] or "model tidak tersedia"}
    model = joblib.load(m["file"])
    X = F.hitung_fitur(P, P["T"], cfg["labels"]["active_days"], upsell_population=target == "upsell")
    if X.empty:
        return pd.DataFrame(), {"skipped": True, "reason": "tidak ada pelanggan yang memenuhi populasi"}
    X = X[m["features"]]
    prob = model.predict_proba(X)[:, 1]
    contrib = _contrib(model, m["algorithm"], X)
    out = pd.DataFrame(index=X.index)
    out[f"{target}_probability"] = np.round(prob, 4)
    out[f"{target}_band"] = _band(prob, cfg["bands"]["cuts"], cfg["bands"]["names"])
    if target != "churn":
        out[f"{target}_flag"] = np.where(prob >= cfg["bands"]["yes_threshold"], "YA", "TIDAK")
    reasons, codes = [], []
    for i in range(len(X)):
        order = np.argsort(-np.abs(contrib[i]))[:n_reasons]
        reasons.append([F.reason_text(m["features"][j], float(X.iat[i, j]), contrib[i, j] > 0, target) for j in order])
        codes.append([f"{m['features'][j].upper()}|{'up' if contrib[i, j] > 0 else 'down'}" for j in order])
    for r in range(n_reasons):
        col = f"{target}_reason_{r + 1}" if n_reasons > 1 else f"{target}_reason"
        out[col] = [x[r] if len(x) > r else None for x in reasons]
        out[f"{target}_reason_code_{r + 1}"] = [x[r] if len(x) > r else None for x in codes]
    if target == "churn":                       # fitur churn disimpan untuk dashboard (tabel churn_features)
        for f in m["features"]:
            out[f"cf_{f}"] = X[f].values
    info = {"model_id": m["model_id"], "algorithm": m["algorithm_label"], "status": m["status"],
            "scored": int(len(out)), "avg_probability": round(float(prob.mean()), 4),
            "window": f"{(P['T'] + pd.Timedelta(days=1)).date()} s.d. "
                      f"{(P['T'] + pd.Timedelta(days=F.horizon(target, cfg['labels']))).date()}"}
    if target == "churn":
        info["bands"] = out["churn_band"].value_counts().to_dict()
    else:
        info["yes"] = int((out[f"{target}_flag"] == "YA").sum())
    return out, info


def infer(company: Company, actor: str) -> dict:
    t0 = time.time()
    tables = company.tables()
    if "customers" not in tables or "transactions" not in tables:
        raise ValueError("Upload minimal customers dan transactions dulu.")
    st = model_status(company)
    if not st["churn"]["matches_rules"]:
        raise ValueError("Model churn tidak sesuai Pengaturan Aturan (definisi churn diubah). Latih ulang churn dulu.")
    cfg = company.config()
    P = F.prepare(tables)
    T = P["T"]
    cust = P["customer"]

    scores, info = {}, {}
    for target, n in (("churn", 3), ("purchase", 1), ("upsell", 1)):
        scores[target], info[target] = _score(company, target, P, cfg, n)

    base = R.customer_base(P, cfg)                                      # nilai historis, recency, dst.
    out = cust[[c for c in ("customer_id", "full_name", "gender", "city", "membership_tier", "marketing_consent",
                            "preferred_channel", "registration_date") if c in cust.columns]].set_index("customer_id")
    out = out.join(base, how="left")
    for target in TARGETS:
        if len(scores[target]):
            out = out.join(scores[target], how="left")
    out["churn_status"] = np.select([out.get("churn_probability", pd.Series(index=out.index)).notna(),
                                     out["n_transactions"].fillna(0) == 0],
                                    ["SCORED", "NOT_SCORED_NO_PURCHASE"], f"NOT_SCORED_INACTIVE_{cfg['labels']['active_days']}D")
    out = out.join(R.rfm(out, cfg), how="left")
    out["lifecycle"] = R.lifecycle(out, cfg)
    out = out.join(R.clv(out, cfg), how="left")
    out = out.join(N.decide(out, P, cfg), how="left")
    out["cutoff_date"] = str(T.date())
    out["rules_version"] = company.config_meta()["version"]
    out["churn_model"] = info["churn"].get("model_id")
    out = out.reset_index()

    out_dir = company.dir / "outputs"
    out_dir.mkdir(exist_ok=True)
    tmp = out_dir / "customer_scores.csv.tmp"
    out.to_csv(tmp, index=False)
    tmp.replace(out_dir / "customer_scores.csv")
    summary = {
        "at": now(), "by": actor, "cutoff": str(T.date()), "customers": int(len(out)),
        "models": info, "rules_version": company.config_meta()["version"],
        "rfm_segments": out["rfm_segment"].value_counts().to_dict(),
        "lifecycle": out["lifecycle"].value_counts().to_dict(),
        "clv_tiers": out["clv_tier"].value_counts().to_dict(),
        "nba_actions": out["nba_action"].value_counts().to_dict(),
        "total_clv": float(out["clv_total"].fillna(0).sum()),
        "seconds": round(time.time() - t0, 1), "stale": False,
    }
    _write_json(out_dir / "inference.json", summary)
    company.audit("INFERENCE_RUN", actor, {"cutoff": summary["cutoff"],
                                           "models": {k: v.get("model_id") for k, v in info.items()}})
    return summary
