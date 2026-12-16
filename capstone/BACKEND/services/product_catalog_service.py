"""Product & service catalogue management: add items, activate / deactivate and
keep stock levels. The synthetic catalogue in DuckDB is read-only, so new items,
status changes and stock movements live in the SQLite workflow store and are
merged on read. Every change is audited."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from fastapi import HTTPException

from auth_store import AuthUser
from database import query_rows
from workflow_store import audit, connection, new_id, now_iso, rows

LOW_STOCK = 10


@lru_cache(maxsize=1)
def _sold() -> dict[str, dict[str, Any]]:
    return {r["item_code"]: r for r in query_rows("""
        SELECT i.item_code, sum(i.quantity) AS units_sold, sum(i.subtotal) AS revenue,
               max(t.transaction_date) AS last_sold
        FROM transaction_items i JOIN transactions t USING (transaction_id)
        WHERE t.status = 'Completed' GROUP BY 1""")}


def _stock() -> dict[str, dict[str, Any]]:
    with connection() as conn:
        last = rows(conn, """
            SELECT item_id, stock_after, created_at FROM (
                SELECT *, row_number() OVER (PARTITION BY item_id ORDER BY created_at DESC, rowid DESC) rn
                FROM stock_movements) WHERE rn = 1""")
    return {r["item_id"]: r for r in last}


def _status_overrides() -> dict[str, int]:
    with connection() as conn:
        found = rows(conn, """
            SELECT item_id, is_active FROM (
                SELECT *, row_number() OVER (PARTITION BY item_id ORDER BY created_at DESC, rowid DESC) rn
                FROM product_status_changes) WHERE rn = 1""")
    return {r["item_id"]: r["is_active"] for r in found}


def catalog(*, search: str | None, item_type: str | None) -> dict[str, Any]:
    base = query_rows("""
        SELECT product_id AS item_id, 'PRODUCT' AS item_type, product_name AS name, category, price, is_active,
               NULL AS duration_minutes FROM products
        UNION ALL
        SELECT service_id, 'SERVICE', service_name, category, price, is_active, duration_minutes FROM services""")
    with connection() as conn:
        extra = rows(conn, "SELECT * FROM product_catalog_extra ORDER BY created_at")
    for e in extra:
        base.append({"item_id": e["item_id"], "item_type": e["item_type"], "name": e["name"],
                     "category": e["category"], "price": e["price"], "is_active": bool(e["is_active"]),
                     "duration_minutes": None, "added_in_platform": True, "created_at": e["created_at"]})
    sold = _sold()
    stock, status = _stock(), _status_overrides()
    items = []
    for b in base:
        if b["item_id"] in status:
            b["is_active"] = bool(status[b["item_id"]])
        s = sold.get(b["item_id"], {})
        st = stock.get(b["item_id"])
        b.update({"units_sold": int(s.get("units_sold") or 0), "revenue": float(s.get("revenue") or 0),
                  "last_sold": s["last_sold"].isoformat() if s.get("last_sold") else None,
                  "stock": st["stock_after"] if st else None,
                  "stock_updated_at": st["created_at"] if st else None})
        b["stock_status"] = ("NOT_TRACKED" if b["item_type"] == "SERVICE" else
                             "NOT_RECORDED" if b["stock"] is None else
                             "OUT_OF_STOCK" if b["stock"] <= 0 else
                             "LOW" if b["stock"] <= LOW_STOCK else "OK")
        b["recommendable"] = bool(b["is_active"]) and b["stock_status"] not in ("OUT_OF_STOCK",)
        items.append(b)
    if search:
        s = search.casefold()
        items = [i for i in items if s in i["name"].casefold() or s in i["item_id"].casefold()
                 or s in (i["category"] or "").casefold()]
    if item_type:
        items = [i for i in items if i["item_type"] == item_type]
    summary = {
        "items": len(items), "active": sum(1 for i in items if i["is_active"]),
        "out_of_stock": sum(1 for i in items if i["stock_status"] == "OUT_OF_STOCK"),
        "low_stock": sum(1 for i in items if i["stock_status"] == "LOW"),
        "stock_not_recorded": sum(1 for i in items if i["stock_status"] == "NOT_RECORDED"),
    }
    return {"success": True, "data": {"items": items, "summary": summary,
                                      "rule": ("Produk nonaktif atau stok habis tidak boleh direkomendasikan atau "
                                               "dipakai dalam fact package kampanye. Data sintetis tidak berisi stok "
                                               "awal, jadi stok dicatat lewat platform.")},
            "message": "Catalogue with sales history and stock.", "status": "OK"}


def add_item(payload: dict[str, Any], *, user: AuthUser) -> dict[str, Any]:
    prefix = "PR" if payload["item_type"] == "PRODUCT" else "SV"
    with connection() as conn:
        n = conn.execute("SELECT count(*) FROM product_catalog_extra WHERE item_type = ?",
                         (payload["item_type"],)).fetchone()[0]
    item_id = f"{prefix}N{n + 1:03d}"
    existing = query_rows("SELECT 1 FROM products WHERE lower(product_name) = lower(?) "
                          "UNION ALL SELECT 1 FROM services WHERE lower(service_name) = lower(?)",
                          [payload["name"], payload["name"]])
    if existing:
        raise HTTPException(status_code=409, detail="An item with this name already exists.")
    now = now_iso()
    with connection() as conn:
        conn.execute("INSERT INTO product_catalog_extra VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (item_id, payload["item_type"], payload["name"], payload["category"], int(payload["price"]),
                      1 if payload.get("is_active", True) else 0, user.user_id, user.role, now))
        if payload["item_type"] == "PRODUCT" and payload.get("initial_stock") is not None:
            conn.execute("INSERT INTO stock_movements VALUES (?, ?, ?, 'SET', ?, ?, ?, ?, ?, ?)",
                         ("STK-" + new_id()[:12].upper(), "init-" + item_id, item_id, int(payload["initial_stock"]),
                          int(payload["initial_stock"]), "Stok awal", user.user_id, user.role, now))
        audit(conn, entity_type="product", entity_id=item_id, action="PRODUCT_ADDED",
              actor_user_id=user.user_id, actor_role=user.role, detail=payload)
    return {"success": True, "data": {"item_id": item_id, **payload}, "message": f"{item_id} added.", "status": "OK"}


def _known(item_id: str) -> dict[str, Any]:
    found = [i for i in catalog(search=None, item_type=None)["data"]["items"] if i["item_id"] == item_id]
    if not found:
        raise HTTPException(status_code=404, detail="Item not found.")
    return found[0]


def move_stock(item_id: str, payload: dict[str, Any], *, user: AuthUser) -> dict[str, Any]:
    item = _known(item_id)
    if item["item_type"] != "PRODUCT":
        raise HTTPException(status_code=422, detail="Stock is tracked for products only.")
    with connection() as conn:
        replay = rows(conn, "SELECT * FROM stock_movements WHERE request_id = ?", [payload["request_id"]])
        if replay:
            return {"success": True, "data": replay[0], "message": "Replayed.", "status": "OK"}
    current = item["stock"]
    kind, qty = payload["movement_type"], int(payload["quantity"])
    if kind == "SET":
        after = qty
    else:
        if current is None:
            raise HTTPException(status_code=409, detail="Set the opening stock first (movement SET).")
        after = current + qty if kind == "IN" else current - qty
    if after < 0:
        raise HTTPException(status_code=409, detail=f"Stock cannot go below zero (now {current}).")
    with connection() as conn:
        conn.execute("INSERT INTO stock_movements VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     ("STK-" + new_id()[:12].upper(), payload["request_id"], item_id, kind, qty, after,
                      payload["reason"], user.user_id, user.role, now_iso()))
        audit(conn, entity_type="product", entity_id=item_id, action="STOCK_" + kind,
              actor_user_id=user.user_id, actor_role=user.role,
              detail={"quantity": qty, "before": current, "after": after, "reason": payload["reason"]})
    return {"success": True, "data": {"item_id": item_id, "stock_before": current, "stock_after": after},
            "message": f"Stock {item_id}: {current} -> {after}.", "status": "OK"}


def set_status(item_id: str, is_active: bool, reason: str, *, user: AuthUser) -> dict[str, Any]:
    _known(item_id)
    with connection() as conn:
        conn.execute("INSERT INTO product_status_changes VALUES (?, ?, ?, ?, ?, ?)",
                     (item_id, 1 if is_active else 0, reason, user.user_id, user.role, now_iso()))
        audit(conn, entity_type="product", entity_id=item_id,
              action="PRODUCT_ACTIVATED" if is_active else "PRODUCT_DEACTIVATED",
              actor_user_id=user.user_id, actor_role=user.role, detail={"reason": reason})
    return {"success": True, "data": {"item_id": item_id, "is_active": is_active},
            "message": "Status updated.", "status": "OK"}


def item_history(item_id: str) -> dict[str, Any]:
    item = _known(item_id)
    monthly = query_rows("""
        SELECT date_trunc('month', t.transaction_date)::DATE AS month, sum(i.quantity) AS units, sum(i.subtotal) AS revenue,
               count(DISTINCT t.customer_id) AS buyers
        FROM transaction_items i JOIN transactions t USING (transaction_id)
        WHERE i.item_code = ? AND t.status = 'Completed' GROUP BY 1 ORDER BY 1""", [item_id])
    with connection() as conn:
        movements = rows(conn, "SELECT * FROM stock_movements WHERE item_id = ? ORDER BY created_at DESC", [item_id])
        changes = rows(conn, "SELECT * FROM product_status_changes WHERE item_id = ? ORDER BY created_at DESC", [item_id])
    return {"success": True, "data": {"item": item,
                                      "monthly_sales": [{**m, "month": m["month"].isoformat()} for m in monthly],
                                      "stock_movements": movements, "status_changes": changes},
            "message": "Sales history, stock movements and status changes.", "status": "OK"}


ELIGIBILITY_RULE = {
    "version": "product-eligibility-v1",
    "conditions": [
        "Item aktif di katalog (status diatur tim Product)",
        "Stok tidak habis (produk); layanan tidak memakai stok",
        "Kategori item pernah dibeli pelanggan (transaksi selesai)",
        "Item yang sama belum dibeli pelanggan dalam 90 hari terakhir",
    ],
    "used_in": [
        "Customer 360 · kartu Product Eligibility (3 item teratas per pelanggan)",
        "Retention Journey · pilihan Penawaran campaign (hanya item aktif & tersedia)",
        "Persetujuan dan peluncuran campaign diblokir bila item penawaran dinonaktifkan atau habis",
    ],
    "recent_days": 90,
}


def eligibility_summary() -> dict[str, Any]:
    """The eligibility rule in force and how many customers each category reaches under it."""
    items = catalog(search=None, item_type=None)["data"]["items"]
    per_category: dict[str, dict[str, Any]] = {}
    for i in items:
        c = per_category.setdefault(i["category"], {"category": i["category"], "item_type": i["item_type"],
                                                     "items": 0, "offerable": 0, "inactive": 0, "out_of_stock": 0})
        c["items"] += 1
        c["offerable"] += int(i["recommendable"])
        c["inactive"] += int(not i["is_active"])
        c["out_of_stock"] += int(i["stock_status"] == "OUT_OF_STOCK")
    reach = query_rows("""
        WITH items AS (
            SELECT unnest(?::VARCHAR[]) AS item_id, unnest(?::VARCHAR[]) AS category, unnest(?::BOOLEAN[]) AS ok
        ),
        data_end AS (SELECT max(transaction_date) AS d FROM transactions),
        bought AS (
            SELECT t.customer_id, i.item_code, max(t.transaction_date) AS last_date
            FROM transactions t JOIN transaction_items i USING (transaction_id)
            WHERE t.status = 'Completed' GROUP BY 1, 2
        ),
        customer_category AS (
            SELECT DISTINCT b.customer_id, it.category FROM bought b JOIN items it ON it.item_id = b.item_code
        ),
        eligible AS (
            SELECT cc.customer_id, cc.category,
                   count(*) FILTER (WHERE it.ok AND (b.last_date IS NULL
                                    OR b.last_date <= (SELECT d FROM data_end) - CAST(? AS INTEGER))) AS offerable_items
            FROM customer_category cc
            JOIN items it ON it.category = cc.category
            LEFT JOIN bought b ON b.customer_id = cc.customer_id AND b.item_code = it.item_id
            GROUP BY 1, 2
        )
        SELECT category, count(*) AS buyers, count(*) FILTER (WHERE offerable_items > 0) AS eligible_customers,
               (SELECT count(DISTINCT customer_id) FROM eligible WHERE offerable_items > 0) AS customers_with_any,
               (SELECT count(DISTINCT customer_id) FROM bought) AS customers_with_purchases
        FROM eligible GROUP BY 1""",
        [[i["item_id"] for i in items], [i["category"] for i in items], [bool(i["recommendable"]) for i in items],
         ELIGIBILITY_RULE["recent_days"]])
    by_cat = {r["category"]: r for r in reach}
    rows_out = []
    for c in sorted(per_category.values(), key=lambda c: (c["item_type"], c["category"])):
        r = by_cat.get(c["category"], {})
        rows_out.append({**c, "buyers": int(r.get("buyers") or 0),
                         "eligible_customers": int(r.get("eligible_customers") or 0)})
    any_row = reach[0] if reach else {}
    return {"success": True, "data": {
        "rule": ELIGIBILITY_RULE, "categories": rows_out,
        "customers_with_purchases": int(any_row.get("customers_with_purchases") or 0),
        "customers_with_offerable_item": int(any_row.get("customers_with_any") or 0),
        "items": len(items), "offerable_items": sum(int(i["recommendable"]) for i in items)},
        "message": "Aturan eligibility produk yang berlaku dan jangkauannya.", "status": "OK"}
