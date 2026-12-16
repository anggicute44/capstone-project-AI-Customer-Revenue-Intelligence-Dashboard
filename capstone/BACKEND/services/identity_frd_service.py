"""CRM identity resolution on the FRD identity tables, with audited manual review.

ONE place for review decisions: `identity_manual_reviews` (append-only history,
latest decision wins). The Customers-page widget and the Identity Resolution page
both write through `record_decision`. The current state for CRM customers is
mirrored into `identity_resolutions`, which the Golden ID map (golden_ids.py),
Customer 360 and the rest of the app already read. Decisions made earlier with
the old widget are imported into the history once.


Reads the identity pipeline output that load_to_duckdb.py puts in DuckDB:
identity_resolution, source_links, source_records, golden_customers_all and
identity_review_queue_frd. DuckDB stays read-only. A CRM reviewer's decision on
a queued match is stored append-only in the workflow SQLite store (and in
audit_log); the latest decision per review gives the effective outcome:

    SAME_PERSON          -> the record joins the candidate customer's Golden ID
    DIFFERENT_PERSON     -> the record keeps / gets its own Golden ID
    NEEDS_MORE_EVIDENCE  -> stays in the queue (flagged)

Low-confidence matches are never merged automatically (FRD W-02).
"""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from typing import Any

from fastapi import HTTPException

from auth_store import AuthUser
from database import query_rows
from services.common import response
from workflow_store import audit, connection, new_id, now_iso, rows

FRD_TABLES = {"identity_resolution", "source_links", "source_records",
              "golden_customers_all", "identity_review_queue_frd", "crm_customers"}
WEIGHTS = {"phone": 0.60, "email": 0.25, "name": 0.15}
AUTO_LINK, REVIEW_FLOOR = 0.92, 0.60
DECISIONS = ("SAME_PERSON", "DIFFERENT_PERSON", "NEEDS_MORE_EVIDENCE")
FINAL_DECISIONS = ("SAME_PERSON", "DIFFERENT_PERSON")

_DDL = """
CREATE TABLE IF NOT EXISTS identity_manual_reviews (
    decision_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    review_id TEXT NOT NULL,
    decision TEXT NOT NULL,
    resulting_golden_id TEXT,
    reason TEXT NOT NULL,
    reviewer_user_id TEXT NOT NULL,
    reviewer_role TEXT NOT NULL,
    reviewer_name TEXT,
    snapshot_json TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""


# ----------------------------------------------------------------- helpers
def available() -> bool:
    present = {r["table_name"] for r in query_rows(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'")}
    return FRD_TABLES <= present


def _require() -> None:
    if not available():
        raise HTTPException(status_code=503, detail=(
            "Tabel identity FRD belum ada di hasil.duckdb. Jalankan load_to_duckdb.py dari folder data baru."))


def _norm_phone(value: Any) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    return "0" + digits[2:] if digits.startswith("62") else digits


def _norm_email(value: Any) -> str:
    return str(value or "").strip().lower()


def _clean_name(value: Any) -> str:
    text = str(value or "").lower().split(",")[0]
    words = [w for w in text.split() if not w.endswith(".")]
    return " ".join(re.sub(r"[^\w\s]", " ", " ".join(words)).split())


def compare(record: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    """Recompute the pipeline score so the reviewer sees why a pair was queued."""
    parts, total, weight = [], 0.0, 0.0
    for attr, norm in (("phone", _norm_phone), ("email", _norm_email)):
        a, b = norm(record.get(attr)), norm(candidate.get(attr))
        if a and b:
            weight += WEIGHTS[attr]
            same = a == b
            total += WEIGHTS[attr] if same else 0.0
            parts.append({"attribute": attr, "weight": WEIGHTS[attr], "match": same,
                          "similarity": 1.0 if same else 0.0})
        else:
            parts.append({"attribute": attr, "weight": WEIGHTS[attr], "match": None, "similarity": None})
    a, b = _clean_name(record.get("name")), _clean_name(candidate.get("name"))
    if a and b:
        sim = SequenceMatcher(None, a, b).ratio()
        weight += WEIGHTS["name"]
        total += WEIGHTS["name"] * sim
        parts.append({"attribute": "name", "weight": WEIGHTS["name"], "match": sim >= 0.85,
                      "similarity": round(sim, 2)})
    else:
        parts.append({"attribute": "name", "weight": WEIGHTS["name"], "match": None, "similarity": None})
    return {"attributes": parts, "score": round(total / weight, 2) if weight else 0.0}


def _mask(value: Any, show: bool) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    text = str(value)
    if show:
        return text
    if "@" in text:
        name, _, domain = text.partition("@")
        return (name[:2] + "***@" + domain) if name else "***@" + domain
    digits = re.sub(r"\D", "", text)
    return ("***" + digits[-4:]) if digits else "***"


def _decisions() -> dict[str, list[dict[str, Any]]]:
    with connection() as conn:
        conn.execute(_DDL)
        _migrate_legacy(conn)
        found = rows(conn, "SELECT * FROM identity_manual_reviews ORDER BY created_at, decision_id")
    history: dict[str, list[dict[str, Any]]] = {}
    for item in found:
        item.pop("snapshot_json", None)
        history.setdefault(item["review_id"], []).append(item)
    return history


def _queue() -> list[dict[str, Any]]:
    return query_rows("""
        SELECT q.review_id, q.source_system, q.source_record_id, q.match_score, q.match_reason,
               q.matching_attributes, q.status AS queue_status, CAST(q.created_at AS VARCHAR) AS created_at,
               q.other_name AS record_name, q.other_phone AS record_phone, q.other_email AS record_email,
               r.registered_at AS record_registered_at,
               q.candidate_customer_id, q.candidate_name, q.candidate_phone, q.candidate_email,
               coalesce(i.golden_customer_id, i.provisional_id) AS candidate_golden_id,
               i.identity_status AS candidate_identity_status,
               c.city AS candidate_city, CAST(c.registration_date AS VARCHAR) AS candidate_registered_at,
               ri.provisional_id AS record_provisional_id
        FROM identity_review_queue_frd q
        LEFT JOIN identity_resolution i ON i.customer_id = q.candidate_customer_id
        LEFT JOIN crm_customers c ON c.customer_id = q.candidate_customer_id
        LEFT JOIN source_records r ON r.source_system = q.source_system AND r.source_record_id = q.source_record_id
        LEFT JOIN identity_resolution ri ON q.source_system = 'CRM' AND ri.customer_id = q.source_record_id
        ORDER BY q.review_id""")


def _crm_golden(customer_id: str) -> str:
    """Pipeline rule: a CRM customer's Golden ID is GLD + its number."""
    return "GLD" + customer_id.replace("CUST", "")


def _outcome(item: dict[str, Any], decision: str) -> dict[tuple[str, str], str]:
    """Golden ID per record after a final decision: {(source_system, record_id): golden_id}.

    A candidate still under review holds a provisional PRV ID; a final decision
    resolves it to its real GLD ID as well.
    """
    cand = item["candidate_customer_id"]
    cand_gid = item["candidate_golden_id"] or ""
    cand_final = _crm_golden(cand) if cand_gid.startswith("PRV") or not cand_gid else cand_gid
    record = (item["source_system"], item["source_record_id"])
    if item["source_system"] == "CRM":                       # two CRM customers
        other = item["source_record_id"]
        if decision == "SAME_PERSON":
            gid = _crm_golden(min(cand, other))               # lowest CUST number, as in the pipeline
            return {("CRM", cand): gid, record: gid}
        return {("CRM", cand): cand_final, record: _crm_golden(other)}
    if decision == "SAME_PERSON":
        out = {record: cand_final}
    else:
        out = {record: "GLDM" + item["review_id"].replace("REV", "")}   # M = new identity from manual review
    if cand_gid.startswith("PRV"):
        out[("CRM", cand)] = cand_final
    return out


def _manual_map(history: dict[str, list[dict[str, Any]]],
                queue: dict[str, dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    """Effective manual Golden ID per record. The latest decision of a review wins;
    NEEDS_MORE_EVIDENCE as the latest decision re-opens the review."""
    result: dict[tuple[str, str], dict[str, Any]] = {}
    for review_id, hist in sorted(history.items()):
        item = queue.get(review_id)
        if not hist or item is None or hist[-1]["decision"] not in FINAL_DECISIONS:
            continue
        for key, gid in _outcome(item, hist[-1]["decision"]).items():
            result[key] = {"golden_customer_id": gid, "review_id": review_id,
                           "decision": hist[-1]["decision"], "item": item}
    return result


def _effective(item: dict[str, Any], history: list[dict[str, Any]]) -> dict[str, Any]:
    latest = history[-1] if history else None
    links: list[dict[str, str]] = []
    if latest and latest["decision"] in FINAL_DECISIONS:
        last = latest
        status = "MANUALLY_LINKED" if last["decision"] == "SAME_PERSON" else "MANUALLY_SEPARATED"
        golden = last["resulting_golden_id"]
        links = [{"source_system": k[0], "record_id": k[1], "golden_customer_id": v}
                 for k, v in _outcome(item, last["decision"]).items()]
    else:
        status = "NEEDS_MORE_EVIDENCE" if latest else "PENDING"
        golden = None
    return {"review_status": status, "resulting_golden_id": golden, "resulting_links": links,
            "latest_decision": latest, "history": history}


def _materialize(conn: Any, item: dict[str, Any], decision: str, *, reason: str, actor: str,
                 role: str, at: str) -> None:
    """Mirror the current decision of one review into identity_resolutions (CRM customers only)."""
    conn.execute("DELETE FROM identity_resolutions WHERE review_id = ?", (item["review_id"],))
    if decision not in FINAL_DECISIONS:
        return
    confidence = 1.0 if decision == "SAME_PERSON" else 0.0
    for (system, record_id), gid in _outcome(item, decision).items():
        if system != "CRM":
            continue
        conn.execute("INSERT OR REPLACE INTO identity_resolutions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (record_id, item["review_id"], decision, gid, confidence, reason, actor, role, at))


def _migrate_legacy(conn: Any) -> None:
    """Import decisions made with the old Customers-page widget into the single history.

    Old rows may carry a provisional PRV ID; re-mirroring applies the Golden ID rule."""
    legacy = rows(conn, """
        SELECT * FROM identity_resolutions r
        WHERE NOT EXISTS (SELECT 1 FROM identity_manual_reviews m WHERE m.review_id = r.review_id)
        ORDER BY decided_at""")
    if not legacy:
        return
    queue = {q["review_id"]: q for q in _queue()}
    for review_id in dict.fromkeys(r["review_id"] for r in legacy):
        item = queue.get(review_id)
        if item is None:
            continue
        first = next(r for r in legacy if r["review_id"] == review_id)
        resulting = _outcome(item, first["decision"]).get((item["source_system"], item["source_record_id"]))
        conn.execute("INSERT OR IGNORE INTO identity_manual_reviews VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     ("LEGACY-" + review_id, "legacy-" + review_id, review_id, first["decision"], resulting,
                      first["reason"], first["decided_by"], first["decided_role"], "Keputusan dari widget Customers",
                      json.dumps({"migrated_from": "identity_resolutions"}), first["decided_at"]))
        _materialize(conn, item, first["decision"], reason=first["reason"], actor=first["decided_by"],
                     role=first["decided_role"], at=first["decided_at"])


def sync_legacy() -> None:
    """Called once per process at the first Golden ID lookup.

    1. Import decisions made with the old Customers-page widget into the history.
    2. Re-mirror the latest decision of every review into identity_resolutions, so the
       Golden ID map always follows the single decision history."""
    if not available():
        return
    with connection() as conn:
        conn.execute(_DDL)
        _migrate_legacy(conn)
        history: dict[str, list[dict[str, Any]]] = {}
        for h in rows(conn, "SELECT * FROM identity_manual_reviews ORDER BY created_at, decision_id"):
            history.setdefault(h["review_id"], []).append(h)
        if not history:
            return
        queue = {q["review_id"]: q for q in _queue()}
        for review_id, hist in history.items():
            if review_id in queue:
                last = hist[-1]
                _materialize(conn, queue[review_id], last["decision"], reason=last["reason"],
                             actor=last["reviewer_user_id"], role=last["reviewer_role"], at=last["created_at"])


def linked_sources(golden_customer_id: str, crm_ids: list[str]) -> list[dict[str, Any]]:
    """Every source record behind a Golden ID and how it got there (automatic or via review).

    No contact details: this list feeds the shared Customer 360 page."""
    if not available():
        return [dict(r, link_type="PIPELINE", review=None) for r in query_rows("""
            SELECT source_system, source_id AS source_record_id, customer_id AS crm_customer_id,
                   NULL AS name, 'CUSTOMER_IDENTITIES' AS match_method, NULL AS match_confidence
            FROM customer_identities WHERE list_contains(?::VARCHAR[], customer_id)
            ORDER BY source_system, source_id""", [crm_ids])] if _has_table("customer_identities") else []
    queue = {q["review_id"]: q for q in _queue()}
    history = _decisions()
    manual = _manual_map(history, queue)
    found = query_rows("""
        SELECT l.source_system, l.source_record_id, l.crm_customer_id, l.match_method, l.match_confidence,
               l.matched_on, l.identity_status, coalesce(r.full_name, c.full_name) AS name
        FROM source_links l
        LEFT JOIN source_records r USING (source_system, source_record_id)
        LEFT JOIN crm_customers c ON c.customer_id = l.crm_customer_id
        WHERE l.golden_customer_id = ?
           OR (l.source_system = 'CRM' AND list_contains(?::VARCHAR[], l.source_record_id))
        ORDER BY l.source_system, l.source_record_id""", [golden_customer_id, crm_ids])
    out, seen = [], set()
    for rec in found:
        key = (rec["source_system"], rec["source_record_id"])
        m = manual.get(key)
        if m and m["golden_customer_id"] != golden_customer_id:
            continue                                   # moved elsewhere by a review
        seen.add(key)
        if m:
            out.append({**rec, "link_type": "REVIEW", "review": _review_info(m, history)})
        elif rec["identity_status"] == "LINKED":
            out.append({**rec, "link_type": "AUTOMATIC", "review": None})
    for key, m in sorted(manual.items()):
        if key in seen or m["golden_customer_id"] != golden_customer_id:
            continue
        item = m["item"]
        is_candidate = key == ("CRM", item["candidate_customer_id"])
        out.append({"source_system": key[0], "source_record_id": key[1],
                    "crm_customer_id": key[1] if key[0] == "CRM" else None,
                    "match_method": "MANUAL_REVIEW", "match_confidence": item["match_score"],
                    "matched_on": item["matching_attributes"], "identity_status": "LINKED",
                    "name": item["candidate_name"] if is_candidate else item["record_name"],
                    "link_type": "REVIEW", "review": _review_info(m, history)})
    order = {"CRM": 0, "POS": 1, "APP": 2, "ECOM": 3}
    return sorted(out, key=lambda r: (order.get(r["source_system"], 9), r["source_record_id"]))


def _review_info(m: dict[str, Any], history: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    last = history.get(m["review_id"], [{}])[-1]
    return {"review_id": m["review_id"], "decision": m["decision"], "decided_at": last.get("created_at"),
            "reviewer": last.get("reviewer_name") or last.get("reviewer_role"), "reason": last.get("reason")}


def current_links_for_golden(golden_customer_id: str) -> list[str]:
    """Every CRM customer ID currently linked to a Golden ID (pipeline + review decisions)."""
    from golden_ids import _manual

    manual = _manual()
    ids = [r["crm_customer_id"] for r in query_rows(
        "SELECT crm_customer_id FROM golden_customer_map WHERE golden_customer_id = ?", [golden_customer_id])
        if r["crm_customer_id"] not in manual] if _has_table("golden_customer_map") else []
    ids += [c for c, d in manual.items() if d["golden_customer_id"] == golden_customer_id]
    return sorted(dict.fromkeys(ids))


def _has_table(name: str) -> bool:
    return bool(query_rows("SELECT 1 FROM information_schema.tables WHERE table_schema = 'main' AND table_name = ?",
                           [name]))


# ----------------------------------------------------------------- read
def get_overview(*, status: str | None, source_system: str | None, search: str | None,
                 limit: int, offset: int, show_contact: bool) -> dict[str, Any]:
    _require()
    summary = query_rows("""
        SELECT
            (SELECT count(*) FROM crm_customers) AS crm_customers,
            (SELECT count(*) FROM source_records) AS source_records,
            (SELECT count(*) FROM golden_customers_all) AS golden_profiles,
            (SELECT count(*) FROM golden_customers_all WHERE identity_status = 'RESOLVED') AS golden_resolved,
            (SELECT count(*) FROM golden_customers_all WHERE identity_status = 'NEW') AS golden_new,
            (SELECT count(*) FROM golden_customers_all WHERE identity_status = 'REVIEW_NEEDED') AS golden_provisional,
            (SELECT count(*) FROM source_links WHERE identity_status = 'LINKED' AND source_system <> 'CRM') AS auto_linked_records,
            (SELECT count(*) FROM (SELECT golden_customer_id FROM identity_resolution
                                   WHERE golden_customer_id IS NOT NULL
                                   GROUP BY 1 HAVING count(*) > 1)) AS merged_crm_groups
    """)[0]
    links = query_rows("""
        SELECT source_system, identity_status, match_method, count(*) AS records,
               round(avg(match_confidence), 3) AS avg_confidence
        FROM source_links GROUP BY ALL ORDER BY source_system, records DESC""")
    history = _decisions()
    items = []
    for item in _queue():
        item.update(_effective(item, history.get(item["review_id"], [])))
        items.append(item)
    counts = {"total": len(items)}
    for key in ("PENDING", "NEEDS_MORE_EVIDENCE", "MANUALLY_LINKED", "MANUALLY_SEPARATED"):
        counts[key] = sum(1 for i in items if i["review_status"] == key)
    counts["decided"] = counts["MANUALLY_LINKED"] + counts["MANUALLY_SEPARATED"]
    by_system = {}
    for i in items:
        by_system[i["source_system"]] = by_system.get(i["source_system"], 0) + 1

    selected = items
    if status == "OPEN":
        selected = [i for i in selected if i["review_status"] in ("PENDING", "NEEDS_MORE_EVIDENCE")]
    elif status == "DECIDED":
        selected = [i for i in selected if i["review_status"] in ("MANUALLY_LINKED", "MANUALLY_SEPARATED")]
    if source_system:
        selected = [i for i in selected if i["source_system"] == source_system]
    if search and search.strip():
        needle = search.strip().lower()
        selected = [i for i in selected if any(needle in str(i.get(k) or "").lower() for k in (
            "review_id", "source_record_id", "candidate_customer_id", "candidate_golden_id",
            "record_name", "candidate_name"))]
    # Reviews between two CRM customers first: they hold provisional IDs in every module.
    selected.sort(key=lambda i: (i["source_system"] != "CRM", i["review_id"]))
    page = selected[offset: offset + limit]
    for item in page:
        item["comparison"] = compare(
            {"phone": item["record_phone"], "email": item["record_email"], "name": item["record_name"]},
            {"phone": item["candidate_phone"], "email": item["candidate_email"], "name": item["candidate_name"]})
        for key in ("record_phone", "record_email", "candidate_phone", "candidate_email"):
            item[key] = _mask(item[key], show_contact)
    return response({
        "available": True,
        "rule": {"weights": WEIGHTS, "auto_link_threshold": AUTO_LINK, "review_threshold": REVIEW_FLOOR,
                 "normalization": ["HP: hanya angka, awalan 62 → 0",
                                   "Email: huruf kecil, tanpa spasi",
                                   "Nama: huruf kecil, tanpa gelar dan tanda baca; dibandingkan dengan kemiripan teks"],
                 "blocking": "Hanya record yang berbagi HP atau email yang dibandingkan."},
        "summary": summary,
        "links": links,
        "queue_counts": counts,
        "queue_by_system": by_system,
        "frd_manual_review_done": counts["decided"] >= 1,
        "contact_masked": not show_contact,
        "items": page,
        "total": len(selected),
        "limit": limit,
        "offset": offset,
    }, f"{counts['PENDING'] + counts['NEEDS_MORE_EVIDENCE']} match(es) waiting for CRM review; "
       f"{counts['decided']} decided manually.")


def get_golden_profile(identifier: str, *, show_contact: bool) -> dict[str, Any]:
    """Golden profile with every linked record, by GLD/GLDN/GLDM/PRV ID, CUST ID or source record ID.

    Manual review decisions override the pipeline link of the records they cover."""
    _require()
    key = identifier.strip()
    queue = {q["review_id"]: q for q in _queue()}
    manual = _manual_map(_decisions(), queue)
    by_record = {rec_id: m for (_, rec_id), m in manual.items()}
    if key in by_record:
        gid = by_record[key]["golden_customer_id"]
    elif any(m["golden_customer_id"] == key for m in manual.values()):
        gid = key
    else:
        found = query_rows("""
            SELECT coalesce(golden_customer_id, provisional_id) AS gid FROM identity_resolution WHERE customer_id = ?
            UNION ALL SELECT golden_customer_id FROM source_links WHERE source_record_id = ? AND golden_customer_id IS NOT NULL
            UNION ALL SELECT golden_customer_id FROM golden_customers_all WHERE golden_customer_id = ?""", [key, key, key])
        gid = next((f["gid"] for f in found if f["gid"]), None)
    if gid is None:
        raise HTTPException(status_code=404, detail="Golden ID / customer / record tidak ditemukan.")
    # A provisional ID resolved by review points to its final Golden ID.
    for m in manual.values():
        if gid.startswith("PRV") and m["item"]["candidate_golden_id"] == gid:
            gid = _outcome(m["item"], m["decision"]).get(("CRM", m["item"]["candidate_customer_id"]), gid)

    linked = query_rows("""
        SELECT l.source_system, l.source_record_id, l.crm_customer_id, l.match_method, l.match_confidence,
               l.matched_on, l.identity_status,
               coalesce(r.full_name, c.full_name) AS name, coalesce(r.phone, c.phone) AS phone,
               coalesce(r.email, c.email) AS email
        FROM source_links l
        LEFT JOIN source_records r USING (source_system, source_record_id)
        LEFT JOIN crm_customers c ON c.customer_id = l.crm_customer_id
        WHERE l.golden_customer_id = ? ORDER BY l.source_system, l.source_record_id""", [gid])
    linked = [dict(r, link_origin="PIPELINE") for r in linked
              if (r["source_system"], r["source_record_id"]) not in manual]
    for (system, rec_id), m in sorted(manual.items()):
        if m["golden_customer_id"] != gid:
            continue
        item = m["item"]
        is_candidate = system == "CRM" and rec_id == item["candidate_customer_id"]
        linked.append({
            "source_system": system, "source_record_id": rec_id,
            "crm_customer_id": rec_id if system == "CRM" else None,
            "match_method": "MANUAL_REVIEW", "match_confidence": item["match_score"],
            "matched_on": item["matching_attributes"], "identity_status": "LINKED",
            "name": item["candidate_name"] if is_candidate else item["record_name"],
            "phone": item["candidate_phone"] if is_candidate else item["record_phone"],
            "email": item["candidate_email"] if is_candidate else item["record_email"],
            "link_origin": f"{m['review_id']} · {m['decision']}"})
    for rec in linked:
        rec["phone"], rec["email"] = _mask(rec["phone"], show_contact), _mask(rec["email"], show_contact)
    profile = query_rows("SELECT golden_customer_id, identity_status, full_name, city, registration_date, "
                         "total_transactions, total_spend, membership_tier, source_systems "
                         "FROM golden_customers_all WHERE golden_customer_id = ?", [gid])
    record = profile[0] if profile else {"golden_customer_id": gid,
                                         "identity_status": "RESOLVED_MANUAL",
                                         "full_name": linked[0]["name"] if linked else None}
    reviews = sorted({m["review_id"] for m in manual.values() if m["golden_customer_id"] == gid})
    return response({"golden_customer_id": gid, "profile": record, "linked_records": linked,
                     "manual_reviews": reviews},
                    f"{len(linked)} record(s) linked to {gid}.")


# ----------------------------------------------------------------- write
def record_decision(review_id: str, payload: dict[str, Any], *, user: AuthUser) -> dict[str, Any]:
    _require()
    decision = payload["decision"]
    if decision not in DECISIONS:
        raise HTTPException(status_code=422, detail="Unknown decision.")
    reason = payload["reason"].strip()
    item = next((q for q in _queue() if q["review_id"] == review_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Review not found.")
    from golden_ids import get_golden_customer_id_map

    involved = [c for c in (item["candidate_customer_id"],
                            item["source_record_id"] if item["source_system"] == "CRM" else None) if c]
    goldens_before = set(get_golden_customer_id_map(involved).values())
    with connection() as conn:
        conn.execute(_DDL)
        _migrate_legacy(conn)
        replay = conn.execute("SELECT * FROM identity_manual_reviews WHERE request_id = ?",
                              (payload["request_id"],)).fetchone()
        if replay is not None:
            found = dict(replay)
            found.pop("snapshot_json", None)
            return response({**found, "replayed": True}, "Replayed.")
        outcome = _outcome(item, decision) if decision in FINAL_DECISIONS else {}
        resulting = outcome.get((item["source_system"], item["source_record_id"]))
        decision_id = new_id()
        snapshot = {k: item[k] for k in ("source_system", "source_record_id", "candidate_customer_id",
                                         "candidate_golden_id", "match_score", "match_reason",
                                         "matching_attributes")}
        at = now_iso()
        conn.execute("INSERT INTO identity_manual_reviews VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (decision_id, payload["request_id"], review_id, decision, resulting, reason,
                      user.user_id, user.role, payload.get("reviewer_name"), json.dumps(snapshot), at))
        _materialize(conn, item, decision, reason=reason, actor=user.user_id, role=user.role, at=at)
        audit(conn, entity_type="identity_manual_review", entity_id=review_id, action=decision,
              actor_user_id=user.user_id, actor_role=user.role,
              detail={**snapshot, "resulting_golden_id": resulting, "reason": reason,
                      "resulting_links": {f"{k[0]}:{k[1]}": v for k, v in outcome.items()},
                      "reviewer_name": payload.get("reviewer_name")})
    # The Golden IDs this decision touched get their churn/CLV/propensity/RFM/lifecycle/NBA
    # recomputed from the combined history with the stored models (no retraining).
    rescored: list[dict[str, Any]] = []
    try:
        from services import rescore_service

        touched = goldens_before | set(get_golden_customer_id_map(involved).values())
        rescored = rescore_service.rescore_after_decision({g for g in touched if g}, actor=user.user_id,
                                                          role=user.role, review_id=review_id)
    except Exception:  # the decision is saved; a failed rescore can be repeated with the button
        import logging

        logging.getLogger("vteki.rescore").exception("Rescore after identity decision failed")
    text = {"SAME_PERSON": f"Orang yang sama: record ditautkan ke {resulting}.",
            "DIFFERENT_PERSON": f"Orang berbeda: record mendapat Golden ID sendiri {resulting}.",
            "NEEDS_MORE_EVIDENCE": "Kembali ke antrean, ditandai perlu bukti tambahan."}[decision]
    return response({"decision_id": decision_id, "review_id": review_id, "decision": decision,
                     "resulting_golden_id": resulting,
                     "resulting_links": [{"source_system": k[0], "record_id": k[1], "golden_customer_id": v}
                                         for k, v in outcome.items()],
                     "rescored": rescored,
                     "replayed": False}, text)
