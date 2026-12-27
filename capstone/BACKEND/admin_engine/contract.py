"""Kontrak data upload: kolom wajib per tabel + validasi.

Asumsi (sesuai arahan pembimbing): data datang dari sistem sumber yang sudah rapi,
customer_id unik sebagai primary key. Identity resolution bukan ranah platform analitik.
Validasi di sini hanya memastikan file memenuhi kontrak dan membuang baris yang rusak,
dengan laporan jumlah per alasan.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

CONTRACT: dict[str, dict] = {
    "customers": {
        "key": ["customer_id"],
        "required": ["customer_id", "full_name", "registration_date"],
        "optional": ["gender", "birth_date", "city", "phone", "email", "membership_tier",
                     "marketing_consent", "preferred_channel"],
        "dates": ["registration_date", "birth_date"],
    },
    "products": {
        "key": ["product_id"],
        "required": ["product_id", "product_name", "category", "unit_price"],
        "optional": ["is_active"],
        "numbers": ["unit_price"],
    },
    "transactions": {
        "key": ["transaction_id"],
        "required": ["transaction_id", "customer_id", "transaction_datetime", "transaction_type",
                     "amount", "status"],
        "optional": ["reference_transaction_id", "channel", "branch"],
        "dates": ["transaction_datetime"],
        "numbers": ["amount"],
        "allowed": {"transaction_type": {"PURCHASE", "REFUND"},
                    "status": {"COMPLETED", "CANCELLED"}},
    },
    "transaction_items": {
        "key": ["transaction_id", "line_no"],
        "required": ["transaction_id", "line_no", "product_id", "quantity", "unit_price", "line_amount"],
        "optional": ["discount_pct"],
        "numbers": ["quantity", "unit_price", "line_amount"],
    },
    "complaints": {
        "key": ["complaint_id"],
        "required": ["complaint_id", "customer_id", "opened_at", "severity", "status"],
        "optional": ["category", "closed_at"],
        "dates": ["opened_at", "closed_at"],
    },
}
TABLES = list(CONTRACT)
REQUIRED_FOR_TRAINING = ["customers", "transactions"]


@dataclass
class TableReport:
    table: str
    received: int = 0
    accepted: int = 0
    removed: dict[str, int] = field(default_factory=dict)
    missing_columns: list[str] = field(default_factory=list)
    error: str | None = None

    def drop(self, reason: str, n: int) -> None:
        if n:
            self.removed[reason] = self.removed.get(reason, 0) + int(n)

    def as_dict(self) -> dict:
        return {"table": self.table, "received": self.received, "accepted": self.accepted,
                "removed": self.removed, "missing_columns": self.missing_columns, "error": self.error}


def validate(table: str, df: pd.DataFrame) -> tuple[pd.DataFrame | None, TableReport]:
    spec = CONTRACT[table]
    rep = TableReport(table, received=len(df))
    df = df.rename(columns=lambda c: str(c).strip().lower())
    rep.missing_columns = [c for c in spec["required"] if c not in df.columns]
    if rep.missing_columns:
        rep.error = "Kolom wajib tidak ada: " + ", ".join(rep.missing_columns)
        return None, rep
    keep = [c for c in spec["required"] + spec.get("optional", []) if c in df.columns]
    df = df[keep].copy()

    # baris identik persis (ekspor ganda)
    before = len(df)
    df = df.drop_duplicates()
    rep.drop("baris dobel identik", before - len(df))

    for c in spec["required"]:
        bad = df[c].isna() | (df[c].astype(str).str.strip() == "")
        rep.drop(f"{c} kosong", bad.sum())
        df = df.loc[~bad]
    for c in spec.get("dates", []):
        if c in df.columns:
            parsed = pd.to_datetime(df[c], errors="coerce")
            bad = parsed.isna() & df[c].notna() & (df[c].astype(str).str.strip() != "")
            if c in spec["required"]:
                bad |= parsed.isna()
            rep.drop(f"format tanggal {c} tidak valid", bad.sum())
            df = df.loc[~bad]
            df[c] = parsed.loc[df.index]
    for c in spec.get("numbers", []):
        num = pd.to_numeric(df[c], errors="coerce")
        bad = num.isna() | (num < 0)
        rep.drop(f"{c} bukan angka atau negatif", bad.sum())
        df = df.loc[~bad]
        df[c] = num.loc[df.index]
    for c, allowed in spec.get("allowed", {}).items():
        df[c] = df[c].astype(str).str.strip().str.upper()
        bad = ~df[c].isin(allowed)
        rep.drop(f"{c} di luar {sorted(allowed)}", bad.sum())
        df = df.loc[~bad]
    key = spec["key"]
    dup = df.duplicated(subset=key, keep="first")
    rep.drop("primary key dobel (" + ", ".join(key) + ")", dup.sum())
    df = df.loc[~dup]
    rep.accepted = len(df)
    return df.reset_index(drop=True), rep


def check_references(tables: dict[str, pd.DataFrame], reports: dict[str, TableReport]) -> None:
    """Buang baris yatim (FK tidak ada di tabel induk) setelah semua tabel divalidasi."""
    cust = set(tables["customers"].customer_id) if "customers" in tables else None
    if cust is not None:
        for t in ("transactions", "complaints"):
            if t in tables and t in reports:
                bad = ~tables[t].customer_id.isin(cust)
                reports[t].drop("customer_id tidak ada di customers", bad.sum())
                tables[t] = tables[t].loc[~bad].reset_index(drop=True)
                reports[t].accepted -= int(bad.sum())
    if "transaction_items" in tables and "transactions" in tables and "transaction_items" in reports:
        bad = ~tables["transaction_items"].transaction_id.isin(set(tables["transactions"].transaction_id))
        reports["transaction_items"].drop("transaction_id tidak ada di transactions", bad.sum())
        tables["transaction_items"] = tables["transaction_items"].loc[~bad].reset_index(drop=True)
        reports["transaction_items"].accepted -= int(bad.sum())
