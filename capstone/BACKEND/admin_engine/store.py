"""Penyimpanan per perusahaan untuk menu Admin: data upload, pengaturan aturan, model, hasil.

    <root>/<company_id>/
        company.json           nama, industri, dibuat kapan
        data/<table>.csv       data gabungan semua batch upload (sudah divalidasi)
        uploads.json           riwayat upload + laporan validasi per batch
        config.json            pengaturan aturan yang berlaku + riwayat versinya (config_history.json)
        models/registry.json   model hasil retrain + status (CANDIDATE/ACTIVE/RETIRED); model bawaan = BASELINE
        models/<model_id>.joblib
        outputs/customer_360.csv  hasil inferensi terakhir
        outputs/inference.json    ringkasan inferensi terakhir
        audit.jsonl            jejak semua aksi (append-only)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

import pandas as pd

from .contract import CONTRACT, TABLES, TableReport, check_references, validate

ROOT = Path(os.environ.get("VTEKI_ADMIN_DATA", Path(__file__).resolve().parent.parent / "admin_data"))


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "company"


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(path)


def _read_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


class Company:
    def __init__(self, company_id: str):
        self.id = company_id
        self.dir = ROOT / company_id
        if not (self.dir / "company.json").exists():
            raise KeyError(f"Perusahaan tidak ditemukan: {company_id}")

    # ------------------------------------------------------------ meta
    @property
    def info(self) -> dict:
        return _read_json(self.dir / "company.json", {})

    def audit(self, action: str, actor: str, detail: dict | None = None) -> None:
        line = json.dumps({"at": now(), "action": action, "actor": actor, "detail": detail or {}},
                          ensure_ascii=False, default=str)
        with open(self.dir / "audit.jsonl", "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def audit_log(self, limit: int = 200) -> list[dict]:
        p = self.dir / "audit.jsonl"
        if not p.exists():
            return []
        lines = p.read_text(encoding="utf-8").splitlines()[-limit:]
        return [json.loads(x) for x in reversed(lines)]

    # ------------------------------------------------------------ data
    def table_path(self, table: str) -> Path:
        return self.dir / "data" / f"{table}.csv"

    def load(self, table: str) -> pd.DataFrame | None:
        p = self.table_path(table)
        if not p.exists():
            return None
        spec = CONTRACT[table]
        df = pd.read_csv(p, low_memory=False)
        for c in spec.get("dates", []):
            if c in df.columns:
                df[c] = pd.to_datetime(df[c], errors="coerce")
        return df

    def tables(self) -> dict[str, pd.DataFrame]:
        out = {}
        for t in TABLES:
            df = self.load(t)
            if df is not None:
                out[t] = df
        return out

    def data_summary(self) -> dict:
        snap = self.dir / "data_summary.json"      # paket deploy tanpa file CSV mentah
        if snap.exists() and not any(self.table_path(t).exists() for t in TABLES):
            return _read_json(snap, {})
        out = {}
        for t in TABLES:
            p = self.table_path(t)
            if p.exists():
                n = sum(1 for _ in open(p, encoding="utf-8")) - 1
                out[t] = {"rows": n}
        tx = self.load("transactions") if "transactions" in out else None
        if tx is not None and len(tx):
            out["period"] = [str(tx.transaction_datetime.min().date()), str(tx.transaction_datetime.max().date())]
        return out

    def upload(self, files: dict[str, pd.DataFrame], actor: str, label: str = "") -> dict:
        """Validasi tiap tabel, gabungkan dengan data yang sudah ada (append + dedup kunci)."""
        reports: dict[str, TableReport] = {}
        clean: dict[str, pd.DataFrame] = {}
        for t, df in files.items():
            if t not in CONTRACT:
                continue
            v, rep = validate(t, df)
            reports[t] = rep
            if v is not None:
                clean[t] = v
        merged = {t: df for t, df in self.tables().items()}
        for t, df in clean.items():
            old = merged.get(t)
            if old is not None and len(old):
                before = len(df)
                both = pd.concat([old, df], ignore_index=True)
                both = both.drop_duplicates(subset=CONTRACT[t]["key"], keep="first")
                reports[t].drop("sudah ada di upload sebelumnya", before - (len(both) - len(old)))
                reports[t].accepted = len(both) - len(old)
                merged[t] = both
            else:
                merged[t] = df
        new_only = {t: merged[t] for t in clean}
        refs = {t: merged[t] for t in merged}
        check_references(refs, reports)
        for t in clean:
            merged[t] = refs[t]
        errors = [r.error for r in reports.values() if r.error]
        if not errors:
            # tulis aman: ke folder sementara dulu, baru pindahkan
            stage = Path(tempfile.mkdtemp(dir=self.dir))
            for t in new_only:
                merged[t].to_csv(stage / f"{t}.csv", index=False)
            (self.dir / "data").mkdir(exist_ok=True)
            for t in new_only:
                (stage / f"{t}.csv").replace(self.table_path(t))
            shutil.rmtree(stage, ignore_errors=True)
        entry = {"at": now(), "by": actor, "label": label, "status": "REJECTED" if errors else "ACCEPTED",
                 "errors": errors, "tables": {t: r.as_dict() for t, r in reports.items()}}
        hist = _read_json(self.dir / "uploads.json", [])
        hist.append(entry)
        _write_json(self.dir / "uploads.json", hist)
        self.audit("DATA_UPLOADED" if not errors else "DATA_REJECTED", actor,
                   {"label": label, "tables": {t: r.accepted for t, r in reports.items()}})
        if not errors:
            self.mark_stale("data baru di-upload")
        return entry

    def uploads(self) -> list[dict]:
        return list(reversed(_read_json(self.dir / "uploads.json", [])))

    # ------------------------------------------------------------ models
    def registry(self) -> list[dict]:
        return _read_json(self.dir / "models" / "registry.json", [])

    def save_registry(self, reg: list[dict]) -> None:
        _write_json(self.dir / "models" / "registry.json", reg)

    def model_path(self, model_id: str) -> Path:
        return self.dir / "models" / f"{model_id}.joblib"

    def active_model(self, task: str) -> dict | None:
        """Model hasil retrain yang ACTIVE untuk target ini; None berarti pakai model bawaan."""
        return next((m for m in self.registry() if m["status"] == "ACTIVE" and m.get("task") == task), None)

    # ------------------------------------------------------------ pengaturan aturan
    def config(self) -> dict:
        from .config import default_config, merge
        saved = _read_json(self.dir / "config.json", None)
        base = default_config()
        return merge(base, saved["values"]) if saved else base

    def config_meta(self) -> dict:
        saved = _read_json(self.dir / "config.json", None)
        return {"version": saved["version"], "updated_at": saved["updated_at"], "updated_by": saved["updated_by"]} \
            if saved else {"version": 0, "updated_at": None, "updated_by": "nilai bawaan (aturan lama)"}

    def config_history(self) -> list[dict]:
        return list(reversed(_read_json(self.dir / "config_history.json", [])))

    def save_config(self, values: dict, actor: str, note: str = "") -> dict:
        from .config import default_config, merge, validate
        full = merge(default_config(), values)
        errors = validate(full)
        if errors:
            raise ValueError("; ".join(errors))
        old = self.config()
        meta = self.config_meta()
        entry = {"version": meta["version"] + 1, "updated_at": now(), "updated_by": actor, "note": note,
                 "values": full}
        _write_json(self.dir / "config.json", entry)
        hist = _read_json(self.dir / "config_history.json", [])
        changed = _diff(old, full)
        hist.append({k: entry[k] for k in ("version", "updated_at", "updated_by", "note")} | {"changes": changed})
        _write_json(self.dir / "config_history.json", hist)
        self.audit("RULES_UPDATED", actor, {"version": entry["version"], "changes": changed[:30]})
        self.mark_stale("pengaturan aturan diubah")
        return entry

    def reset_config(self, actor: str) -> None:
        p = self.dir / "config.json"
        if p.exists():
            p.unlink()
        self.audit("RULES_RESET", actor, {})
        self.mark_stale("pengaturan dikembalikan ke nilai bawaan")

    # ------------------------------------------------------------ outputs
    def mark_stale(self, reason: str) -> None:
        p = self.dir / "outputs" / "inference.json"
        if p.exists():
            d = _read_json(p, {})
            d["stale"] = True
            d["stale_reason"] = reason
            _write_json(p, d)

    def inference_summary(self) -> dict | None:
        return _read_json(self.dir / "outputs" / "inference.json", None)

    def results(self) -> pd.DataFrame | None:
        p = self.dir / "outputs" / "customer_scores.csv"
        return pd.read_csv(p, low_memory=False) if p.exists() else None


def _diff(old, new, prefix=""):
    out = []
    if isinstance(old, dict) and isinstance(new, dict):
        for k in sorted(set(old) | set(new)):
            out += _diff(old.get(k), new.get(k), f"{prefix}{k}.")
    elif old != new:
        out.append({"field": prefix.rstrip("."), "from": old, "to": new})
    return out


def list_companies() -> list[dict]:
    ROOT.mkdir(parents=True, exist_ok=True)
    out = []
    for d in sorted(ROOT.iterdir()):
        if (d / "company.json").exists():
            c = Company(d.name)
            info = c.info
            inf = c.inference_summary()
            out.append({**info, "data": c.data_summary(),
                        "last_inference": {k: inf.get(k) for k in ("at", "cutoff", "customers", "stale")} if inf else None})
    return out


def create_company(name: str, industry: str, actor: str) -> dict:
    ROOT.mkdir(parents=True, exist_ok=True)
    base = slugify(name)
    cid, i = base, 2
    while (ROOT / cid).exists():
        cid, i = f"{base}-{i}", i + 1
    info = {"company_id": cid, "name": name.strip(), "industry": industry.strip(), "created_at": now(),
            "created_by": actor}
    _write_json(ROOT / cid / "company.json", info)
    Company(cid).audit("COMPANY_CREATED", actor, {"name": name})
    return info
