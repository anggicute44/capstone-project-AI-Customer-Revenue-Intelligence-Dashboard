"""Penyimpanan permanen folder admin_data di Vercel Blob (khusus versi online).

Vercel tidak punya disk permanen: file yang ditulis fungsi hilang saat instance berhenti.
Modul ini menyalin perubahan folder admin_data (data upload, model, hasil, database dashboard,
perusahaan aktif) ke Vercel Blob, lalu menariknya kembali di instance lain. Database alur kerja campaign (SQLite: daftar pelanggan
berisiko dari CRM, campaign, persetujuan, hasil) juga diletakkan di folder ini (_workflow/).

Cara kerja:
- Setiap versi file disimpan dengan nama unik:  <PREFIX>files/<path>@<id>  (tidak pernah ditimpa,
  jadi tidak ada masalah cache CDN).
- Daftar versi terbaru disimpan sebagai manifest bernama unik: <PREFIX>manifest/<waktu>-<id>.json.
  Manifest terbaru = nama terbesar.
- Sebelum request diproses: tarik manifest terbaru (dibatasi tiap beberapa detik untuk request baca),
  unduh file yang versinya berbeda.
- Setelah request tulis (POST/PUT/PATCH/DELETE ke /api/admin, /api/workflow, /api/crm, /api/governance): bandingkan isi folder dengan sebelum
  request, unggah file yang berubah, tulis manifest baru. Respons baru dikirim setelah tersimpan.

Aktif bila VTEKI_BLOB_SYNC=true dan kredensial Vercel Blob tersedia (BLOB_READ_WRITE_TOKEN atau
BLOB_STORE_ID dari store yang terhubung ke project).
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path

log = logging.getLogger("vteki.blob")

PREFIX = os.getenv("VTEKI_BLOB_PREFIX", "vteki-admin/").rstrip("/") + "/"
READ_INTERVAL = float(os.getenv("VTEKI_BLOB_READ_INTERVAL", "15"))
SKIP_TOP = {"_cache"}
STATE_NAME = ".blob_state.json"
KEEP_MANIFESTS = 3

_lock = threading.RLock()
_last_pull = 0.0
_access: str | None = os.getenv("VTEKI_BLOB_ACCESS") or None


def local_root() -> Path:
    return Path(os.environ["VTEKI_ADMIN_DATA"])


def has_credentials() -> bool:
    return bool(os.getenv("BLOB_READ_WRITE_TOKEN") or os.getenv("VERCEL_BLOB_READ_WRITE_TOKEN")
                or os.getenv("BLOB_STORE_ID"))


def enabled() -> bool:
    return os.getenv("VTEKI_BLOB_SYNC", "false").strip().lower() == "true" and has_credentials()


# ----------------------------------------------------------------------------- blob client

class _Client:
    """Pembungkus kecil SDK `vercel.blob.sync`; bisa diganti (mis. untuk uji lokal)."""

    def __init__(self):
        from vercel.blob import sync as b
        self.b = b

    def _with_access(self, fn):
        global _access
        order = [_access] if _access else ["private", "public"]
        last = None
        for acc in order:
            try:
                out = fn(acc)
                _access = acc
                return out
            except self.b.BlobAccessError as exc:      # store bertipe lain
                last = exc
        raise last  # type: ignore[misc]

    def put(self, pathname: str, data: bytes) -> None:
        self._with_access(lambda acc: self.b.put_blob(pathname, data, access=acc, allow_overwrite=True,
                                                      content_type="application/octet-stream"))

    def get(self, pathname: str) -> bytes | None:
        try:
            res = self._with_access(lambda acc: self.b.get_blob(pathname, access=acc))
        except self.b.BlobNotFoundError:
            return None
        body = res.body if hasattr(res, "body") else res
        return bytes(body.read() if hasattr(body, "read") else body)

    def list(self, prefix: str) -> list[str]:
        return [item.pathname for item in self.b.query_blobs(prefix=prefix)]

    def delete(self, pathnames: list[str]) -> None:
        if pathnames:
            self.b.delete_blob(pathnames)


_client = None


def client():
    global _client
    if _client is None:
        _client = _Client()
    return _client


def set_client(c) -> None:          # untuk pengujian
    global _client
    _client = c


# ----------------------------------------------------------------------------- local state

def _state() -> dict:
    p = local_root() / STATE_NAME
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"manifest": None, "files": {}}


def _save_state(st: dict) -> None:
    p = local_root() / STATE_NAME
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(st), encoding="utf-8")


def snapshot() -> dict[str, tuple[int, int]]:
    root = local_root()
    out: dict[str, tuple[int, int]] = {}
    if not root.exists():
        return out
    for p in root.rglob("*"):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(root).as_posix()
        top = rel.split("/", 1)[0]
        if (rel == STATE_NAME or top in SKIP_TOP or top.startswith("tmp") or "/tmp" in rel
                or rel.endswith(("-journal", "-wal", "-shm", ".blobtmp"))):
            continue
        st = p.stat()
        out[rel] = (st.st_size, st.st_mtime_ns)
    return out


def _latest_manifest_name() -> str | None:
    names = sorted(n for n in client().list(PREFIX + "manifest/") if n.endswith(".json"))
    return names[-1] if names else None


def _read_manifest(name: str | None) -> dict:
    if not name:
        return {"files": {}}
    raw = client().get(name)
    return json.loads(raw) if raw else {"files": {}}


# ----------------------------------------------------------------------------- pull / push

def pull(force: bool = False) -> bool:
    """Samakan folder lokal dengan manifest terbaru. True bila ada file yang berubah."""
    global _last_pull
    if not enabled():
        return False
    with _lock:
        now = time.monotonic()
        if not force and now - _last_pull < READ_INTERVAL:
            return False
        name = _latest_manifest_name()
        _last_pull = time.monotonic()
        st = _state()
        if name == st.get("manifest"):
            return False
        man = _read_manifest(name)
        root = local_root()
        changed = False
        files = man.get("files", {})
        for rel, meta in files.items():
            if st["files"].get(rel) == meta["blob"] and (root / rel).exists():
                continue
            data = client().get(meta["blob"])
            if data is None:
                log.warning("Blob hilang: %s", meta["blob"])
                continue
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".blobtmp")
            tmp.write_bytes(data)
            tmp.replace(dst)
            st["files"][rel] = meta["blob"]
            changed = True
        for rel in list(st["files"]):
            if rel not in files:
                (root / rel).unlink(missing_ok=True)
                st["files"].pop(rel, None)
                changed = True
        st["manifest"] = name
        st["snapshot"] = snapshot()
        _save_state(st)
        if changed:
            _clear_app_caches()
        return changed


def push(before: dict[str, tuple[int, int]]) -> int:
    """Unggah file yang berubah sejak `before`. Mengembalikan jumlah file yang diunggah/dihapus."""
    if not enabled():
        return 0
    with _lock:
        after = snapshot()
        changed = [rel for rel, sig in after.items() if before.get(rel) != sig]
        removed = [rel for rel in before if rel not in after]
        if not changed and not removed:
            return 0
        root = local_root()
        latest = _latest_manifest_name()
        man = _read_manifest(latest)
        files = man.setdefault("files", {})
        garbage: list[str] = []
        st = _state()
        for rel in changed:
            blob_name = f"{PREFIX}files/{rel}@{uuid.uuid4().hex[:12]}"
            client().put(blob_name, (root / rel).read_bytes())
            if rel in files:
                garbage.append(files[rel]["blob"])
            files[rel] = {"blob": blob_name, "size": after[rel][0]}
            st["files"][rel] = blob_name
        for rel in removed:
            meta = files.pop(rel, None)
            if meta:
                garbage.append(meta["blob"])
            st["files"].pop(rel, None)
        man["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        name = f"{PREFIX}manifest/{time.time_ns():020d}.json"      # nama makin besar = makin baru
        if latest and name <= latest:
            name = latest[:-5] + "1.json"
        client().put(name, json.dumps(man).encode("utf-8"))
        st["manifest"] = name
        st["snapshot"] = after
        _save_state(st)
        # bersih-bersih (boleh gagal): versi file lama dan manifest lama
        try:
            olds = sorted(n for n in client().list(PREFIX + "manifest/") if n.endswith(".json"))
            garbage += olds[:-KEEP_MANIFESTS]
            client().delete(garbage)
        except Exception:
            log.warning("Pembersihan Blob gagal", exc_info=True)
        return len(changed) + len(removed)


def _clear_app_caches() -> None:
    try:
        from admin_engine import dashboard_db
        dashboard_db._clear_caches()
    except Exception:
        log.warning("Gagal mengosongkan cache", exc_info=True)


# ----------------------------------------------------------------------------- ASGI middleware

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# Bagian yang datanya disimpan di folder admin_data (termasuk database alur kerja campaign).
SYNC_PREFIXES = ("/api/admin", "/api/workflow", "/api/crm", "/api/governance")


class BlobSyncMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or not enabled():
            return await self.app(scope, receive, send)
        import anyio

        path = scope.get("path", "")
        method = scope.get("method", "GET")
        admin = path.startswith(SYNC_PREFIXES)
        writes = admin and method in WRITE_METHODS
        try:
            await anyio.to_thread.run_sync(pull, admin)
        except Exception:
            log.exception("Gagal menarik data dari Vercel Blob")
        if not writes:
            return await self.app(scope, receive, send)

        before = await anyio.to_thread.run_sync(snapshot)
        held: list[dict] = []

        async def hold(message):
            held.append(message)

        await self.app(scope, receive, hold)
        try:
            await anyio.to_thread.run_sync(push, before)
        except Exception as exc:
            log.exception("Gagal menyimpan ke Vercel Blob")
            body = json.dumps({"success": False, "status": "ERROR", "data": None,
                               "message": "Proses selesai, tetapi hasilnya gagal disimpan permanen ke Vercel Blob "
                                          f"({exc.__class__.__name__}). Coba ulangi."}).encode("utf-8")
            await send({"type": "http.response.start", "status": 503,
                        "headers": [(b"content-type", b"application/json"),
                                    (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        for message in held:
            await send(message)
