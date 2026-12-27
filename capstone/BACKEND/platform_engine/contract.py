"""Kontrak data upload (format data sintetis yang dipakai proyek ini) + validasi.

Setiap file dicek: kolom wajib ada, baris dobel, nilai kosong, format tanggal & angka,
nilai kategori yang diizinkan, primary key unik, dan relasi antar tabel (foreign key).
Baris yang rusak dibuang dan dihitung per alasan, supaya laporan validasi jelas.
Kolom ringkasan yang dihitung di akhir data (total_spend, last_transaction_date, dst.)
tidak diambil, karena bisa membocorkan informasi masa depan ke model.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

CONTRACT: dict[str, dict] = {
    "customers": {
        "file": "crm_customers.csv",
        "key": ["customer_id"],
        "required": ["customer_id", "full_name", "registration_date"],
        "optional": ["birth_date", "gender", "phone", "email", "city", "membership_tier"],
        "dates": ["registration_date", "birth_date"],
    },
    "products": {
        "file": "products.csv",
        "key": ["product_id"],
        "required": ["product_id", "product_name", "category", "price"],
        "optional": ["is_active"],
        "numbers": ["price"],
    },
    "services": {
        "file": "services.csv",
        "key": ["service_id"],
        "required": ["service_id", "service_name", "category", "price"],
        "optional": ["duration_minutes", "is_active"],
        "numbers": ["price"],
    },
    "transactions": {
        "file": "transactions.csv",
        "key": ["transaction_id"],
        "required": ["transaction_id", "customer_id", "transaction_date", "final_amount", "status"],
        "optional": ["branch_id", "channel", "payment_method", "total_amount", "discount_amount"],
        "dates": ["transaction_date"],
        "numbers": ["final_amount"],
        "fk": [("customer_id", "customers", "customer_id")],
    },
    "transaction_items": {
        "file": "transaction_items.csv",
        "key": [],
        # satu transaksi boleh berisi item yang sama dua kali, jadi baris identik tidak dibuang;
        # upload ulang dicegah per transaksi (item dari transaksi yang sudah ada diabaikan)
        "group_key": "transaction_id",
        "required": ["transaction_id", "item_type", "item_code", "quantity", "unit_price", "subtotal"],
        "optional": ["item_name"],
        "numbers": ["quantity", "unit_price", "subtotal"],
        "allowed": {"item_type": {"PRODUCT", "SERVICE"}},
        "fk": [("transaction_id", "transactions", "transaction_id")],
    },
    "refunds": {
        "file": "refunds.csv",
        "key": ["refund_id"],
        "required": ["refund_id", "transaction_id", "customer_id", "refund_date", "refund_amount", "refund_type"],
        "optional": ["reason", "channel"],
        "dates": ["refund_date"],
        "numbers": ["refund_amount"],
        "allowed": {"refund_type": {"FULL", "PARTIAL"}},
        "fk": [("transaction_id", "transactions", "transaction_id"), ("customer_id", "customers", "customer_id")],
    },
    "complaints": {
        "file": "complaints.csv",
        "key": ["ticket_id"],
        "required": ["ticket_id", "customer_id", "opened_date", "status"],
        "optional": ["category", "resolved_date", "priority"],
        "dates": ["opened_date", "resolved_date"],
        "fk": [("customer_id", "customers", "customer_id")],
    },
}
TABLES = list(CONTRACT)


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
        return {"table": self.table, "file": CONTRACT[self.table]["file"], "received": self.received,
                "accepted": self.accepted, "removed": self.removed,
                "missing_columns": self.missing_columns, "error": self.error}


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

    if not spec.get("group_key"):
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
    if spec["key"]:
        dup = df.duplicated(subset=spec["key"], keep="first")
        rep.drop("primary key dobel (" + ", ".join(spec["key"]) + ")", dup.sum())
        df = df.loc[~dup]
    rep.accepted = len(df)
    return df.reset_index(drop=True), rep


def check_references(tables: dict[str, pd.DataFrame], reports: dict[str, TableReport]) -> None:
    """Buang baris yatim: foreign key yang tidak ada di tabel induk (data gabungan)."""
    for t, rep in reports.items():
        if t not in tables:
            continue
        for col, parent, pcol in CONTRACT[t].get("fk", []):
            if parent not in tables or col not in tables[t].columns:
                continue
            bad = ~tables[t][col].isin(set(tables[parent][pcol]))
            if bad.any():
                rep.drop(f"{col} tidak ada di {CONTRACT[parent]['file']}", bad.sum())
                rep.accepted -= int(bad.sum())
                tables[t] = tables[t].loc[~bad].reset_index(drop=True)
