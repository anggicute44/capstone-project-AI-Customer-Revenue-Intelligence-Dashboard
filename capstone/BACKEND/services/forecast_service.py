"""Revenue forecast built from its drivers (FRD: peramalan baseline perusahaan & segmen + skenario campaign).

    revenue(month k) =  existing customers' recent monthly revenue x chance they are still buying
                      + customers acquired < 3 months ago, following the newest cohorts' spending curve
                      + new customers acquired during the horizon, at the recent acquisition rate

* "Chance still buying" comes from the stored churn model (churn_model in model_artifacts):
  P(churn within 90 days) = p  ->  survival to the middle of month k = (1 - p) ** ((k - 0.5) / 3).
  The churn features are computed here in SQL with the same rules as prediksi/churn.py and
  match churn_predictions at the model's date (max difference = the 4-decimal rounding).
* Revenue at risk = what existing customers would add if none of them churned, minus the baseline.
* Campaign scenario: the top-N customers by revenue at risk get p x (1 - uplift); N and uplift are
  inputs (assumptions), not measured results.
* Accuracy: the same method is rerun at two earlier cutoffs and compared with what happened; the
  per-month error sets the forecast range. The old linear trend is backtested the same way.

Pure Python + DuckDB (the backend has no numpy/pandas).
"""

from __future__ import annotations

import json
import math
import os
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from typing import Any

from config import DATABASE_PATH
from database import query_rows

VERSION = "revenue-forecast-driver-v1"
MONTH_DAYS = 30.44
HORIZON = 3
RECENT_DAYS = 92          # customers first seen within this many days follow the cohort curve
CHURN_WINDOW_MONTHS = 3   # the churn model predicts 90 days ahead
MIN_RANGE = 0.05


def _churn_model() -> dict[str, Any]:
    row = query_rows("SELECT content_json FROM model_artifacts WHERE artifact = 'churn_model'")
    return json.loads(row[0]["content_json"]) if row else {}


def _customer_sql(model: dict[str, Any]) -> str:
    if "coef" not in model:
        # model non-linear dari menu Admin: peluang churn per tanggal potong sudah dihitung saat
        # database perusahaan dibuat (tabel churn_scores_by_cutoff), di sini cukup diambil.
        z, p_expr = "0", "NULL::DOUBLE"
    else:
        z = " + ".join(f"({coef!r}) * (({f}) - ({mean!r})) / ({scale!r})"
                       for f, mean, scale, coef in zip(model["features"], model["mean"], model["scale"], model["coef"]))
        p_expr = f"CASE WHEN recency <= 180 AND tenure_days >= 0 THEN 1 / (1 + exp(-({model['intercept']!r} + {z}))) END"
    return f"""
WITH tx AS (
    SELECT t.transaction_id, t.customer_id, t.transaction_date AS d, t.final_amount AS fa,
           r.refund_date AS rd, coalesce(r.refund_amount, 0) AS ra, r.refund_type AS rt
    FROM transactions t LEFT JOIN refunds r USING (transaction_id) WHERE t.status = 'Completed'
),
valid AS (SELECT * FROM tx WHERE d <= $1 AND NOT (rt = 'FULL' AND rd IS NOT NULL AND rd <= $1)),
agg AS (
    SELECT customer_id, min(d) AS first_d, max(d) AS last_d, count(*) AS n_all,
           count(*) FILTER (WHERE d > $1 - 365) AS frequency,
           coalesce(sum(fa - CASE WHEN rd IS NOT NULL AND rd <= $1 THEN ra ELSE 0 END)
                    FILTER (WHERE d > $1 - 365), 0) AS monetary,
           coalesce(sum(fa - CASE WHEN rd IS NOT NULL AND rd <= $1 THEN ra ELSE 0 END)
                    FILTER (WHERE d > $1 - 30), 0) AS rev30
    FROM valid GROUP BY 1
),
up AS (SELECT v.customer_id, count(DISTINCT i.item_code) AS unique_products
       FROM valid v JOIN transaction_items i USING (transaction_id) GROUP BY 1),
f AS (
    SELECT a.*, coalesce(up.unique_products, 0) AS unique_products, ($1 - a.last_d) AS recency,
           CASE WHEN a.frequency > 0 THEN a.monetary / a.frequency ELSE 0 END AS avg_order_value,
           ($1 - c.registration_date) AS tenure_days
    FROM agg a LEFT JOIN up USING (customer_id) LEFT JOIN crm_customers c USING (customer_id)
),
g AS (SELECT *, greatest(CASE WHEN n_all > 1 THEN (last_d - first_d) / (n_all - 1) ELSE tenure_days END, 1)
                AS avg_days_between_trx FROM f),
h AS (SELECT *, recency / avg_days_between_trx AS recency_to_avg_gap FROM g)
SELECT customer_id, first_d, recency, rev30, {p_expr} AS p
FROM h"""


def _customers(T: date, model: dict[str, Any]) -> list[dict[str, Any]]:
    rows_ = query_rows(_customer_sql(model), [T])
    if "coef" not in model:
        scores = {r["customer_id"]: r["p"] for r in query_rows(
            "SELECT customer_id, p FROM churn_scores_by_cutoff WHERE cutoff = ?", [T])}
        for r in rows_:
            r["p"] = scores.get(r["customer_id"])
    return rows_


def _cohort(T: date) -> tuple[list[float], float]:
    """Spend per new customer in month 0/1/2 after the first purchase (freshest complete cohorts),
    and new customers per month over the last 3 months."""
    curve = []
    for k in range(HORIZON):
        hi = round(MONTH_DAYS * (k + 1))
        v = query_rows("""
            WITH f AS (SELECT customer_id, min(transaction_date) AS fd FROM transactions
                       WHERE status = 'Completed' GROUP BY 1),
            coh AS (SELECT * FROM f WHERE fd > ?::DATE - CAST(? AS INTEGER) AND fd <= ?::DATE - CAST(? AS INTEGER))
            SELECT sum(t.final_amount) / nullif((SELECT count(*) FROM coh), 0) AS v
            FROM transactions t JOIN coh USING (customer_id)
            WHERE t.status = 'Completed' AND t.transaction_date <= ?::DATE
              AND t.transaction_date - coh.fd >= ? AND t.transaction_date - coh.fd < ?""",
                       [T, hi + 61, T, hi, T, MONTH_DAYS * k, MONTH_DAYS * (k + 1)])[0]["v"]
        curve.append(float(v or 0))
    n_new = query_rows("""
        WITH f AS (SELECT customer_id, min(transaction_date) AS fd FROM transactions
                   WHERE status = 'Completed' GROUP BY 1)
        SELECT count(*) / 3.0 AS n FROM f WHERE fd > ?::DATE - 91 AND fd <= ?::DATE""", [T, T])[0]["n"]
    return curve, float(n_new or 0)


def _survival(p: float, k: int, uplift: float = 0.0) -> float:
    return (1 - p * (1 - uplift)) ** ((k - 0.5) / CHURN_WINDOW_MONTHS)


def _project(T: date, customers: list[dict[str, Any]], curve: list[float], n_new: float,
             boosted: set[str] | None = None, uplift: float = 0.0) -> dict[str, Any]:
    months = []
    for k in range(1, HORIZON + 1):
        existing = recent = at_risk = 0.0
        for c in customers:
            if c["first_d"] > T - timedelta(days=RECENT_DAYS):
                age = int((T - c["first_d"]).days // MONTH_DAYS)
                recent += curve[min(age + k, HORIZON - 1)]
            elif c["p"] is not None:
                u = uplift if boosted and c["customer_id"] in boosted else 0.0
                existing += c["rev30"] * _survival(c["p"], k, u)
                at_risk += c["rev30"] * (1 - _survival(c["p"], k, u))
            else:
                existing += c["rev30"]
        acquisition = n_new * sum(curve[:k])
        months.append({"k": k, "existing": existing, "recent_cohorts": recent, "acquisition": acquisition,
                       "total": existing + recent + acquisition, "revenue_at_risk": at_risk})
    return {"months": months}


def _actuals(T: date) -> list[float]:
    out = []
    for k in range(HORIZON):
        a, b = T + timedelta(days=round(MONTH_DAYS * k)), T + timedelta(days=round(MONTH_DAYS * (k + 1)))
        out.append(float(query_rows("SELECT coalesce(sum(final_amount), 0) AS v FROM transactions "
                                    "WHERE status = 'Completed' AND transaction_date > ? AND transaction_date <= ?",
                                    [a, b])[0]["v"]))
    return out


def _linear(T: date) -> list[float]:
    """The previous method (least-squares trend on 30.44-day windows up to T), for comparison."""
    first = query_rows("SELECT min(transaction_date) AS d FROM transactions WHERE status = 'Completed'")[0]["d"]
    n = int((T - first).days // MONTH_DAYS)
    values = []
    for i in range(n, 0, -1):
        a, b = T - timedelta(days=round(MONTH_DAYS * i)), T - timedelta(days=round(MONTH_DAYS * (i - 1)))
        values.append(float(query_rows("SELECT coalesce(sum(final_amount), 0) AS v FROM transactions "
                                       "WHERE status = 'Completed' AND transaction_date > ? AND transaction_date <= ?",
                                       [a, b])[0]["v"]))
    xs = list(range(len(values)))
    mx, my = sum(xs) / len(xs), sum(values) / len(values)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, values)) / sum((x - mx) ** 2 for x in xs)
    return [my + slope * (len(values) - 1 + k - mx) for k in range(1, HORIZON + 1)]


@lru_cache(maxsize=4)
def _computed(_db_key: str) -> dict[str, Any]:
    model = _churn_model()
    T = query_rows("SELECT max(transaction_date) AS d FROM transactions WHERE status = 'Completed'")[0]["d"]
    customers = _customers(T, model)
    curve, n_new = _cohort(T)
    stages = {r["customer_id"]: r["lifecycle_stage"]
              for r in query_rows("SELECT customer_id, lifecycle_stage FROM lifecycle_results")} \
        if query_rows("SELECT count(*) AS n FROM information_schema.tables WHERE table_name = 'lifecycle_results'")[0]["n"] \
        else {}
    backtests = []
    for back in (2, 1):  # cutoffs 6 and 3 months before T, so the 3 months after each are known
        cut = T - timedelta(days=round(MONTH_DAYS * HORIZON * back))
        proj = _project(cut, _customers(cut, model), *_cohort(cut))
        actual = _actuals(cut)
        linear = _linear(cut)
        backtests.append({
            "cutoff": cut.isoformat(),
            "months": [{"k": m["k"], "actual": a, "forecast": m["total"], "error": (m["total"] - a) / a if a else None,
                        "linear_forecast": lf, "linear_error": (lf - a) / a if a else None}
                       for m, a, lf in zip(proj["months"], actual, linear)],
        })
    return {"T": T, "customers": customers, "curve": curve, "n_new": n_new, "stages": stages,
            "backtests": backtests, "model_version": model.get("model_version"),
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def _db_key() -> str:
    from database import current_database_path

    path = current_database_path()
    try:
        return f"{path}:{os.path.getmtime(path)}"
    except OSError:
        return str(path)


def _month_label(T: date, k: int) -> str:
    mid = T + timedelta(days=round(MONTH_DAYS * (k - 0.5)))
    return mid.strftime("%Y-%m")


def revenue_forecast(reach: int = 2000, uplift_pct: float = 10.0) -> dict[str, Any]:
    if not query_rows("SELECT count(*) AS n FROM information_schema.tables WHERE table_name = 'model_artifacts'")[0]["n"]:
        return {"success": True, "data": {"available": False,
                                          "reason": "hasil.duckdb belum memuat model_artifacts; jalankan PERBARUI_APLIKASI.bat."},
                "message": "Forecast unavailable.", "status": "PARTIAL"}
    d = _computed(_db_key())
    T, customers, curve, n_new = d["T"], d["customers"], d["curve"], d["n_new"]
    base = _project(T, customers, curve, n_new)

    # error per month ahead from the backtests -> forecast range
    errors = {k: max([abs(m["error"]) for b in d["backtests"] for m in b["months"] if m["k"] == k and m["error"] is not None]
                     + [MIN_RANGE]) for k in range(1, HORIZON + 1)}
    mape = [abs(m["error"]) for b in d["backtests"] for m in b["months"] if m["error"] is not None]
    lin = [abs(m["linear_error"]) for b in d["backtests"] for m in b["months"] if m["linear_error"] is not None]

    # campaign scenario: the customers with most revenue at risk get a lower churn probability
    uplift = max(0.0, min(uplift_pct, 50.0)) / 100
    scored = [c for c in customers if c["p"] is not None and c["first_d"] <= T - timedelta(days=RECENT_DAYS)]
    scored.sort(key=lambda c: -(c["rev30"] * (1 - _survival(c["p"], HORIZON))))
    boosted = {c["customer_id"] for c in scored[:max(0, reach)]}
    with_campaign = _project(T, customers, curve, n_new, boosted, uplift)

    # segments (existing customers by current lifecycle stage + cohorts + acquisition)
    seg: dict[str, list[float]] = {}
    for c in customers:
        if c["first_d"] > T - timedelta(days=RECENT_DAYS):
            name = "Pelanggan baru < 3 bulan"
            age = int((T - c["first_d"]).days // MONTH_DAYS)
            vals = [curve[min(age + k, HORIZON - 1)] for k in range(1, HORIZON + 1)]
        else:
            name = f"Pelanggan lama · {d['stages'].get(c['customer_id'], 'tanpa stage')}"
            vals = [c["rev30"] * (_survival(c["p"], k) if c["p"] is not None else 1) for k in range(1, HORIZON + 1)]
        acc = seg.setdefault(name, [0.0] * HORIZON)
        for i, v in enumerate(vals):
            acc[i] += v
    seg["Akuisisi selama horizon (asumsi)"] = [n_new * sum(curve[:k]) for k in range(1, HORIZON + 1)]
    segments = sorted(({"segment": k, "months": v, "total": sum(v)} for k, v in seg.items() if sum(v) > 0),
                      key=lambda s: -s["total"])

    # history + forecast series for the chart (calendar months)
    monthly = query_rows("""SELECT strftime(transaction_date, '%Y-%m') AS month, sum(final_amount) AS revenue
                            FROM transactions WHERE status = 'Completed' GROUP BY 1 ORDER BY 1""")
    series = [{"month": m["month"], "actual": float(m["revenue"]), "forecast": None, "lower": None, "upper": None,
               "with_campaign": None} for m in monthly]
    future = []
    for m, w in zip(base["months"], with_campaign["months"]):
        e = errors[m["k"]]
        row = {"month": _month_label(T, m["k"]), "actual": None, "forecast": m["total"],
               "lower": m["total"] * (1 - e), "upper": m["total"] * (1 + e), "range_pct": e,
               "with_campaign": w["total"], "campaign_delta": w["total"] - m["total"],
               "existing": m["existing"], "recent_cohorts": m["recent_cohorts"], "acquisition": m["acquisition"],
               "revenue_at_risk": m["revenue_at_risk"]}
        future.append(row)
    series += future

    last30 = query_rows("""
        WITH f AS (SELECT customer_id, min(transaction_date) AS fd FROM transactions WHERE status = 'Completed' GROUP BY 1)
        SELECT sum(t.final_amount) AS total, sum(t.final_amount) FILTER (WHERE f.fd > ?::DATE - 30) AS new_customers
        FROM transactions t JOIN f USING (customer_id)
        WHERE t.status = 'Completed' AND t.transaction_date > ?::DATE - 30 AND t.transaction_date <= ?::DATE""",
                        [T, T, T])[0]
    older = [c for c in customers if c["first_d"] <= T - timedelta(days=RECENT_DAYS)]
    active_older = [c for c in older if c["rev30"] > 0]
    weight = sum(c["rev30"] for c in active_older if c["p"] is not None) or 1
    drivers = [
        {"driver": "Pelanggan lama yang belanja 30 hari terakhir", "value": len(active_older),
         "detail": f"belanja Rp{sum(c['rev30'] for c in active_older):,.0f} dalam 30 hari"},
        {"driver": "Peluang churn 90 hari (rata-rata tertimbang revenue)",
         "value": sum(c["rev30"] * c["p"] for c in active_older if c["p"] is not None) / weight,
         "detail": f"model {d['model_version']}"},
        {"driver": "Pelanggan baru per bulan (3 bulan terakhir)", "value": n_new, "detail": "asumsi akuisisi tetap"},
        {"driver": "Belanja pelanggan baru di bulan pertama", "value": curve[0],
         "detail": f"bulan ke-2 Rp{curve[1]:,.0f}, ke-3 Rp{curve[2]:,.0f} per pelanggan"},
        {"driver": "Revenue 30 hari terakhir", "value": float(last30["total"] or 0),
         "detail": f"{(float(last30['new_customers'] or 0) / float(last30['total'] or 1)):.0%} dari pelanggan yang baru belanja pertama kali"},
    ]
    total = sum(m["total"] for m in base["months"])
    return {"success": True, "data": {
        "available": True, "version": VERSION, "generated_at": d["generated_at"], "data_end": T.isoformat(),
        "churn_model_version": d["model_version"],
        "method": "Berbasis penggerak: pelanggan lama x peluang tetap belanja (model churn) + kurva belanja kohort baru "
                  "+ akuisisi pelanggan baru",
        "assumptions": [
            "Belanja bulanan pelanggan lama = belanja 30 hari terakhir; menurun sesuai peluang churn 90 hari dari model.",
            "Pelanggan yang belanja pertama < 3 bulan lalu mengikuti kurva belanja kohort terbaru.",
            f"Akuisisi tetap {n_new:,.0f} pelanggan baru per bulan, dengan belanja seperti kohort terbaru.",
            "Pelanggan yang > 180 hari tidak belanja tidak diperhitungkan (reaktivasi tidak dimasukkan).",
            "Rentang = kesalahan terbesar metode ini pada uji mundur di bulan ke-k yang sama (min. 5%), bukan interval statistik.",
            "Data sintetis: angka ini untuk menunjukkan cara kerja, bukan janji pendapatan.",
        ],
        "series": series, "forecast": future, "next_quarter_total": total,
        "next_quarter_range": [sum(r["lower"] for r in future), sum(r["upper"] for r in future)],
        "revenue_at_risk_total": sum(m["revenue_at_risk"] for m in base["months"]),
        "scenario": {"reach": len(boosted), "uplift_pct": uplift * 100,
                     "with_campaign_total": sum(m["total"] for m in with_campaign["months"]),
                     "incremental_total": sum(m["total"] for m in with_campaign["months"]) - total,
                     "note": "Asumsi: campaign menurunkan peluang churn pelanggan sasaran sebesar uplift (relatif). "
                             "Hasil campaign yang terukur ada di Campaign Performance."},
        "segments": segments, "drivers": drivers,
        "backtests": d["backtests"],
        "backtest_mape": sum(mape) / len(mape) if mape else None,
        "linear_backtest_mape": sum(lin) / len(lin) if lin else None,
        # kept for older screens
        "holdout_mape": sum(mape) / len(mape) if mape else None,
    }, "message": "Revenue forecast (driver-based) with segments, revenue at risk and a campaign scenario.",
        "status": "OK"}
