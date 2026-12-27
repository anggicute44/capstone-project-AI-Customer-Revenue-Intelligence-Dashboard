"""Siapkan paket deploy Vercel dari aplikasi lokal (dipanggil DEPLOY_VERCEL.bat).

Mode bawaan (ONLINE): menu Admin di versi online bisa upload data, retrain, inferensi, dan
menjadikan perusahaan aktif. Karena Vercel tidak punya disk permanen, folder admin_data disimpan di
Vercel Blob (lihat BACKEND/blob_sync.py). Data perusahaan dari laptop TIDAK ikut dikemas; versi online
mulai kosong dan diisi lewat upload di menu Admin (pakai data kecil, mis. New Data/demo_vercel).
Bila Blob store belum terhubung ke project, versi online otomatis menjadi "baca saja".

Mode --readonly (cara lama): hasil proses terakhir perusahaan aktif di laptop ikut dikemas,
upload / inferensi / retrain hanya di aplikasi lokal.

Hasil: folder _vercel_deploy di samping file ini (folder .vercel di dalamnya dipertahankan).
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent            # folder capstone
OUT = ROOT / "_vercel_deploy"
ADMIN = ROOT / "BACKEND" / "admin_data"

SKIP_DIRS = {"__pycache__", "admin_data", "node_modules", "dist", ".venv", ".pytest_cache"}
SKIP_FILES = {".DS_Store"}

API_INDEX = '''"""Vercel Python entrypoint: aplikasi V-TEKI versi online (baca saja)."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("VTEKI_PUBLIC_DEMO", "true")
os.environ.setdefault("VTEKI_ENVIRONMENT", "demo")
os.environ.setdefault("VTEKI_AUTH_TOKEN_TTL_SECONDS", "3600")
os.environ.setdefault("VTEKI_READONLY_ADMIN", "true")
if os.getenv("VERCEL"):
    os.environ.setdefault("VTEKI_AUTH_COOKIE_SECURE", "true")
os.environ.setdefault("VTEKI_SKIP_TEAM_IMPORT", "true")
os.environ.setdefault("VTEKI_SKIP_CHURN_UPDATE", "true")
os.environ.setdefault("VTEKI_ADMIN_DATA", str(ROOT / "vercel_data" / "admin_data"))
# Frontend yang di-deploy dari GitHub (FRONT/vercel.json) meneruskan /api ke proyek ini; izinkan origin-nya.
os.environ.setdefault(
    "VTEKI_CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174,"
    "https://vteki-cri-capstone-staging.vercel.app,"
    "https://vteki-cri-kevin.vercel.app,"
    "https://vteki-cri-kevin-git-main-kevin-7fbf.vercel.app",
)
os.environ.setdefault("DATABASE_PATH", str(ROOT / "vercel_data" / "admin_data" / "__DB_REL__"))
sys.path.insert(0, str(ROOT / "BACKEND"))

from main import app  # noqa: E402

# Langkah startup juga dijalankan saat import, kalau platform melewati lifespan ASGI.
try:
    from auth_store import initialize_auth_store
    from config import validate_auth_configuration
    from team_data_bootstrap import seed_demo_workflow
    from workflow_store import initialize_workflow_store

    validate_auth_configuration()
    initialize_auth_store()
    initialize_workflow_store()
    seed_demo_workflow()
except Exception:  # pragma: no cover
    import logging

    logging.getLogger("vteki.vercel").exception("Startup initialisation failed")

__all__ = ["app"]
'''

API_INDEX_ONLINE = '''"""Vercel Python entrypoint: aplikasi V-TEKI versi online dengan menu Admin aktif (data di Vercel Blob)."""

import ctypes
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# LightGBM butuh libgomp.so.1; runtime Vercel belum tentu menyediakannya.
try:
    ctypes.CDLL("libgomp.so.1", mode=ctypes.RTLD_GLOBAL)
except OSError:
    _gomp = ROOT / "vercel_vendor" / "libgomp.so.1"
    if _gomp.exists():
        ctypes.CDLL(str(_gomp), mode=ctypes.RTLD_GLOBAL)

ADMIN_DATA = Path(os.getenv("VTEKI_ADMIN_DATA_TMP", "/tmp/vteki_admin_data"))
ADMIN_DATA.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("VTEKI_PUBLIC_DEMO", "true")
os.environ.setdefault("VTEKI_ENVIRONMENT", "demo")
os.environ.setdefault("VTEKI_AUTH_TOKEN_TTL_SECONDS", "3600")
if os.getenv("VERCEL"):
    os.environ.setdefault("VTEKI_AUTH_COOKIE_SECURE", "true")
os.environ.setdefault("VTEKI_SKIP_TEAM_IMPORT", "true")
os.environ.setdefault("VTEKI_SKIP_CHURN_UPDATE", "true")
os.environ["VTEKI_ADMIN_DATA"] = str(ADMIN_DATA)
os.environ.setdefault("VTEKI_BLOB_SYNC", "true")
# Database alur kerja (daftar dari CRM, campaign, persetujuan) ikut disimpan permanen lewat Blob.
os.environ.setdefault("VTEKI_WORKFLOW_DB_PATH", str(ADMIN_DATA / "_workflow" / "decision_workflow.sqlite3"))
os.environ.setdefault("VTEKI_IDENTITY_DB_PATH", str(ADMIN_DATA / "_workflow" / "customer_identity.sqlite3"))
os.environ.setdefault(
    "VTEKI_CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174,"
    "https://vteki-cri-capstone-staging.vercel.app,"
    "https://vteki-cri-kevin.vercel.app,"
    "https://vteki-cri-kevin-git-main-kevin-7fbf.vercel.app",
)
# Database cadangan (kosong, hanya struktur tabel) dipakai sampai ada perusahaan aktif.
os.environ.setdefault("DATABASE_PATH", str(ROOT / "vercel_data" / "template.duckdb"))
sys.path.insert(0, str(ROOT / "BACKEND"))

import blob_sync  # noqa: E402

# Tanpa Blob store yang terhubung, data tidak bisa disimpan permanen: jadikan baca saja.
os.environ.setdefault("VTEKI_READONLY_ADMIN", "false" if blob_sync.has_credentials() else "true")

from main import app  # noqa: E402

app.add_middleware(blob_sync.BlobSyncMiddleware)

try:
    from auth_store import initialize_auth_store
    from config import validate_auth_configuration
    from team_data_bootstrap import seed_demo_workflow
    from workflow_store import initialize_workflow_store

    validate_auth_configuration()
    initialize_auth_store()
    initialize_workflow_store()
    seed_demo_workflow()
except Exception:  # pragma: no cover
    import logging

    logging.getLogger("vteki.vercel").exception("Startup initialisation failed")

try:
    blob_sync.pull(force=True)
except Exception:  # pragma: no cover
    import logging

    logging.getLogger("vteki.vercel").exception("Gagal menarik data awal dari Vercel Blob")

__all__ = ["app"]
'''

VERCEL_JSON = {
    "$schema": "https://openapi.vercel.sh/vercel.json",
    "framework": None,
    "installCommand": "npm --prefix FRONT ci",
    "buildCommand": "npm --prefix FRONT run build",
    "outputDirectory": "FRONT/dist",
    "functions": {
        "api/index.py": {
            "includeFiles": "{BACKEND/**,vercel_data/**,vercel_vendor/**}",
            "maxDuration": 300,
            "memory": 2048,
        }
    },
    "rewrites": [
        {"source": "/api/(.*)", "destination": "/api/index"},
        {"source": "/health", "destination": "/api/index"},
        {"source": "/(.*)", "destination": "/index.html"},
    ],
}

REQUIREMENTS = """duckdb>=2.0.1,<3.0
fastapi>=0.115,<1.0
uvicorn>=0.30,<1.0
httpx>=0.27,<1.0
argon2-cffi>=23.1,<26
email-validator>=2.1,<3.0
PyJWT>=2.8,<3.0
pandas>=2.2
numpy
python-multipart>=0.0.9
joblib>=1.3
"""

REQUIREMENTS_ONLINE = REQUIREMENTS + """scikit-learn==1.9.1
lightgbm==4.7.0
xgboost-cpu==3.5.0
vercel>=0.13
"""

VERCELIGNORE = """FRONT/node_modules
FRONT/dist
**/__pycache__
*.sqlite3
.env*
"""


def copy_tree(src: Path, dst: Path) -> None:
    for item in src.iterdir():
        if item.name in SKIP_FILES or item.name.startswith("~$"):
            continue
        if item.is_dir():
            if item.name in SKIP_DIRS:
                continue
            copy_tree(item, dst / item.name)
        else:
            dst.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, dst / item.name)


def count_rows(path: Path) -> int:
    with open(path, encoding="utf-8") as fh:
        return sum(1 for _ in fh) - 1


def data_summary(company_dir: Path) -> dict:
    out: dict = {}
    data = company_dir / "data"
    for p in sorted(data.glob("*.csv")) if data.exists() else []:
        out[p.stem] = {"rows": count_rows(p)}
    tx = data / "transactions.csv"
    if tx.exists():
        try:
            import pandas as pd

            d = pd.read_csv(tx, usecols=["transaction_datetime"])["transaction_datetime"]
            d = pd.to_datetime(d, errors="coerce")
            out["period"] = [str(d.min().date()), str(d.max().date())]
        except Exception:
            pass
    return out


def clear_out() -> None:
    """Bersihkan isi lama _vercel_deploy, pertahankan .vercel (penanda proyek Vercel)."""
    OUT.mkdir(exist_ok=True)
    for item in OUT.iterdir():
        if item.name == ".vercel":
            continue
        shutil.rmtree(item) if item.is_dir() else item.unlink()


def copy_secret() -> None:
    # kunci tanda tangan token login: sama untuk semua instance, disimpan di .vercel (tidak ikut di-upload)
    secret_src = ROOT / "BACKEND" / "public_demo_secret.txt"
    keep = OUT / ".vercel" / "public_demo_secret.txt"
    if not secret_src.exists():
        if not keep.exists():
            import secrets
            keep.parent.mkdir(exist_ok=True)
            keep.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        secret_src = keep
    shutil.copy2(secret_src, OUT / "BACKEND" / "public_demo_secret.txt")


def make_template(src: Path, dst: Path) -> None:
    """Salin struktur tabel (tanpa isi) dari hasil.duckdb: dipakai sampai ada perusahaan aktif."""
    import duckdb

    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    con = duckdb.connect(str(dst))
    try:
        con.execute(f"ATTACH '{src.as_posix()}' AS src (READ_ONLY)")
        tables = [r[0] for r in con.execute(
            "SELECT table_name FROM duckdb_tables() WHERE database_name = 'src' AND schema_name = 'main'").fetchall()]
        for t in tables:
            con.execute(f'CREATE TABLE "{t}" AS SELECT * FROM src.main."{t}" LIMIT 0')
        views = con.execute("SELECT view_name, sql FROM duckdb_views() WHERE database_name = 'src' "
                            "AND schema_name = 'main' AND NOT internal").fetchall()
        con.execute("DETACH src")
        for _, sql in views:
            try:
                con.execute(sql)
            except Exception:
                pass
    finally:
        con.close()


def main_online() -> int:
    src_db = ROOT / "hasil.duckdb"
    if not src_db.exists():
        print("GAGAL: hasil.duckdb tidak ditemukan di folder aplikasi (dipakai untuk struktur tabel).")
        return 1
    clear_out()
    print("Menyalin BACKEND dan FRONT ...")
    copy_tree(ROOT / "BACKEND", OUT / "BACKEND")
    copy_tree(ROOT / "FRONT", OUT / "FRONT")
    print("Membuat database cadangan (struktur tabel saja) ...")
    make_template(src_db, OUT / "vercel_data" / "template.duckdb")
    vendor = Path(__file__).resolve().parent / "vercel_vendor"
    if vendor.exists():
        copy_tree(vendor, OUT / "vercel_vendor")
    copy_secret()
    print("Menulis konfigurasi Vercel (mode online: upload, retrain, inferensi aktif) ...")
    (OUT / "api").mkdir()
    (OUT / "api" / "index.py").write_text(API_INDEX_ONLINE, encoding="utf-8")
    (OUT / "vercel.json").write_text(json.dumps(VERCEL_JSON, indent=2), encoding="utf-8")
    (OUT / "requirements.txt").write_text(REQUIREMENTS_ONLINE, encoding="utf-8")
    (OUT / ".vercelignore").write_text(VERCELIGNORE, encoding="utf-8")
    (OUT / ".python-version").write_text("3.12\n", encoding="utf-8")
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file() and ".vercel" not in p.parts) / 1e6
    print(f"Selesai. Paket deploy: {OUT} ({size:.0f} MB)")
    print("Catatan: data perusahaan disimpan di Vercel Blob. Pastikan Blob store sudah terhubung ke project.")
    return 0


def main() -> int:
    if "--readonly" not in sys.argv[1:]:
        return main_online()
    active_file = ADMIN / "active.json"
    if not active_file.exists():
        print("GAGAL: belum ada perusahaan aktif. Buka menu Admin > Data & Model, jalankan inferensi,")
        print("lalu klik 'Jadikan perusahaan aktif'. Setelah itu jalankan file ini lagi.")
        return 1
    active = json.loads(active_file.read_text(encoding="utf-8"))
    cid = active["company_id"]
    db = Path(active["db_path"])
    if not db.is_absolute():
        db = ADMIN / db
    if not db.exists():
        print(f"GAGAL: database dashboard tidak ditemukan: {db}. Klik 'Perbarui dashboard' di menu Admin.")
        return 1
    company = ADMIN / cid

    clear_out()

    print("Menyalin BACKEND dan FRONT ...")
    copy_tree(ROOT / "BACKEND", OUT / "BACKEND")
    copy_tree(ROOT / "FRONT", OUT / "FRONT")

    print(f"Menyalin data perusahaan aktif: {active.get('company_name')} ({cid}) ...")
    dst_admin = OUT / "vercel_data" / "admin_data"
    dst_co = dst_admin / cid
    dst_co.mkdir(parents=True)
    for name in ("company.json", "config.json", "config_history.json", "registry.json", "inference.json"):
        if (company / name).exists():
            shutil.copy2(company / name, dst_co / name)
    # Versi online tidak menampilkan riwayat upload: uploads.json dikosongkan dan kejadian upload
    # dibuang dari audit log. Data lokal di laptop tidak diubah.
    (dst_co / "uploads.json").write_text("[]", encoding="utf-8")
    if (company / "audit.jsonl").exists():
        keep_lines = [ln for ln in (company / "audit.jsonl").read_text(encoding="utf-8").splitlines()
                      if ln.strip() and '"DATA_UPLOADED"' not in ln and '"DATA_REJECTED"' not in ln]
        (dst_co / "audit.jsonl").write_text("\n".join(keep_lines) + ("\n" if keep_lines else ""), encoding="utf-8")
    for sub in ("models", "outputs"):
        if (company / sub).exists():
            copy_tree(company / sub, dst_co / sub)
    for item in company.iterdir():                           # file json lain milik perusahaan
        if item.is_file() and item.suffix in {".json", ".jsonl"} and not (dst_co / item.name).exists():
            shutil.copy2(item, dst_co / item.name)
    (dst_co / "dashboard").mkdir()
    shutil.copy2(db, dst_co / "dashboard" / db.name)
    rel = f"{cid}/dashboard/{db.name}"
    latest = {**active, "db_path": rel}
    (dst_co / "dashboard" / "latest.json").write_text(json.dumps(latest, indent=2, ensure_ascii=False), encoding="utf-8")
    (dst_admin / "active.json").write_text(json.dumps(latest, indent=2, ensure_ascii=False), encoding="utf-8")
    (dst_co / "data_summary.json").write_text(json.dumps(data_summary(company), indent=2), encoding="utf-8")

    copy_secret()

    print("Menulis konfigurasi Vercel ...")
    (OUT / "api").mkdir()
    (OUT / "api" / "index.py").write_text(API_INDEX.replace("__DB_REL__", rel), encoding="utf-8")
    (OUT / "vercel.json").write_text(json.dumps(VERCEL_JSON, indent=2), encoding="utf-8")
    (OUT / "requirements.txt").write_text(REQUIREMENTS, encoding="utf-8")
    (OUT / ".vercelignore").write_text(VERCELIGNORE, encoding="utf-8")
    (OUT / ".python-version").write_text("3.12\n", encoding="utf-8")

    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file() and ".vercel" not in p.parts) / 1e6
    print(f"Selesai. Paket deploy: {OUT} ({size:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
