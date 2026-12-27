"""Rekomendasi produk per pelanggan (aturan, bukan model) — dipakai daftar Customers dan Customer 360.

Satu pelanggan mendapat satu produk, disesuaikan dengan aksi NBA-nya:
  - NBA "UPSELL_PREMIUM_OFFER"  -> UPSELL: produk kategori sama dengan harga lebih tinggi
                                   (selisih harga terkecil) dari produk favoritnya, yang belum pernah dibeli.
  - NBA "REPLENISH_REMINDER"    -> BELI_ULANG: produk yang paling sering ia beli.
  - aksi lain                   -> CROSS_SELL: produk yang paling sering dibeli bersama produk miliknya
                                   (confidence A->B dari transaksi Completed, min. 5 transaksi bersama),
                                   yang belum pernah ia beli; bila tidak ada -> UPSELL; bila tidak ada -> BELI_ULANG.
Hanya produk aktif (products.is_active) yang direkomendasikan. Pelanggan yang belum pernah membeli
produk tidak mendapat rekomendasi.
"""

RECO_TABLE = "customer_recommendations"

RECO_SQL = """
WITH done AS (
    SELECT t.transaction_id, t.customer_id, i.item_code AS pid
    FROM transactions t JOIN transaction_items i USING (transaction_id)
    WHERE t.status = 'Completed' AND upper(i.item_type) = 'PRODUCT'
),
prod AS (SELECT product_id, product_name, category, price FROM products WHERE coalesce(is_active, TRUE)),
own AS (SELECT customer_id, pid, count(DISTINCT transaction_id) AS n FROM done GROUP BY 1, 2),
fav AS (
    SELECT own.customer_id, own.pid FROM own JOIN prod ON prod.product_id = own.pid
    QUALIFY row_number() OVER (PARTITION BY own.customer_id ORDER BY own.n DESC, own.pid) = 1
),
tp AS (SELECT DISTINCT transaction_id, pid FROM done),
cnt AS (SELECT pid, count(*) AS n FROM tp GROUP BY 1),
pairs AS (
    SELECT a.pid AS a, b.pid AS b, count(*) AS n
    FROM tp a JOIN tp b ON a.transaction_id = b.transaction_id AND a.pid <> b.pid
    GROUP BY 1, 2 HAVING count(*) >= 5
),
conf AS (
    SELECT pairs.a, pairs.b, pairs.n / cnt.n::DOUBLE AS conf
    FROM pairs JOIN cnt ON cnt.pid = pairs.a JOIN prod ON prod.product_id = pairs.b
    QUALIFY row_number() OVER (PARTITION BY pairs.a ORDER BY pairs.n / cnt.n::DOUBLE DESC, pairs.b) <= 5
),
xsell AS (
    SELECT o.customer_id, c.b AS pid, c.a AS basis
    FROM own o JOIN conf c ON c.a = o.pid
    LEFT JOIN own x ON x.customer_id = o.customer_id AND x.pid = c.b
    WHERE x.pid IS NULL
    QUALIFY row_number() OVER (PARTITION BY o.customer_id ORDER BY c.conf * o.n DESC, c.b) = 1
),
up AS (
    SELECT f.customer_id, p2.product_id AS pid, f.pid AS basis
    FROM fav f JOIN prod p1 ON p1.product_id = f.pid
    JOIN prod p2 ON p2.category = p1.category AND p2.price > p1.price
    LEFT JOIN own x ON x.customer_id = f.customer_id AND x.pid = p2.product_id
    WHERE x.pid IS NULL
    QUALIFY row_number() OVER (PARTITION BY f.customer_id ORDER BY p2.price - p1.price, p2.product_id) = 1
),
nba AS (SELECT customer_id, any_value(selected_action_id) AS act FROM nba_decisions GROUP BY 1),
pick AS (
    SELECT f.customer_id,
           CASE WHEN nba.act = 'UPSELL_PREMIUM_OFFER' AND up.pid IS NOT NULL THEN 'UPSELL'
                WHEN nba.act = 'REPLENISH_REMINDER' THEN 'BELI_ULANG'
                WHEN xsell.pid IS NOT NULL THEN 'CROSS_SELL'
                WHEN up.pid IS NOT NULL THEN 'UPSELL'
                ELSE 'BELI_ULANG' END AS reco_type,
           f.pid AS fav_pid, xsell.pid AS x_pid, xsell.basis AS x_basis, up.pid AS u_pid, up.basis AS u_basis
    FROM fav f
    LEFT JOIN xsell USING (customer_id) LEFT JOIN up USING (customer_id) LEFT JOIN nba USING (customer_id)
)
SELECT pick.customer_id, pick.reco_type,
       rp.product_id AS recommended_product_id, rp.product_name AS recommended_product,
       rp.category AS recommended_category, bp.product_name AS reco_basis_product,
       fp.product_name AS favorite_product
FROM pick
JOIN prod rp ON rp.product_id = CASE pick.reco_type WHEN 'UPSELL' THEN pick.u_pid
                                                   WHEN 'CROSS_SELL' THEN pick.x_pid ELSE pick.fav_pid END
JOIN prod bp ON bp.product_id = CASE pick.reco_type WHEN 'UPSELL' THEN pick.u_basis
                                                   WHEN 'CROSS_SELL' THEN pick.x_basis ELSE pick.fav_pid END
JOIN prod fp ON fp.product_id = pick.fav_pid
"""


def reco_source() -> str:
    """Nama tabel/sumber untuk JOIN: tabel di database perusahaan, atau cache parquet untuk data contoh
    (data contoh read-only, jadi hasilnya dihitung sekali lalu disimpan di folder admin_data/_cache)."""
    import os
    from pathlib import Path
    from database import current_database_path, query_rows, read_only_connection

    if query_rows("SELECT count(*) AS n FROM information_schema.tables WHERE table_name = ?", [RECO_TABLE])[0]["n"]:
        return RECO_TABLE
    db = current_database_path()
    root = Path(os.getenv("VTEKI_ADMIN_DATA") or Path(__file__).resolve().parents[1] / "admin_data") / "_cache"
    cache = root / f"reco_{db.stem}_{int(db.stat().st_mtime)}.parquet"
    if not cache.exists():
        root.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".tmp")
        target = tmp.as_posix().replace("'", "''")
        with read_only_connection() as con:   # DuckDB menulis parquet sendiri (tanpa pyarrow)
            con.execute(f"COPY ({RECO_SQL}) TO '{target}' (FORMAT PARQUET)")
        tmp.replace(cache)
    return "read_parquet('" + cache.as_posix().replace("'", "''") + "')"
