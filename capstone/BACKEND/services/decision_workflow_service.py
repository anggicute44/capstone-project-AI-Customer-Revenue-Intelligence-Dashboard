"""Closed-loop decision workflow: NBA approval -> execution -> outcome,
campaign approval, and treatment-vs-control measurement.

The system records decisions and executions; it does not send messages to
customers. "Executed" means an operator confirmed the action was carried out
through the recorded channel, after the contact policy allowed it.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
from typing import Any

from fastapi import HTTPException

from auth_store import AuthUser
from database import query_rows
import workflow_store as store
from workflow_store import audit, connection, new_id, now_iso, rows

COMMERCIAL_ACTIONS = ("CROSS_SELL", "UPSELL", "RETENTION_OUTREACH")
ACTIONABLE = (*COMMERCIAL_ACTIONS, "COMPLAINT_RESOLUTION")
CONSENT_FIELDS = {
    "Email": "consent_email",
    "WhatsApp": "consent_whatsapp",
    "SMS": "consent_sms",
    "Push Notification": "consent_push",
}
FREQUENCY_CAP = 2            # rule.docx: max 2 commercial contacts per 14 days
FREQUENCY_WINDOW_DAYS = 14
QUIET_START_HOUR = 20        # rule.docx: quiet hours from 20:00
QUIET_END_HOUR = 8
WIB = timezone(timedelta(hours=7))
MAX_BATCH = 500
# NBA retention call (nba_rules.json): high-value customers get a personal call from
# Sales / RM instead of the campaign message. The policy treats this channel as a
# service task (no marketing consent needed), but the complaint check, frequency cap
# and quiet hours still apply because the action stays commercial.
RM_CHANNEL = "Relationship-Manager Task"
RM_ACTION = "RETENTION_CALL_OFFER"
RM_STATUSES = ("OPEN", "NO_ANSWER", "CONTACTED")
RM_RESULTS = ("INTERESTED", "NOT_INTERESTED", "COMPLAINT", "DO_NOT_CONTACT")
PROPENSITY_FIELDS = {
    "repeat_buy": "propensity_repeat_buy",
    "winback": "propensity_winback",
    "high_value": "propensity_high_value",
}

_DECISION_SELECT = """
WITH rescore AS ({rescore_overlay}),
idmap AS (SELECT crm_customer_id, primary_id FROM rescore),
linked AS (SELECT primary_id, list(crm_customer_id ORDER BY crm_customer_id) AS ids FROM rescore GROUP BY 1),
latest_decisions AS (
    SELECT * FROM nba_decisions_v2
    QUALIFY row_number() OVER (
        PARTITION BY crm_customer_id ORDER BY imported_at DESC, decision_version DESC
    ) = 1
),
consent_per_id AS (
    SELECT customer_id, count(*) AS consent_records,
           max(consent_email) AS consent_email, max(consent_sms) AS consent_sms,
           max(consent_whatsapp) AS consent_whatsapp, max(consent_push) AS consent_push
    FROM customer_consents GROUP BY customer_id
),
consent AS (
    -- a merged Golden ID: one record, opt-out wins across its CRM IDs
    SELECT coalesce(i.primary_id, x.customer_id) AS customer_id,
           CASE WHEN max(x.consent_records) = 1 THEN 1 ELSE max(x.consent_records) END AS consent_records,
           bool_and(x.consent_email) AS consent_email, bool_and(x.consent_sms) AS consent_sms,
           bool_and(x.consent_whatsapp) AS consent_whatsapp, bool_and(x.consent_push) AS consent_push
    FROM consent_per_id x LEFT JOIN idmap i ON i.crm_customer_id = x.customer_id GROUP BY 1
),
open_complaints AS (
    SELECT coalesce(i.primary_id, x.customer_id) AS customer_id, count(*) AS open_complaints
    FROM complaints x LEFT JOIN idmap i ON i.crm_customer_id = x.customer_id
    WHERE status = 'In Progress' GROUP BY 1
)
SELECT d.decision_id,
       coalesce(ro.golden_customer_id, d.golden_customer_id) AS golden_customer_id,
       d.crm_customer_id,
       coalesce(ro.lifecycle_status, d.lifecycle_status) AS lifecycle_status,
       CASE WHEN ro.crm_customer_id IS NULL THEN d.clv_tier ELSE ro.clv_tier END AS clv_tier,
       d.contact_frequency_30d,
       coalesce(ro.nba_action, d.selected_action) AS selected_action,
       coalesce(ro.nba_reason_code, d.reason_code) AS reason_code,
       coalesce(ro.nba_rationale, d.reason_detail) AS reason_detail,
       CASE WHEN ro.crm_customer_id IS NULL THEN d.expected_value ELSE ro.nba_expected_value END AS expected_value,
       coalesce(ro.nba_channel, d.recommended_channel) AS recommended_channel,
       {action_detail_select}
       CASE WHEN ro.crm_customer_id IS NULL THEN d.decision_version ELSE 'rescore-golden-id' END
           AS decision_version,
       c.consent_records, c.consent_email, c.consent_sms, c.consent_whatsapp, c.consent_push,
       coalesce(o.open_complaints, 0) AS open_complaints,
       coalesce(l.ids, [d.crm_customer_id]) AS linked_customer_ids,
       {propensity_select}
FROM latest_decisions d
LEFT JOIN rescore ro ON ro.crm_customer_id = d.crm_customer_id
LEFT JOIN linked l ON l.primary_id = d.crm_customer_id
LEFT JOIN consent c ON c.customer_id = d.crm_customer_id
LEFT JOIN open_complaints o ON o.customer_id = d.crm_customer_id
{propensity_join}
WHERE coalesce(ro.is_primary, TRUE)
"""


def _now() -> datetime:
    """Current time; patched in tests."""
    return datetime.now(timezone.utc)


def in_quiet_hours(now: datetime | None = None) -> bool:
    local = (now or _now()).astimezone(WIB)
    return local.hour >= QUIET_START_HOUR or local.hour < QUIET_END_HOUR


def _propensity_available() -> bool:
    return bool(
        query_rows(
            "SELECT count(*) AS n FROM information_schema.tables "
            "WHERE table_schema = 'main' AND table_name = 'propensity_scores'"
        )[0]["n"]
    )


def _action_detail_available() -> bool:
    found = query_rows(
        "SELECT count(*) AS n FROM information_schema.columns WHERE table_schema = 'main' "
        "AND table_name = 'nba_decisions_v2' AND column_name IN ('frd_action_id', 'incentive_value')"
    )[0]["n"]
    return int(found) == 2


def _action_detail_select() -> str:
    """The specific NBA action (e.g. RETENTION_CALL_OFFER) behind the action group.

    Rescored Golden IDs carry only the group, so their detail stays NULL."""
    if _action_detail_available():
        return ("CASE WHEN ro.crm_customer_id IS NULL THEN d.frd_action_id END AS nba_action_id, "
                "CASE WHEN ro.crm_customer_id IS NULL THEN d.incentive_value END AS nba_incentive_value,")
    return "NULL AS nba_action_id, NULL AS nba_incentive_value,"


def _decision_sql() -> str:
    from services import insights_service

    overlay = insights_service._overlay_sql()
    detail = _action_detail_select()
    if _propensity_available():
        return _DECISION_SELECT.format(
            rescore_overlay=overlay,
            action_detail_select=detail,
            propensity_select=(
                "CASE WHEN ro.crm_customer_id IS NULL THEN p.propensity_repeat_buy "
                "ELSE ro.propensity_repeat_buy END AS propensity_repeat_buy, "
                "CASE WHEN ro.crm_customer_id IS NULL THEN p.propensity_winback END AS propensity_winback, "
                "CASE WHEN ro.crm_customer_id IS NULL THEN p.propensity_high_value END AS propensity_high_value"
            ),
            propensity_join=(
                "LEFT JOIN propensity_scores p ON p.golden_customer_id = d.golden_customer_id"
            ),
        )
    return _DECISION_SELECT.format(
        rescore_overlay=overlay,
        action_detail_select=detail,
        propensity_select=(
            "NULL AS propensity_repeat_buy, NULL AS propensity_winback, "
            "NULL AS propensity_high_value"
        ),
        propensity_join="",
    )


def _nba_available() -> None:
    present = query_rows(
        "SELECT count(*) AS n FROM information_schema.tables "
        "WHERE table_schema = 'main' AND table_name = 'nba_decisions_v2'"
    )[0]["n"]
    if not present:
        raise HTTPException(status_code=503, detail="NBA decisions have not been imported.")


def _target_where(target: dict[str, Any]) -> tuple[str, list[Any]]:
    if target.get("crm_customer_ids") is not None:
        # Explicit list handed over by CRM: the campaign sets the action itself,
        # so the customer's own NBA action does not filter the audience.
        return " WHERE list_contains(?, d.crm_customer_id)", [list(target["crm_customer_ids"])]
    predicates = ["d.selected_action IN ('CROSS_SELL', 'UPSELL', 'RETENTION_OUTREACH', 'COMPLAINT_RESOLUTION')"]
    params: list[Any] = []
    for key in ("selected_action", "recommended_channel", "lifecycle_status", "clv_tier", "reason_code"):
        value = target.get(key)
        if value:
            predicates.append(f"d.{key} = ?")
            params.append(value)
    if target.get("search"):
        predicates.append("(d.golden_customer_id ILIKE ? OR d.crm_customer_id ILIKE ?)")
        pattern = f"%{target['search']}%"
        params.extend((pattern, pattern))
    field = target.get("propensity_field")
    threshold = target.get("min_propensity")
    if field and threshold is not None:
        column = PROPENSITY_FIELDS.get(field)
        if column is None:
            raise HTTPException(status_code=422, detail="Unknown propensity field.")
        predicates.append(f"{column} >= ?")
        params.append(float(threshold))
    return " WHERE " + " AND ".join(predicates), params


def _fetch_decisions(where: str, params: list[Any], *, order: str = "d.golden_customer_id",
                     limit: int | None = None, offset: int = 0) -> list[dict[str, Any]]:
    sql = f"SELECT * FROM ({_decision_sql()}) d {where} ORDER BY {order}"
    if limit is not None:
        sql += " LIMIT ? OFFSET ?"
        params = [*params, limit, offset]
    found = query_rows(sql, params)
    overrides = store.latest_overrides([r["decision_id"] for r in found])
    for r in found:
        o = overrides.get(r["decision_id"])
        if o:
            r["original_action"], r["original_channel"] = r["selected_action"], r["recommended_channel"]
            r["selected_action"] = o["new_action"]
            r["recommended_channel"] = o["new_channel"] or r["recommended_channel"]
            r["override"] = o
    return found


def _count_decisions(where: str, params: list[Any]) -> int:
    return int(query_rows(f"SELECT count(*) AS n FROM ({_decision_sql()}) d {where}", params)[0]["n"])


def _decisions_by_id(decision_ids: list[str]) -> dict[str, dict[str, Any]]:
    if not decision_ids:
        return {}
    found = _fetch_decisions("WHERE list_contains(?, d.decision_id)", [decision_ids])
    return {row["decision_id"]: row for row in found}


# ---------------------------------------------------------------- policy

def evaluate_policy(
    decisions: list[dict[str, Any]],
    *,
    now: datetime | None = None,
    pending_contacts: dict[str, int] | None = None,
) -> dict[str, dict[str, Any]]:
    """Consent -> Complaint -> Eligibility -> Frequency cap -> Channel / quiet hours."""
    now = now or _now()
    local = now.astimezone(WIB)
    since = (now - timedelta(days=FREQUENCY_WINDOW_DAYS)).isoformat()
    ids = [d["decision_id"] for d in decisions]
    customers = sorted({c for d in decisions for c in (d.get("linked_customer_ids") or [d["crm_customer_id"]])})
    contacts = store.recent_commercial_contacts(customers, since)
    held_out = store.control_arm_decisions(ids)
    pending_contacts = pending_contacts or {}
    result: dict[str, dict[str, Any]] = {}
    for d in decisions:
        action = d["selected_action"]
        channel = d["recommended_channel"]
        commercial = action in COMMERCIAL_ACTIONS
        checks: list[dict[str, Any]] = []

        if channel in CONSENT_FIELDS:
            consent = d.get(CONSENT_FIELDS[channel])
            ok = d.get("consent_records") == 1 and consent is True
            checks.append({"check": "CONSENT", "passed": ok,
                           "detail": f"{channel} consent recorded {consent}" if d.get("consent_records") == 1
                           else "Consent record missing or ambiguous"})
        else:
            checks.append({"check": "CONSENT", "passed": channel == "Relationship-Manager Task",
                           "detail": "Service task, no marketing consent required"
                           if channel == "Relationship-Manager Task" else f"Channel {channel} cannot be contacted"})

        open_complaints = int(d.get("open_complaints") or 0)
        complaint_ok = not (commercial and open_complaints > 0)
        checks.append({"check": "COMPLAINT", "passed": complaint_ok,
                       "detail": f"{open_complaints} open complaint(s)" if open_complaints else "No open complaint"})

        eligible = action in ACTIONABLE and d["decision_id"] not in held_out
        checks.append({"check": "ELIGIBILITY", "passed": eligible,
                       "detail": f"Held out as CONTROL in campaign {held_out[d['decision_id']]}"
                       if d["decision_id"] in held_out else f"Action {action}"})

        # a merged Golden ID: contacts to any of its CRM IDs count toward one cap
        used = sum(contacts.get(c, 0) for c in (d.get("linked_customer_ids") or [d["crm_customer_id"]])) \
            + pending_contacts.get(d["crm_customer_id"], 0)
        freq_ok = (not commercial) or used < FREQUENCY_CAP
        checks.append({"check": "FREQUENCY_CAP", "passed": freq_ok,
                       "detail": f"{used} commercial contact(s) recorded in the last {FREQUENCY_WINDOW_DAYS} days (cap {FREQUENCY_CAP})"})

        quiet = local.hour >= QUIET_START_HOUR or local.hour < QUIET_END_HOUR
        channel_ok = channel != "No contact" and not (commercial and quiet)
        checks.append({"check": "CHANNEL_TIME", "passed": channel_ok,
                       "detail": f"Quiet hours {QUIET_START_HOUR}:00-{QUIET_END_HOUR:02d}:00 WIB"
                       if commercial and quiet else f"{channel} at {local.strftime('%H:%M')} WIB"})

        failed = [c["check"] for c in checks if not c["passed"]]
        result[d["decision_id"]] = {
            "status": "ALLOWED" if not failed else "BLOCKED",
            "blocked_by": failed,
            "checks": checks,
            "evaluated_at": now.isoformat(),
        }
    return result


def _actor(user: AuthUser) -> tuple[str, str]:
    return user.user_id, user.role


def _state_for(decision_ids: list[str]) -> tuple[dict, dict]:
    return store.latest_approvals(decision_ids), store.executions_for(decision_ids)


def _workflow_status(approval: dict | None, executions: list[dict]) -> str:
    if any(e["execution_status"] == "EXECUTED" for e in executions):
        return "EXECUTED"
    if approval is None:
        return "PENDING"
    if approval["status"] == "REJECTED":
        return "REJECTED"
    if executions:
        return "APPROVED_BLOCKED"
    return "APPROVED"


# ---------------------------------------------------------------- NBA queue

def get_queue(*, target: dict[str, Any], workflow_status: str | None,
              limit: int, offset: int) -> dict[str, Any]:
    _nba_available()
    where, params = _target_where(target)
    if workflow_status and workflow_status != "PENDING":
        with connection() as conn:
            if workflow_status == "EXECUTED":
                ids = [r["decision_id"] for r in rows(conn,
                       "SELECT DISTINCT decision_id FROM nba_executions WHERE execution_status = 'EXECUTED'")]
            else:
                ids = [r["decision_id"] for r in rows(conn, """
                    SELECT decision_id, status FROM (
                        SELECT decision_id, status, row_number() OVER (
                            PARTITION BY decision_id ORDER BY created_at DESC, approval_id DESC) rn
                        FROM nba_approvals) WHERE rn = 1 AND status = ?
                    """, [workflow_status.replace("_BLOCKED", "")])]
        where += " AND list_contains(?, d.decision_id)"
        params.append(ids)
    elif workflow_status == "PENDING":
        with connection() as conn:
            ids = [r["decision_id"] for r in rows(conn, "SELECT DISTINCT decision_id FROM nba_approvals")]
        where += " AND NOT list_contains(?, d.decision_id)"
        params.append(ids)
    total = _count_decisions(where, params)
    items = _fetch_decisions(where, params, order="d.expected_value DESC, d.golden_customer_id",
                             limit=limit, offset=offset)
    ids = [i["decision_id"] for i in items]
    approvals, executions = _state_for(ids)
    policy = evaluate_policy(items)
    for item in items:
        did = item["decision_id"]
        item["approval"] = approvals.get(did)
        item["executions"] = executions.get(did, [])
        item["workflow_status"] = _workflow_status(approvals.get(did), executions.get(did, []))
        item["policy"] = policy[did]
    return {
        "success": True,
        "data": {"items": items, "total": total, "limit": limit, "offset": offset,
                 "policy_rules": _policy_rules()},
        "message": "Actionable NBA decisions with approval, execution, and contact-policy state.",
        "status": "OK",
    }


def _policy_rules() -> list[dict[str, str]]:
    return [
        {"check": "CONSENT", "rule": "Recorded opt-in for the recommended channel (customer_consents)."},
        {"check": "COMPLAINT", "rule": "No commercial action while a complaint is In Progress."},
        {"check": "ELIGIBILITY", "rule": "Selected action is actionable and the customer is not a CONTROL holdout."},
        {"check": "FREQUENCY_CAP", "rule": f"Max {FREQUENCY_CAP} commercial contacts per {FREQUENCY_WINDOW_DAYS} days (executions recorded here)."},
        {"check": "CHANNEL_TIME", "rule": f"No commercial contact during quiet hours {QUIET_START_HOUR}:00-{QUIET_END_HOUR:02d}:00 WIB."},
    ]


def _apply_overrides(decisions: dict[str, dict[str, Any]],
                     overrides: dict[str, dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
    """A campaign can assign its own action and channel to each audience member."""
    if not overrides:
        return decisions
    return {did: {**row, **overrides.get(did, {})} for did, row in decisions.items()}


def review_decisions(*, decision_ids: list[str], status: str, reason: str,
                     request_id: str, user: AuthUser, campaign_id: str | None = None,
                     overrides: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    _nba_available()
    decision_ids = list(dict.fromkeys(decision_ids))
    if not decision_ids or len(decision_ids) > MAX_BATCH:
        raise HTTPException(status_code=422, detail=f"Provide 1-{MAX_BATCH} decision IDs.")
    decisions = _apply_overrides(_decisions_by_id(decision_ids), overrides)
    missing = [d for d in decision_ids if d not in decisions]
    if missing:
        raise HTTPException(status_code=404, detail=f"Unknown decision IDs: {missing[:5]}")
    not_actionable = [d for d, row in decisions.items() if row["selected_action"] not in ACTIONABLE]
    if not_actionable:
        raise HTTPException(status_code=409, detail="NO_ACTION decisions cannot be approved.")
    held = store.control_arm_decisions(decision_ids)
    if status == "APPROVED" and held:
        raise HTTPException(status_code=409, detail="Decisions held out as CONTROL cannot be approved.")
    _, executions = _state_for(decision_ids)
    executed = [d for d in decision_ids if any(e["execution_status"] == "EXECUTED" for e in executions.get(d, []))]
    if executed:
        raise HTTPException(status_code=409, detail="Executed decisions cannot be re-reviewed.")

    actor, role = _actor(user)
    created, replayed = 0, 0
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for did in decision_ids:
            rid = f"{request_id}:{did}"
            existing = conn.execute("SELECT status FROM nba_approvals WHERE request_id = ?", (rid,)).fetchone()
            if existing is not None:
                if existing["status"] != status:
                    raise HTTPException(status_code=409, detail="The request ID was already used.")
                replayed += 1
                continue
            conn.execute(
                "INSERT INTO nba_approvals VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (new_id(), rid, did, decisions[did]["crm_customer_id"], status, reason,
                 campaign_id, actor, now_iso()),
            )
            created += 1
        audit(conn, entity_type="nba_batch", entity_id=request_id, action=f"NBA_{status}",
              actor_user_id=actor, actor_role=role,
              detail={"decisions": len(decision_ids), "created": created, "reason": reason,
                      "campaign_id": campaign_id})
    return {"success": True, "data": {"status": status, "created": created, "replayed": replayed},
            "message": f"{created} decision(s) recorded as {status}.", "status": "OK"}


def execute_decisions(*, decision_ids: list[str], request_id: str, user: AuthUser,
                      campaign_id: str | None = None, now: datetime | None = None,
                      overrides: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    _nba_available()
    decision_ids = list(dict.fromkeys(decision_ids))
    if not decision_ids or len(decision_ids) > MAX_BATCH * 40:
        raise HTTPException(status_code=422, detail="Invalid number of decision IDs.")
    decisions = _apply_overrides(_decisions_by_id(decision_ids), overrides)
    approvals, executions = _state_for(decision_ids)
    now = now or _now()
    actor, role = _actor(user)
    summary = {"executed": 0, "blocked": 0, "skipped_not_approved": 0, "skipped_already_executed": 0, "replayed": 0}
    blocked_reasons: dict[str, int] = {}
    pending: dict[str, int] = {}
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for did in decision_ids:
            decision = decisions.get(did)
            if decision is None:
                raise HTTPException(status_code=404, detail=f"Unknown decision ID {did}.")
            rid = f"{request_id}:{did}"
            if conn.execute("SELECT 1 FROM nba_executions WHERE request_id = ?", (rid,)).fetchone():
                summary["replayed"] += 1
                continue
            approval = approvals.get(did)
            if approval is None or approval["status"] != "APPROVED":
                summary["skipped_not_approved"] += 1
                continue
            if any(e["execution_status"] == "EXECUTED" for e in executions.get(did, [])):
                summary["skipped_already_executed"] += 1
                continue
            policy = evaluate_policy([decision], now=now, pending_contacts=pending)[did]
            exec_status = "EXECUTED" if policy["status"] == "ALLOWED" else "BLOCKED"
            if exec_status == "EXECUTED" and decision["selected_action"] in COMMERCIAL_ACTIONS:
                pending[decision["crm_customer_id"]] = pending.get(decision["crm_customer_id"], 0) + 1
            for check in policy["blocked_by"]:
                blocked_reasons[check] = blocked_reasons.get(check, 0) + 1
            conn.execute(
                "INSERT INTO nba_executions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (new_id(), rid, did, decision["crm_customer_id"], exec_status,
                 decision["recommended_channel"], decision["selected_action"],
                 json.dumps(policy, separators=(",", ":")), campaign_id, actor, now.isoformat()),
            )
            summary["executed" if exec_status == "EXECUTED" else "blocked"] += 1
        audit(conn, entity_type="nba_batch", entity_id=request_id, action="NBA_EXECUTION",
              actor_user_id=actor, actor_role=role,
              detail={**summary, "blocked_by": blocked_reasons, "campaign_id": campaign_id})
    return {"success": True, "data": {**summary, "blocked_by": blocked_reasons},
            "message": "Executions recorded after contact-policy evaluation. No message is sent by this system.",
            "status": "OK"}


def record_outcome(*, decision_id: str, outcome_status: str, request_id: str,
                   related_transaction_id: str | None, actual_revenue: float | None,
                   notes: str | None, user: AuthUser) -> dict[str, Any]:
    executions = store.executions_for([decision_id]).get(decision_id, [])
    if not any(e["execution_status"] == "EXECUTED" for e in executions):
        raise HTTPException(status_code=409, detail="Outcomes can only be recorded for executed decisions.")
    if related_transaction_id:
        tx = query_rows(
            "SELECT t.transaction_id, t.final_amount, t.customer_id FROM transactions t "
            "WHERE t.transaction_id = ?", [related_transaction_id])
        if not tx or tx[0]["customer_id"] != executions[0]["crm_customer_id"]:
            raise HTTPException(status_code=422, detail="The transaction does not belong to this customer.")
        if actual_revenue is None:
            actual_revenue = float(tx[0]["final_amount"])
    actor, role = _actor(user)
    with connection() as conn:
        existing = conn.execute("SELECT * FROM nba_outcomes WHERE request_id = ?", (request_id,)).fetchone()
        if existing is not None:
            return {"success": True, "data": {**dict(existing), "replayed": True}, "message": "Replayed.", "status": "OK"}
        outcome_id = new_id()
        conn.execute("INSERT INTO nba_outcomes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (outcome_id, request_id, decision_id, outcome_status, related_transaction_id,
                      actual_revenue, notes, actor, now_iso()))
        audit(conn, entity_type="nba_decision", entity_id=decision_id, action="OUTCOME_RECORDED",
              actor_user_id=actor, actor_role=role,
              detail={"outcome_status": outcome_status, "transaction": related_transaction_id})
        row = dict(conn.execute("SELECT * FROM nba_outcomes WHERE outcome_id = ?", (outcome_id,)).fetchone())
    return {"success": True, "data": {**row, "replayed": False}, "message": "Outcome recorded.", "status": "OK"}


def get_decision_tracking(decision_id: str) -> dict[str, Any]:
    with connection() as conn:
        approvals = rows(conn, "SELECT * FROM nba_approvals WHERE decision_id = ? ORDER BY created_at", [decision_id])
        execs = rows(conn, "SELECT * FROM nba_executions WHERE decision_id = ? ORDER BY execution_timestamp", [decision_id])
        outcomes = rows(conn, "SELECT * FROM nba_outcomes WHERE decision_id = ? ORDER BY outcome_timestamp", [decision_id])
        arms = rows(conn, "SELECT a.campaign_id, a.arm, c.name, c.status FROM campaign_audience a "
                          "JOIN campaigns c USING (campaign_id) WHERE a.decision_id = ?", [decision_id])
    for e in execs:
        e["policy"] = json.loads(e.pop("policy_json"))
    return {"approvals": approvals, "executions": execs, "outcomes": outcomes, "campaigns": arms}


def get_funnel() -> dict[str, Any]:
    _nba_available()
    candidates = query_rows(
        "SELECT selected_action, count(*) AS n FROM nba_decisions_v2 "
        "WHERE selected_action <> 'NO_ACTION' GROUP BY 1 ORDER BY 1")
    with connection() as conn:
        latest = rows(conn, """
            SELECT status, count(*) AS n FROM (
                SELECT status, row_number() OVER (PARTITION BY decision_id ORDER BY created_at DESC, approval_id DESC) rn
                FROM nba_approvals) WHERE rn = 1 GROUP BY status""")
        exec_rows = rows(conn, "SELECT execution_status, count(DISTINCT decision_id) AS n FROM nba_executions GROUP BY 1")
        outcome_rows = rows(conn, """
            SELECT outcome_status, count(*) AS n, sum(actual_revenue) AS revenue FROM (
                SELECT *, row_number() OVER (PARTITION BY decision_id ORDER BY outcome_timestamp DESC) rn
                FROM nba_outcomes) WHERE rn = 1 GROUP BY outcome_status""")
        blocked = rows(conn, "SELECT policy_json FROM nba_executions WHERE execution_status = 'BLOCKED'")
        campaigns = rows(conn, "SELECT status, count(*) AS n FROM campaigns GROUP BY status")
        recent = rows(conn, "SELECT * FROM audit_log ORDER BY created_at DESC LIMIT 25")
    blocked_by: dict[str, int] = {}
    for row in blocked:
        for check in json.loads(row["policy_json"]).get("blocked_by", []):
            blocked_by[check] = blocked_by.get(check, 0) + 1
    for row in recent:
        row["detail"] = json.loads(row.pop("detail_json"))
    approvals = {r["status"]: r["n"] for r in latest}
    execs = {r["execution_status"]: r["n"] for r in exec_rows}
    return {
        "success": True,
        "data": {
            "stages": [
                {"stage": "SELECTED", "label": "Dipilih (NBA)", "count": sum(r["n"] for r in candidates)},
                {"stage": "APPROVED", "label": "Disetujui", "count": approvals.get("APPROVED", 0)},
                {"stage": "EXECUTED", "label": "Dieksekusi", "count": execs.get("EXECUTED", 0)},
                {"stage": "MEASURED", "label": "Hasil tercatat", "count": sum(r["n"] for r in outcome_rows)},
            ],
            "candidates_by_action": candidates,
            "rejected": approvals.get("REJECTED", 0),
            "blocked_executions": execs.get("BLOCKED", 0),
            "blocked_by": blocked_by,
            "outcomes": outcome_rows,
            "campaigns_by_status": campaigns,
            "recent_audit": recent,
            "policy_rules": _policy_rules(),
        },
        "message": "Decision funnel from selection to measured outcome.",
        "status": "OK",
    }


def get_audit_log(*, entity_type: str | None, limit: int, offset: int) -> dict[str, Any]:
    where, params = ("WHERE entity_type = ?", [entity_type]) if entity_type else ("", [])
    with connection() as conn:
        total = conn.execute(f"SELECT count(*) FROM audit_log {where}", params).fetchone()[0]
        items = rows(conn, f"SELECT * FROM audit_log {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                     [*params, limit, offset])
    for item in items:
        item["detail"] = json.loads(item.pop("detail_json"))
    return {"success": True, "data": {"items": items, "total": total, "limit": limit, "offset": offset},
            "message": "Append-only workflow audit log.", "status": "OK"}


# ---------------------------------------------------------------- campaigns

def _arm(seed: int, decision_id: str, control_share: float) -> str:
    digest = hashlib.sha256(f"{seed}:{decision_id}".encode()).digest()
    fraction = int.from_bytes(digest[:8], "big") / 2**64
    return "CONTROL" if fraction < control_share else "TREATMENT"


def _campaign(conn, campaign_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM campaigns WHERE campaign_id = ?", (campaign_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Campaign not found.")
    item = dict(row)
    item["target"] = json.loads(item.pop("target_json"))
    variants = item.pop("message_variants_json", None)
    item["message_variants"] = json.loads(variants) if variants else []
    facts = item.pop("fact_package_json", None)
    item["fact_package"] = json.loads(facts) if facts else None
    return item


def preview_audience(target: dict[str, Any], max_audience: int) -> dict[str, Any]:
    _nba_available()
    where, params = _target_where(target)
    total = _count_decisions(where, params)
    sample = _fetch_decisions(where, params, order="d.expected_value DESC, d.golden_customer_id",
                              limit=min(max_audience, 2000))
    policy = evaluate_policy(sample)
    allowed = sum(1 for p in policy.values() if p["status"] == "ALLOWED")
    blocked_by: dict[str, int] = {}
    for p in policy.values():
        for check in p["blocked_by"]:
            if check != "CHANNEL_TIME":
                blocked_by[check] = blocked_by.get(check, 0) + 1
    ev = sum(max(0.0, float(r["expected_value"] or 0)) for r in sample)
    return {"matching_decisions": total, "audience_size": min(total, max_audience),
            "policy_sample_size": len(sample), "policy_allowed_in_sample": allowed,
            "blocked_in_sample_by": blocked_by, "expected_value_sample": ev}


def create_campaign(payload: dict[str, Any], *, user: AuthUser) -> dict[str, Any]:
    actor, role = _actor(user)
    with connection() as conn:
        existing = conn.execute("SELECT campaign_id FROM campaigns WHERE request_id = ?",
                                (payload["request_id"],)).fetchone()
        if existing is not None:
            return {"success": True, "data": _campaign(conn, existing["campaign_id"]),
                    "message": "Replayed.", "status": "OK"}
        # Deterministic from the request ID, so seeded demo campaigns get the
        # same ID on every serverless instance.
        campaign_id = "CMP-" + hashlib.sha256(payload["request_id"].encode()).hexdigest()[:10].upper()
        now = now_iso()
        conn.execute(
            """INSERT INTO campaigns (campaign_id, request_id, name, objective, message, offer, target_json,
               max_audience, control_share, random_seed, measurement_start, measurement_end, status,
               created_by, created_by_role, created_at, updated_at, source, risk_list_id,
               message_status, message_source)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'DRAFT', ?, ?, ?, ?, ?, ?, ?, ?)""",
            (campaign_id, payload["request_id"], payload["name"], payload["objective"],
             payload.get("message") or "",
             payload.get("offer"), json.dumps(payload["target"], separators=(",", ":")),
             payload["max_audience"], payload["control_share"], payload["random_seed"],
             payload.get("measurement_start"), payload.get("measurement_end"), actor, role, now, now,
             payload.get("source", "NBA_FILTER"), payload.get("risk_list_id"),
             "MANUAL" if payload.get("message") else "NONE",
             "MANUAL" if payload.get("message") else None),
        )
        audit(conn, entity_type="campaign", entity_id=campaign_id, action="CREATED",
              actor_user_id=actor, actor_role=role,
              detail={"name": payload["name"], "source": payload.get("source", "NBA_FILTER"),
                      "risk_list_id": payload.get("risk_list_id")})
        data = _campaign(conn, campaign_id)
    return {"success": True, "data": data, "message": "Campaign draft created.", "status": "OK"}


def _transition(conn, campaign: dict, to_status: str, *, user: AuthUser, comment: str | None,
                extra: dict[str, Any] | None = None) -> None:
    actor, role = _actor(user)
    sets = {"status": to_status, "updated_at": now_iso(), **(extra or {})}
    conn.execute(
        "UPDATE campaigns SET " + ", ".join(f"{k} = ?" for k in sets) + " WHERE campaign_id = ?",
        (*sets.values(), campaign["campaign_id"]),
    )
    audit(conn, entity_type="campaign", entity_id=campaign["campaign_id"], action=to_status,
          actor_user_id=actor, actor_role=role,
          detail={"from": campaign["status"], "to": to_status, "comment": comment})


def submit_campaign(campaign_id: str, *, user: AuthUser) -> dict[str, Any]:
    _nba_available()
    with connection() as conn:
        campaign = _campaign(conn, campaign_id)
    if campaign["status"] not in ("DRAFT", "REJECTED"):
        raise HTTPException(status_code=409, detail=f"Cannot submit a {campaign['status']} campaign.")
    if campaign["message_status"] not in ("MANUAL", "APPROVED"):
        raise HTTPException(status_code=409,
                            detail="Approve the campaign message first (the AI draft is never sent automatically).")
    blocked = guardrail_terms(campaign["message"], _facts(campaign))
    if blocked:
        raise HTTPException(status_code=409, detail=f"Pesan melanggar guardrail: {', '.join(blocked)}.")
    _incentive_ok(campaign_id)
    where, params = _target_where(campaign["target"])
    audience = _fetch_decisions(where, params, order="d.expected_value DESC, d.golden_customer_id",
                                limit=campaign["max_audience"])
    if not audience:
        raise HTTPException(status_code=409, detail="The target matches no actionable decision.")
    if campaign["target"].get("crm_customer_ids") is not None:
        preferred = campaign["target"].get("preferred_channel")
        action = campaign["target"].get("selected_action", "RETENTION_OUTREACH")
        audience = [{**a, "selected_action": action, "recommended_channel": _best_channel(a, preferred)}
                    for a in audience]
    taken = store.control_arm_decisions([a["decision_id"] for a in audience])
    executed = {did for did, items in store.executions_for([a["decision_id"] for a in audience]).items()
                if any(e["execution_status"] == "EXECUTED" for e in items)}
    audience = [a for a in audience if a["decision_id"] not in taken and a["decision_id"] not in executed]
    if not audience:
        raise HTTPException(status_code=409, detail="Every customer in the target is already held out or contacted.")
    for a in audience:
        a["arm"] = _arm(campaign["random_seed"], a["decision_id"], campaign["control_share"])
        # Treatment customers whose NBA action is a retention call go to the Sales / RM
        # queue instead of the message channel. Frozen with the audience, so approval and
        # launch use it. Control customers keep their channel and are never contacted.
        if a["arm"] == "TREATMENT" and a.get("nba_action_id") == RM_ACTION:
            a["recommended_channel"] = RM_CHANNEL
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM campaign_audience WHERE campaign_id = ?", (campaign_id,))
        conn.executemany(
            "INSERT INTO campaign_audience VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(campaign_id, a["decision_id"], a["crm_customer_id"], a["golden_customer_id"],
              a["selected_action"], a["recommended_channel"], a["expected_value"], a["arm"])
             for a in audience],
        )
        _transition(conn, campaign, "SUBMITTED", user=user, comment=None,
                    extra={"submitted_by": user.user_id, "submitted_at": now_iso()})
        data = _campaign_detail(conn, campaign_id)
    return {"success": True, "data": data, "message": "Campaign submitted for approval; audience frozen.", "status": "OK"}


def review_campaign(campaign_id: str, *, approve: bool, comment: str, user: AuthUser,
                    reviewer_name: str | None = None) -> dict[str, Any]:
    shared_login = user.is_demo or user.user_id.startswith("shared:")
    with connection() as conn:
        campaign = _campaign(conn, campaign_id)
        if campaign["status"] != "SUBMITTED":
            raise HTTPException(status_code=409, detail="Only submitted campaigns can be reviewed.")
        if shared_login:
            # Demo logins are shared by several people, so the user ID cannot tell
            # the creator from the reviewer. A reviewer in the same role (the whole
            # campaign now runs in Marketing) must name themselves; the name goes
            # to the audit trail as the second pair of eyes.
            if user.role == campaign["created_by_role"] and not reviewer_name:
                raise HTTPException(
                    status_code=403,
                    detail="Isi nama penyetuju kedua: pembuat kampanye tidak boleh menyetujui kampanyenya sendiri.",
                )
        elif user.user_id in (campaign["created_by"], campaign["submitted_by"]):
            raise HTTPException(status_code=403, detail="The creator cannot approve their own campaign.")
        if reviewer_name:
            comment = f"{comment} — penyetuju: {reviewer_name}"
            actor, role = _actor(user)
            audit(conn, entity_type="campaign", entity_id=campaign_id, action="SECOND_REVIEWER",
                  actor_user_id=actor, actor_role=role,
                  detail={"reviewer_name": reviewer_name, "shared_login": shared_login})
        treatment = [r["decision_id"] for r in rows(conn,
                     "SELECT decision_id FROM campaign_audience WHERE campaign_id = ? AND arm = 'TREATMENT'",
                     [campaign_id])]
    if approve:
        check_offer_available(campaign_id, point="APPROVAL", user=user)
        overrides = _audience_overrides(campaign_id)
        for start in range(0, len(treatment), MAX_BATCH):
            review_decisions(decision_ids=treatment[start:start + MAX_BATCH], status="APPROVED",
                             reason=f"Approved with campaign {campaign_id}: {comment}",
                             request_id=f"{campaign_id}:approve", user=user, campaign_id=campaign_id,
                             overrides=overrides)
    with connection() as conn:
        campaign = _campaign(conn, campaign_id)
        _transition(conn, campaign, "APPROVED" if approve else "REJECTED", user=user, comment=comment,
                    extra={"reviewed_by": user.user_id, "reviewed_at": now_iso(), "review_comment": comment})
        data = _campaign_detail(conn, campaign_id)
    return {"success": True, "data": data,
            "message": "Campaign approved; treatment decisions approved." if approve else "Campaign rejected.",
            "status": "OK"}


def launch_campaign(campaign_id: str, *, user: AuthUser, now: datetime | None = None) -> dict[str, Any]:
    with connection() as conn:
        campaign = _campaign(conn, campaign_id)
        if campaign["status"] != "APPROVED":
            raise HTTPException(status_code=409, detail="Only approved campaigns can be launched.")
    check_offer_available(campaign_id, point="LAUNCH", user=user)
    with connection() as conn:
        treatment = [r["decision_id"] for r in rows(conn,
                     "SELECT decision_id FROM campaign_audience WHERE campaign_id = ? AND arm = 'TREATMENT'",
                     [campaign_id])]
    now = now or _now()
    if in_quiet_hours(now):
        raise HTTPException(
            status_code=409,
            detail=f"Quiet hours ({QUIET_START_HOUR}:00-{QUIET_END_HOUR:02d}:00 WIB): launch the campaign after {QUIET_END_HOUR:02d}:00 WIB.",
        )
    result = execute_decisions(decision_ids=treatment, request_id=f"{campaign_id}:launch",
                               user=user, campaign_id=campaign_id, now=now,
                               overrides=_audience_overrides(campaign_id))
    launched = now
    extra = {"launched_at": launched.isoformat()}
    if not campaign["measurement_start"]:
        extra["measurement_start"] = launched.date().isoformat()
        extra["measurement_end"] = (launched.date() + timedelta(days=30)).isoformat()
    with connection() as conn:
        campaign = _campaign(conn, campaign_id)
        _transition(conn, campaign, "LAUNCHED", user=user, comment=None, extra=extra)
    rm_created = _create_rm_tasks(campaign_id, user=user)
    with connection() as conn:
        data = _campaign_detail(conn, campaign_id)
    return {"success": True, "data": {**data, "execution": {**result["data"], "rm_tasks": rm_created}},
            "message": "Campaign launched; executions recorded for the treatment arm only.", "status": "OK"}


# ---------------------------------------------------------------- Sales / RM call queue

def _create_rm_tasks(campaign_id: str, *, user: AuthUser) -> int:
    """One task per treatment customer whose call passed the contact policy at launch."""
    with connection() as conn:
        assigned = rows(conn, """
            SELECT a.decision_id, a.crm_customer_id, a.golden_customer_id, a.expected_value
            FROM campaign_audience a
            JOIN nba_executions e ON e.decision_id = a.decision_id AND e.campaign_id = a.campaign_id
            WHERE a.campaign_id = ? AND a.arm = 'TREATMENT' AND e.execution_status = 'EXECUTED'
              AND e.execution_channel = ?""", [campaign_id, RM_CHANNEL])
    if not assigned:
        return 0
    decisions = _decisions_by_id([a["decision_id"] for a in assigned])
    actor, role = _actor(user)
    now = now_iso()
    created = 0
    with connection() as conn:
        for a in assigned:
            d = decisions.get(a["decision_id"]) or {}
            cursor = conn.execute(
                "INSERT OR IGNORE INTO rm_tasks (task_id, campaign_id, decision_id, crm_customer_id, "
                "golden_customer_id, action_id, expected_value, incentive_value, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?, ?)",
                (new_id(), campaign_id, a["decision_id"], a["crm_customer_id"], a["golden_customer_id"],
                 d.get("nba_action_id") or RM_ACTION, d.get("expected_value", a["expected_value"]),
                 d.get("nba_incentive_value"), now, now))
            created += cursor.rowcount
        if created:
            audit(conn, entity_type="campaign", entity_id=campaign_id, action="RM_TASKS_CREATED",
                  actor_user_id=actor, actor_role=role,
                  detail={"tasks": created, "action": RM_ACTION, "channel": RM_CHANNEL,
                          "note": "Treatment customers with a retention-call NBA action go to the Sales / RM queue; "
                                  "control customers get no task."})
    return created


def _rm_customer_context(customer_ids: list[str], decision_ids: list[str]) -> tuple[dict, dict]:
    if not customer_ids:
        return {}, {}
    people = {r["customer_id"]: r for r in query_rows("""
        WITH last_tx AS (
            SELECT customer_id, arg_max(branch_id, transaction_date) AS branch_id
            FROM transactions WHERE status = 'Completed' AND list_contains(?, customer_id) GROUP BY 1)
        SELECT c.customer_id, c.full_name, b.branch_name
        FROM crm_customers c
        LEFT JOIN last_tx t ON t.customer_id = c.customer_id
        LEFT JOIN branches b ON b.branch_id = t.branch_id
        WHERE list_contains(?, c.customer_id)""", [customer_ids, customer_ids])}
    scores: dict[str, dict[str, Any]] = {}
    present = query_rows("SELECT count(*) AS n FROM information_schema.tables "
                         "WHERE table_schema = 'main' AND table_name = 'nba_decisions'")[0]["n"]
    if present:
        scores = {r["decision_id"]: r for r in query_rows(
            "SELECT decision_id, churn_score, churn_band, value_tier, rationale FROM nba_decisions "
            "WHERE list_contains(?, decision_id)", [decision_ids])}
    return people, scores


def list_rm_tasks(*, status: str | None, campaign_id: str | None, limit: int, offset: int) -> dict[str, Any]:
    where, params = [], []
    if status:
        where.append("t.status = ?")
        params.append(status)
    if campaign_id:
        where.append("t.campaign_id = ?")
        params.append(campaign_id)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    with connection() as conn:
        total = conn.execute(f"SELECT count(*) FROM rm_tasks t{clause}", params).fetchone()[0]
        items = rows(conn, f"""
            SELECT t.*, c.name AS campaign_name, c.fact_package_json
            FROM rm_tasks t LEFT JOIN campaigns c ON c.campaign_id = t.campaign_id{clause}
            ORDER BY CASE t.status WHEN 'OPEN' THEN 0 WHEN 'NO_ANSWER' THEN 1 ELSE 2 END,
                     t.expected_value DESC, t.created_at
            LIMIT ? OFFSET ?""", [*params, limit, offset])
        counts = {r["status"]: r["n"] for r in rows(conn, "SELECT status, count(*) AS n FROM rm_tasks GROUP BY 1")}
        results = {r["result"]: r["n"] for r in rows(conn, "SELECT result, count(*) AS n FROM rm_tasks "
                                                           "WHERE result IS NOT NULL GROUP BY 1")}
    people, scores = _rm_customer_context([i["crm_customer_id"] for i in items], [i["decision_id"] for i in items])
    for item in items:
        facts = json.loads(item.pop("fact_package_json") or "null") or {}
        person = people.get(item["crm_customer_id"], {})
        score = scores.get(item["decision_id"], {})
        item.update({
            "customer_name": person.get("full_name"),
            "branch_name": person.get("branch_name"),
            "churn_score": score.get("churn_score"),
            "churn_band": score.get("churn_band"),
            "value_tier": score.get("value_tier"),
            "rationale": score.get("rationale"),
            "offer_name": facts.get("offer_name"),
        })
    summary = {"total": sum(counts.values()), "by_status": {s: counts.get(s, 0) for s in RM_STATUSES},
               "by_result": {r: results.get(r, 0) for r in RM_RESULTS}}
    return {"success": True, "data": {"items": items, "total": total, "limit": limit, "offset": offset,
                                      "summary": summary},
            "message": "Sales / RM call queue from launched campaigns (treatment arm only).", "status": "OK"}


def update_rm_task(task_id: str, *, status: str, result: str | None, note: str,
                   user: AuthUser) -> dict[str, Any]:
    if status not in RM_STATUSES or status == "OPEN":
        raise HTTPException(status_code=422, detail="Status must be NO_ANSWER or CONTACTED.")
    if status == "CONTACTED" and result not in RM_RESULTS:
        raise HTTPException(status_code=422, detail="Choose the call result for a contacted customer.")
    if status == "NO_ANSWER":
        result = None
    actor, role = _actor(user)
    with connection() as conn:
        task = conn.execute("SELECT * FROM rm_tasks WHERE task_id = ?", (task_id,)).fetchone()
        if task is None:
            raise HTTPException(status_code=404, detail="RM task not found.")
        task = dict(task)
        if task["status"] == "CONTACTED":
            raise HTTPException(status_code=409, detail="This call is already recorded as contacted.")
        conn.execute("UPDATE rm_tasks SET status = ?, result = ?, note = ?, updated_at = ?, updated_by = ?, "
                     "updated_role = ? WHERE task_id = ?",
                     (status, result, note, now_iso(), actor, role, task_id))
        audit(conn, entity_type="campaign", entity_id=task["campaign_id"], action="RM_TASK_UPDATED",
              actor_user_id=actor, actor_role=role,
              detail={"task_id": task_id, "customer": task["crm_customer_id"], "from": task["status"],
                      "to": status, "result": result, "note": note})
        updated = dict(conn.execute("SELECT * FROM rm_tasks WHERE task_id = ?", (task_id,)).fetchone())
    return {"success": True, "data": updated, "message": "Call result recorded.", "status": "OK"}


def _audience_overrides(campaign_id: str) -> dict[str, dict[str, Any]]:
    with connection() as conn:
        return {r["decision_id"]: {"selected_action": r["selected_action"],
                                   "recommended_channel": r["recommended_channel"]}
                for r in rows(conn, "SELECT decision_id, selected_action, recommended_channel "
                                    "FROM campaign_audience WHERE campaign_id = ?", [campaign_id])}


def close_campaign(campaign_id: str, *, to_status: str, comment: str | None, user: AuthUser) -> dict[str, Any]:
    allowed_from = {"COMPLETED": ("LAUNCHED",), "CANCELLED": ("DRAFT", "SUBMITTED", "REJECTED", "APPROVED")}
    with connection() as conn:
        campaign = _campaign(conn, campaign_id)
        if campaign["status"] not in allowed_from[to_status]:
            raise HTTPException(status_code=409, detail=f"Cannot move {campaign['status']} to {to_status}.")
        _transition(conn, campaign, to_status, user=user, comment=comment)
        data = _campaign_detail(conn, campaign_id)
    return {"success": True, "data": data, "message": f"Campaign {to_status.lower()}.", "status": "OK"}


def _campaign_detail(conn, campaign_id: str) -> dict[str, Any]:
    campaign = _campaign(conn, campaign_id)
    campaign["arms"] = rows(conn, """
        SELECT a.arm, count(*) AS customers, sum(coalesce(a.expected_value, 0)) AS expected_value,
               sum(CASE WHEN e.execution_status = 'EXECUTED' THEN 1 ELSE 0 END) AS executed,
               sum(CASE WHEN e.execution_status = 'BLOCKED' THEN 1 ELSE 0 END) AS blocked
        FROM campaign_audience a
        LEFT JOIN nba_executions e ON e.decision_id = a.decision_id AND e.campaign_id = a.campaign_id
        WHERE a.campaign_id = ? GROUP BY a.arm ORDER BY a.arm DESC""", [campaign_id])
    events = rows(conn, "SELECT * FROM audit_log WHERE entity_type = 'campaign' AND entity_id = ? "
                        "ORDER BY created_at", [campaign_id])
    for event in events:
        event["detail"] = json.loads(event.pop("detail_json"))
    campaign["events"] = events
    campaign["message_versions"] = [
        {**m, "blocked_terms": json.loads(m.pop("blocked_terms_json") or "[]"),
         "fact_package": json.loads(m.pop("fact_package_json") or "null")}
        for m in rows(conn, "SELECT * FROM campaign_messages WHERE campaign_id = ? ORDER BY version", [campaign_id])]
    esc = rows(conn, "SELECT * FROM incentive_escalations WHERE campaign_id = ?", [campaign_id])
    campaign["incentive"] = _expire_escalation(conn, esc[0]) if esc else None
    campaign["missing_facts"] = _missing_facts(campaign.get("fact_package"))
    return campaign


def list_campaigns(*, status: str | None) -> dict[str, Any]:
    with connection() as conn:
        where, params = ("WHERE status = ?", [status]) if status else ("", [])
        ids = [r["campaign_id"] for r in rows(conn, f"SELECT campaign_id FROM campaigns {where} "
                                                    "ORDER BY created_at DESC", params)]
        items = [_campaign_detail(conn, cid) for cid in ids]
    return {"success": True, "data": {"items": items, "total": len(items)},
            "message": "Persistent campaigns with approval history.", "status": "OK"}


def get_campaign(campaign_id: str) -> dict[str, Any]:
    with connection() as conn:
        data = _campaign_detail(conn, campaign_id)
    return {"success": True, "data": data, "message": "Campaign detail.", "status": "OK"}


# ---------------------------------------------------------------- retention journey (one demo session)
#
# FRD demo session on one screen: at-risk customers (picked by CRM) -> campaign ->
# audience filtered by consent & frequency -> AI message approved/rejected ->
# exposure treatment vs control -> conversion & incremental revenue -> audit trail.

JOURNEY_STEPS = ("RISK_LIST", "CAMPAIGN", "AUDIENCE", "MESSAGE", "EXPOSURE", "RESULTS", "AUDIT")


def _journey_stage(campaign: dict[str, Any]) -> str:
    if campaign["status"] in ("LAUNCHED", "COMPLETED"):
        return "RESULTS"
    if campaign["status"] in ("SUBMITTED", "APPROVED"):
        return "EXPOSURE"
    if campaign["message_status"] in ("APPROVED", "MANUAL"):
        return "EXPOSURE"
    return "MESSAGE"


def get_campaign_journey(campaign_id: str) -> dict[str, Any]:
    with connection() as conn:
        campaign = _campaign_detail(conn, campaign_id)
        list_id = campaign.get("risk_list_id") or campaign["target"].get("risk_list_id")
        risk_list = None
        if list_id:
            risk_list = _risk_list(conn, list_id)
            risk_list.pop("customer_ids", None)
        trail = rows(conn, """
            SELECT * FROM audit_log
            WHERE (entity_type = 'campaign' AND entity_id = ?)
               OR (entity_type = 'risk_list' AND entity_id = ?)
               OR (entity_type = 'nba_batch' AND entity_id IN (?, ?))
            ORDER BY created_at, rowid""",
            [campaign_id, list_id or "", f"{campaign_id}:approve", f"{campaign_id}:launch"])
        rm = {r["status"]: r["n"] for r in rows(
            conn, "SELECT status, count(*) AS n FROM rm_tasks WHERE campaign_id = ? GROUP BY 1", [campaign_id])}
        rm_routed = conn.execute(
            "SELECT count(*) FROM campaign_audience WHERE campaign_id = ? AND arm = 'TREATMENT' "
            "AND recommended_channel = ?", (campaign_id, RM_CHANNEL)).fetchone()[0]
    for event in trail:
        event["detail"] = json.loads(event.pop("detail_json"))
    eligibility = next((e["detail"] for e in trail if e["action"] == "ELIGIBILITY_CHECKED"), None)
    results = (get_experiment_results(campaign_id)["data"]
               if campaign["status"] in ("LAUNCHED", "COMPLETED") else None)
    arms = {a["arm"]: a for a in campaign.get("arms", [])}
    exposure = {
        "treatment_customers": (arms.get("TREATMENT") or {}).get("customers", 0),
        "treatment_exposed": (arms.get("TREATMENT") or {}).get("executed", 0),
        "treatment_blocked": (arms.get("TREATMENT") or {}).get("blocked", 0),
        "control_customers": (arms.get("CONTROL") or {}).get("customers", 0),
        "control_exposed": (arms.get("CONTROL") or {}).get("executed", 0),
        "rm_routed": rm_routed,
        "rm_tasks": sum(rm.values()),
        "rm_open": rm.get("OPEN", 0),
        "rm_contacted": rm.get("CONTACTED", 0),
        "quiet_hours_now": in_quiet_hours(),
        "quiet_hours": f"{QUIET_START_HOUR:02d}:00-{QUIET_END_HOUR:02d}:00 WIB",
    }
    data = {"campaign": campaign, "risk_list": risk_list, "eligibility": eligibility,
            "exposure": exposure, "results": results, "trail": trail,
            "steps": list(JOURNEY_STEPS), "stage": _journey_stage(campaign)}
    return {"success": True, "data": data,
            "message": "One retention session: CRM list to campaign, message, exposure, results and audit.",
            "status": "OK"}


def list_journeys() -> dict[str, Any]:
    """Campaigns that started from a CRM at-risk list, newest first (light rows)."""
    with connection() as conn:
        items = rows(conn, """
            SELECT campaign_id, name, status, message_status, risk_list_id, control_share,
                   created_at, updated_at, launched_at
            FROM campaigns WHERE source = 'CRM_RISK_LIST' ORDER BY created_at DESC""", [])
    return {"success": True, "data": {"items": items, "total": len(items)},
            "message": "Retention sessions started from CRM at-risk lists.", "status": "OK"}


# ---------------------------------------------------------------- experiment results

def _two_proportion(x1: int, n1: int, x2: int, n2: int) -> dict[str, Any]:
    if min(n1, n2) == 0:
        return {"z": None, "p_value": None}
    p1, p2 = x1 / n1, x2 / n2
    pooled = (x1 + x2) / (n1 + n2)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    if se == 0:
        return {"z": None, "p_value": None}
    z = (p1 - p2) / se
    return {"z": round(z, 4), "p_value": round(math.erfc(abs(z) / math.sqrt(2)), 6)}


def get_experiment_results(campaign_id: str) -> dict[str, Any]:
    with connection() as conn:
        campaign = _campaign(conn, campaign_id)
        audience = rows(conn, "SELECT decision_id, crm_customer_id, arm, recommended_channel FROM campaign_audience "
                              "WHERE campaign_id = ?", [campaign_id])
        adjustments = rows(conn, "SELECT customer_id, transaction_id, adjustment_amount FROM revenue_adjustments")
        executed = {r["decision_id"] for r in rows(conn,
                    "SELECT decision_id FROM nba_executions WHERE campaign_id = ? AND execution_status = 'EXECUTED'",
                    [campaign_id])}
    data_end = query_rows("SELECT max(transaction_date) AS d FROM transactions")[0]["d"]
    start, end = campaign["measurement_start"], campaign["measurement_end"]
    base = {"campaign_id": campaign_id, "name": campaign["name"], "status": campaign["status"],
            "control_share": campaign["control_share"], "random_seed": campaign["random_seed"],
            "measurement_start": start, "measurement_end": end,
            "data_available_until": data_end.isoformat() if data_end else None,
            "primary_metric": "Conversion = at least one completed transaction in the measurement window"}
    if not audience:
        return {"success": True, "data": {**base, "mode": "NOT_SUBMITTED", "arms": []},
                "message": "No frozen audience yet.", "status": "PARTIAL"}
    if not start or not end:
        return {"success": True, "data": {**base, "mode": "NOT_STARTED", "arms": []},
                "message": "Measurement window starts at launch.", "status": "PARTIAL"}
    start_d, end_d = date.fromisoformat(start), date.fromisoformat(end)
    created_d = datetime.fromisoformat(campaign["created_at"]).date()
    if data_end is None or start_d > data_end:
        mode = "AWAITING_DATA"
    elif created_d > start_d:
        mode = "BACKTEST"
    elif end_d > data_end:
        mode = "PARTIAL_DATA"
    else:
        mode = "LIVE"
    customers = [a["crm_customer_id"] for a in audience]
    tx = {r["customer_id"]: r for r in query_rows(
        """
        SELECT customer_id, count(DISTINCT transaction_id) AS transactions, sum(final_amount) AS revenue
        FROM transactions
        WHERE status = 'Completed' AND transaction_date BETWEEN CAST(? AS DATE) AND CAST(? AS DATE)
          AND list_contains(?, customer_id)
        GROUP BY customer_id
        """, [start, end, customers])}
    arms: dict[str, dict[str, Any]] = {}
    for a in audience:
        arm = arms.setdefault(a["arm"], {"arm": a["arm"], "customers": 0, "executed": 0,
                                          "converted": 0, "revenue": 0.0})
        arm["customers"] += 1
        arm["executed"] += 1 if a["decision_id"] in executed else 0
        t = tx.get(a["crm_customer_id"])
        if t:
            arm["converted"] += 1
            arm["revenue"] += float(t["revenue"] or 0)
    for arm in arms.values():
        n = arm["customers"]
        arm["conversion_rate"] = arm["converted"] / n if n else None
        arm["revenue_per_customer"] = arm["revenue"] / n if n else None
    # Refunds / cancellations recorded in the platform reduce revenue as a separate line (FR-ATR-003).
    in_window = {r["transaction_id"] for r in query_rows(
        "SELECT transaction_id FROM transactions WHERE transaction_date BETWEEN CAST(? AS DATE) AND CAST(? AS DATE) "
        "AND list_contains(?, customer_id)", [start, end, customers])} if adjustments else set()
    arm_of = {a["crm_customer_id"]: a["arm"] for a in audience}
    for arm in arms.values():
        arm["revenue_gross"] = arm["revenue"]
        arm["revenue_adjustment"] = 0.0
    for adj in adjustments:
        if adj["transaction_id"] in in_window and adj["customer_id"] in arm_of:
            arms[arm_of[adj["customer_id"]]]["revenue_adjustment"] += float(adj["adjustment_amount"])
    for arm in arms.values():
        arm["revenue"] = arm["revenue_gross"] - arm["revenue_adjustment"]
        n = arm["customers"]
        arm["revenue_per_customer"] = arm["revenue"] / n if n else None
        arm["observed_conversion_label"] = "Konversi teramati (observed): pelanggan grup ini yang bertransaksi di jendela ukur"
    balance = _balance_report(audience)
    t, c = arms.get("TREATMENT"), arms.get("CONTROL")
    comparison = None
    observed_only = not c or c["customers"] < MIN_CONTROL
    if t and c and t["customers"] and c["customers"] and not observed_only:
        comparison = {
            "conversion_lift_pp": (t["conversion_rate"] - c["conversion_rate"]) * 100,
            "revenue_per_customer_lift": t["revenue_per_customer"] - c["revenue_per_customer"],
            "incremental_revenue_estimate": (t["revenue_per_customer"] - c["revenue_per_customer"]) * t["customers"],
            **_two_proportion(t["converted"], t["customers"], c["converted"], c["customers"]),
        }
        comparison["significant_at_5pct"] = (
            comparison["p_value"] is not None and comparison["p_value"] < 0.05
        )
        p1, p2 = t["conversion_rate"], c["conversion_rate"]
        se = math.sqrt(p1 * (1 - p1) / t["customers"] + p2 * (1 - p2) / c["customers"])
        comparison["incremental_conversion_rate"] = p1 - p2
        comparison["incremental_conversion_ci95_pp"] = [round((p1 - p2 - 1.96 * se) * 100, 2),
                                                        round((p1 - p2 + 1.96 * se) * 100, 2)]
        comparison["incremental_label"] = ("Inkremental: selisih treatment dikurangi kontrol; satu-satunya angka "
                                           "yang boleh disebut dampak kampanye")
        comparison["revenue_basis"] = "Pendapatan kotor dikurangi refund tercatat; bukan laba"
    notes = {
        "AWAITING_DATA": "Transactions for the measurement window are not in the database yet. Results appear when new transaction data is loaded.",
        "BACKTEST": "The window starts before the campaign was created, so purchases happened before any action. Treat this only as a check that the arms were comparable (A/A check), not as campaign impact.",
        "PARTIAL_DATA": "The window is only partly covered by the available transactions.",
        "LIVE": "Treatment vs control on transactions after launch.",
    }
    return {"success": True,
            "data": {**base, "mode": mode, "mode_note": notes[mode], "arms": list(arms.values()),
                     "comparison": comparison, "balance": balance,
                     "measurement_label": "OBSERVED_ONLY" if observed_only else "INCREMENTAL",
                     "incremental_hidden_reason": (f"Grup kontrol kurang dari {MIN_CONTROL} pelanggan; angka inkremental "
                                                   "tidak dihitung, hanya konversi teramati.") if observed_only else None},
            "message": notes[mode], "status": "OK" if mode == "LIVE" else "PARTIAL"}


MIN_CONTROL = 30


def _balance_report(audience: list[dict[str, Any]]) -> dict[str, Any]:
    """Arm balance on CLV tier, lifecycle and channel (FR-EXP-001)."""
    profile = _risk_profile([a["crm_customer_id"] for a in audience])
    out: dict[str, Any] = {}
    for key, getter in (("clv_tier", lambda a: profile.get(a["crm_customer_id"], {}).get("clv_tier")),
                        ("lifecycle_status", lambda a: profile.get(a["crm_customer_id"], {}).get("lifecycle_status")),
                        ("channel", lambda a: a.get("recommended_channel"))):
        table: dict[str, dict[str, int]] = {}
        totals: dict[str, int] = {}
        for a in audience:
            value = getter(a) or "Tidak diketahui"
            table.setdefault(value, {}).setdefault(a["arm"], 0)
            table[value][a["arm"]] += 1
            totals[a["arm"]] = totals.get(a["arm"], 0) + 1
        out[key] = [{"value": v, **{arm: {"n": n, "share": n / totals[arm]} for arm, n in arms.items()}}
                    for v, arms in sorted(table.items())]
    return out


def list_experiments() -> dict[str, Any]:
    with connection() as conn:
        ids = [r["campaign_id"] for r in rows(conn, "SELECT campaign_id FROM campaigns WHERE control_share > 0 "
                                                    "AND status NOT IN ('CANCELLED') ORDER BY created_at DESC")]
    items = [get_experiment_results(cid)["data"] for cid in ids]
    return {"success": True, "data": {"items": items, "total": len(items)},
            "message": "Campaigns with a randomized control holdout.", "status": "OK"}


# ---------------------------------------------------------------- identity queue & propensity

def record_identity_queue_decision(*, review_id: str, decision: str, reason: str,
                                   user: AuthUser) -> dict[str, Any]:
    present = query_rows(
        "SELECT count(*) AS n FROM information_schema.tables "
        "WHERE table_schema = 'main' AND table_name = 'identity_review_queue'")[0]["n"]
    if not present or not query_rows("SELECT 1 FROM identity_review_queue WHERE review_id = ?", [review_id]):
        raise HTTPException(status_code=404, detail="Review item not found.")
    actor, role = _actor(user)
    with connection() as conn:
        event_id = audit(conn, entity_type="identity_review_queue", entity_id=review_id,
                         action=decision, actor_user_id=actor, actor_role=role,
                         detail={"reason": reason})
    return {"success": True, "data": {"event_id": event_id, "review_id": review_id, "decision": decision},
            "message": "Decision recorded in the audit log. Apply the merge in the next identity-resolution run; source data is not rewritten.",
            "status": "OK"}


def identity_queue_decisions() -> dict[str, dict[str, Any]]:
    with connection() as conn:
        items = rows(conn, """
            SELECT * FROM (
                SELECT *, row_number() OVER (PARTITION BY entity_id ORDER BY created_at DESC) rn
                FROM audit_log WHERE entity_type = 'identity_review_queue') WHERE rn = 1""")
    return {i["entity_id"]: {"decision": i["action"], "actor_user_id": i["actor_user_id"],
                              "created_at": i["created_at"], **json.loads(i["detail_json"])} for i in items}


PROPENSITY_MODELS = (
    # key, column, band column, registry type, description
    ("service_booking", "propensity_service_booking", "service_booking_band", "PROPENSITY_SERVICE_BOOKING",
     "Peluang booking layanan dalam 30 hari"),
    ("retail_purchase", "propensity_retail_purchase", "retail_purchase_band", "PROPENSITY_RETAIL_PURCHASE",
     "Peluang beli produk dalam 30 hari"),
)


def get_propensity_overview() -> dict[str, Any]:
    """The two propensity models hasil.duckdb uses (svc_booking_lr_v1, retail_purchase_lr_v1)."""
    if not _propensity_available():
        return {"success": True, "data": {"available": False}, "message": "propensity_scores not imported.",
                "status": "PARTIAL"}
    cols = {r["column_name"] for r in query_rows(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'propensity_scores'")}
    if "propensity_service_booking" not in cols:
        return {"success": True, "data": {"available": False,
                                          "reason": "hasil.duckdb lama: jalankan PERBARUI_APLIKASI.bat."},
                "message": "Propensity models not in this hasil.duckdb.", "status": "PARTIAL"}
    try:
        from services.governance_service import list_models

        registry = {m["model_type"]: m for m in list_models()["data"]["items"] if m["status"] == "ACTIVE"}
    except Exception:
        registry = {}
    as_of = query_rows("SELECT CAST(max(as_of_date) AS VARCHAR) AS d FROM propensity_scores")[0]["d"]
    has_lifecycle = query_rows(
        "SELECT count(*) AS n FROM information_schema.tables WHERE table_name = 'lifecycle_segments'")[0]["n"]
    try:      # judul dari artefak model yang dipakai database aktif (perusahaan dari menu Admin)
        art_titles = {r["artifact"]: json.loads(r["content_json"]).get("title")
                      for r in query_rows("SELECT artifact, content_json FROM model_artifacts")}
    except Exception:
        art_titles = {}
    title_key = {"service_booking": "svc_booking_model", "retail_purchase": "retail_purchase_model"}
    models = []
    for key, col, band_col, mtype, text in PROPENSITY_MODELS:
        text = art_titles.get(title_key[key]) or text
        summary = query_rows(f"""
            SELECT count({col}) AS scored, (SELECT count(*) FROM crm_customers) - count({col}) AS not_scored,
                   round(avg({col}), 4) AS avg_score
            FROM propensity_scores""")[0]
        bands = query_rows(f"""
            SELECT {band_col} AS band, count(*) AS customers, round(avg({col}), 4) AS avg_score,
                   round(min({col}), 4) AS min_score
            FROM propensity_scores WHERE {col} IS NOT NULL GROUP BY 1 ORDER BY min_score DESC""")
        distribution = query_rows(f"""
            SELECT floor({col} * 10) / 10 AS bucket, count(*) AS customers
            FROM propensity_scores WHERE {col} IS NOT NULL GROUP BY 1 ORDER BY 1""")
        by_lifecycle = query_rows(f"""
            SELECT l.lifecycle_status, count(p.{col}) AS customers, round(avg(p.{col}), 4) AS avg_score
            FROM propensity_scores p JOIN lifecycle_segments l USING (golden_customer_id)
            WHERE p.{col} IS NOT NULL GROUP BY 1 ORDER BY avg_score DESC""") if has_lifecycle else []
        reg = registry.get(mtype, {})
        metrics = ((reg.get("evidence") or {}).get("evaluation") or {}).get("metrics") or {}
        models.append({"key": key, "title": text, "model_id": reg.get("model_id"), "status": reg.get("status"),
                       "roc_auc": metrics.get("roc_auc"), "pr_auc": metrics.get("pr_auc"),
                       **summary, "bands": bands, "distribution": distribution, "by_lifecycle": by_lifecycle})
    return {"success": True,
            "data": {"available": True, "as_of_date": as_of, "models": models,
                     "band_rule": ("Band berdasarkan nilai skor: LOW ≤ 30%, MEDIUM 30–50%, HIGH 50–70%, VERY_HIGH > 70%."
                                   if art_titles else
                                   "Band berdasarkan peringkat skor: VERY_HIGH = 10% teratas, HIGH = 10–30%, "
                                   "MEDIUM = 30–60%, LOW = sisanya (sama dengan model di AI Governance)."),
                     "note": "Skor dipakai NBA untuk memilih aksi (pengingat beli ulang, saran booking, tawaran upsell). "
                             "Pelanggan yang di luar populasi aktif tidak diskor."},
            "message": "Propensity score overview.", "status": "OK"}


# ---------------------------------------------------------------- CRM risk list -> Marketing campaign
#
# Flagship flow: CRM selects at-risk customers and hands the list to Marketing
# -> Marketing checks consent and contact frequency -> creates the campaign ->
# generates a message draft -> a person approves or rejects the draft (nothing
# is sent automatically) -> submit splits treatment vs control -> approval by
# another role -> launch -> conversion and incremental revenue -> audit trail.

CHANNEL_ORDER = ("WhatsApp", "Email", "SMS", "Push Notification")
RISK_LIST_MAX = 2000


def _best_channel(row: dict[str, Any], preferred: str | None = None) -> str:
    """Preferred channel if the customer opted in, else the first opted-in channel."""
    def consented(channel: str) -> bool:
        return row.get("consent_records") == 1 and row.get(CONSENT_FIELDS[channel]) is True

    for channel in ([preferred] if preferred in CONSENT_FIELDS else []) + [
            row.get("recommended_channel")] + list(CHANNEL_ORDER):
        if channel in CONSENT_FIELDS and consented(channel):
            return channel
    return preferred if preferred in CONSENT_FIELDS else "WhatsApp"


def _risk_list(conn, list_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM risk_lists WHERE list_id = ?", (list_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Risk list not found.")
    item = dict(row)
    item["customer_ids"] = json.loads(item.pop("customers_json"))
    item["criteria"] = json.loads(item.pop("criteria_json"))
    item["customers"] = len(item["customer_ids"])
    return item


def _risk_profile(customer_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Churn probability, CLV and lifecycle per CRM customer for display."""
    if not customer_ids:
        return {}
    present = {r["table_name"] for r in query_rows(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'")}
    clv = ("LEFT JOIN golden_customer_map m ON m.crm_customer_id = c.customer_id "
           "LEFT JOIN clv_scores k ON k.golden_customer_id = m.golden_customer_id "
           "LEFT JOIN lifecycle_segments l ON l.golden_customer_id = m.golden_customer_id"
           if {"golden_customer_map", "clv_scores", "lifecycle_segments"} <= present else "")
    cols = ("m.golden_customer_id, k.clv, k.tier AS clv_tier, l.lifecycle_status" if clv
            else "NULL AS golden_customer_id, NULL AS clv, NULL AS clv_tier, NULL AS lifecycle_status")
    found = query_rows(f"""
        SELECT c.customer_id, c.full_name AS customer_name, ch.churn_prob, {cols}
        FROM crm_customers c
        LEFT JOIN dataset_churn_predicted ch ON ch.customer_id = c.customer_id
        {clv}
        WHERE list_contains(?, c.customer_id)""", [customer_ids])
    out = {r["customer_id"]: r for r in found}
    try:  # a merged Golden ID shows its rescored values (customer_360 / insights use the same)
        from golden_ids import get_golden_customer_id_map
        from services import insights_service, rescore_service

        goldens = get_golden_customer_id_map(list(out))
        rescored = rescore_service.latest(sorted(set(goldens.values())))
        for cid, row in out.items():
            r = rescored.get(goldens.get(cid))
            if r is not None:
                v = insights_service.legacy_view(r)
                row.update({"golden_customer_id": goldens[cid], "churn_prob": v["churn_prob"], "clv": v["clv"],
                            "clv_tier": v["clv_tier"], "lifecycle_status": v["lifecycle_status"]})
    except Exception:
        pass
    return out


def create_risk_list(payload: dict[str, Any], *, user: AuthUser) -> dict[str, Any]:
    actor, role = _actor(user)
    with connection() as conn:
        existing = conn.execute("SELECT list_id FROM risk_lists WHERE request_id = ?",
                                (payload["request_id"],)).fetchone()
        if existing is not None:
            return {"success": True, "data": _risk_list(conn, existing["list_id"]),
                    "message": "Replayed.", "status": "OK"}
    from services import governance_service as governance

    criteria: dict[str, Any] = {}
    ids = list(dict.fromkeys(payload.get("customer_ids") or []))
    sim = governance.simulation_date()
    valid_until = date.fromisoformat(governance.prediction_date()) + timedelta(days=governance.SCORE_VALID_DAYS)
    if sim > valid_until:
        raise HTTPException(status_code=409, detail=f"SCORE_EXPIRED: skor churn berlaku sampai {valid_until}.")
    if not ids and not governance.churn_model_available():
        # FR-MON-002: with the churn model suspended the platform falls back to rules only.
        fallback = query_rows("SELECT customer_id FROM dataset_churn_predicted WHERE recency > 90 "
                              "ORDER BY recency DESC, customer_id LIMIT ?", [int(payload.get("top_n") or 200)])
        busy = store.campaign_membership([r["customer_id"] for r in fallback])
        ids = [r["customer_id"] for r in fallback if r["customer_id"] not in busy]
        criteria = {"rule": "RULE_ONLY: model churn ditangguhkan; recency > 90 hari", "model_unavailable": True}
    filters = {"top_n": payload.get("top_n"), "min_churn_prob": payload.get("min_churn_prob"),
               "lifecycle_status": payload.get("lifecycle_status")}
    if not ids:
        top_n = int(payload.get("top_n") or 200)
        min_prob = float(payload.get("min_churn_prob") if payload.get("min_churn_prob") is not None else 0.7)
        rows_, skipped = select_risk_candidates(top_n, min_prob, payload.get("lifecycle_status"))
        ids = [r["customer_id"] for r in rows_]
        criteria = {"rule": "highest churn_prob first, not already in an active campaign",
                    "top_n": top_n, "min_churn_prob": min_prob, "lifecycle_status": payload.get("lifecycle_status"),
                    "skipped_in_active_campaign": skipped}
    else:
        criteria = {"rule": "selected by CRM user from the filtered candidates",
                    "filters": {k: v for k, v in filters.items() if v not in (None, "")}}
    if not ids:
        raise HTTPException(status_code=409, detail="No customer matches the risk criteria.")
    if len(ids) > RISK_LIST_MAX:
        raise HTTPException(status_code=422, detail=f"A risk list holds at most {RISK_LIST_MAX} customers.")
    known = set(_risk_profile(ids))
    unknown = [i for i in ids if i not in known]
    if unknown:
        raise HTTPException(status_code=404, detail=f"Unknown customer IDs: {unknown[:5]}")
    list_id = "RSK-" + hashlib.sha256(payload["request_id"].encode()).hexdigest()[:10].upper()
    with connection() as conn:
        conn.execute("INSERT INTO risk_lists VALUES (?, ?, ?, ?, ?, ?, 'OPEN', NULL, ?, ?, ?)",
                     (list_id, payload["request_id"], payload["name"], payload.get("note"),
                      json.dumps(ids), json.dumps(criteria), actor, role, now_iso()))
        audit(conn, entity_type="risk_list", entity_id=list_id, action="SENT_TO_MARKETING",
              actor_user_id=actor, actor_role=role,
              detail={"name": payload["name"], "customers": len(ids), "criteria": criteria})
        data = _risk_list(conn, list_id)
    return {"success": True, "data": data,
            "message": f"{len(ids)} at-risk customers sent to Marketing.", "status": "OK"}


def select_risk_candidates(top_n: int, min_prob: float,
                           lifecycle: str | None, search: str | None = None) -> tuple[list[dict[str, Any]], int]:
    """Top N customers by churn probability >= min_prob (optionally one lifecycle stage),
    skipping customers already in an active campaign. Used by both the preview and the send."""
    from services import insights_service

    out: list[dict[str, Any]] = []
    offset, skipped = 0, 0
    filters = {"lifecycle_status": lifecycle} if lifecycle else {}
    while len(out) < top_n:
        picked = insights_service.customers(filters=filters, search=search, sort="churn", limit=1000,
                                            offset=offset, where_extra=f"churn_prob >= {float(min_prob):.4f}")
        batch = picked["items"]
        if not batch:
            break
        busy = store.campaign_membership([r["customer_id"] for r in batch])
        for r in batch:  # count only the busy customers passed over before the list was full
            if len(out) >= top_n:
                break
            if r["customer_id"] in busy:
                skipped += 1
            else:
                out.append(r)
        offset += 1000
    return out, skipped


def preview_risk_candidates(top_n: int, min_prob: float, lifecycle: str | None,
                            search: str | None = None) -> dict[str, Any]:
    rows_, skipped = select_risk_candidates(top_n, min_prob, lifecycle, search)
    return {"success": True,
            "data": {"items": rows_, "total": len(rows_), "requested": top_n, "min_churn_prob": min_prob,
                     "lifecycle_status": lifecycle, "search": search, "skipped_in_active_campaign": skipped},
            "message": f"{len(rows_)} candidate(s) match the filter.", "status": "OK"}


def campaign_membership(customer_ids: list[str]) -> dict[str, Any]:
    return {"success": True, "data": {"in_campaign": store.campaign_membership(customer_ids)},
            "message": "Customers already in a submitted, approved or launched campaign.", "status": "OK"}


def list_risk_lists(status: str | None = None) -> dict[str, Any]:
    with connection() as conn:
        where, params = ("WHERE status = ?", [status]) if status else ("", [])
        ids = [r["list_id"] for r in rows(conn, f"SELECT list_id FROM risk_lists {where} "
                                                "ORDER BY created_at DESC", params)]
        items = [_risk_list(conn, i) for i in ids]
    for item in items:
        profile = _risk_profile(item["customer_ids"])
        probs = [float(p["churn_prob"]) for p in profile.values() if p["churn_prob"] is not None]
        clv = [float(p["clv"]) for p in profile.values() if p["clv"] is not None]
        item["avg_churn_prob"] = sum(probs) / len(probs) if probs else None
        item["clv_total"] = sum(clv) if clv else None
        item.pop("customer_ids")
    return {"success": True, "data": {"items": items, "total": len(items)},
            "message": "At-risk customer lists handed from CRM to Marketing.", "status": "OK"}


def risk_list_eligibility(list_id: str, *, preferred_channel: str | None = None,
                          now: datetime | None = None, include_rows: bool = True) -> dict[str, Any]:
    """Consent, open complaint, held-out and frequency checks before any message is drafted."""
    _nba_available()
    with connection() as conn:
        item = _risk_list(conn, list_id)
    ids = item["customer_ids"]
    decisions = _fetch_decisions(" WHERE list_contains(?, d.crm_customer_id)", [ids])
    rows_ = [{**d, "selected_action": "RETENTION_OUTREACH",
              "recommended_channel": _best_channel(d, preferred_channel)} for d in decisions]
    policy = evaluate_policy(rows_, now=now)
    executed = {did for did, items in store.executions_for([d["decision_id"] for d in rows_]).items()
                if any(e["execution_status"] == "EXECUTED" for e in items)}
    profile = _risk_profile(ids)
    result_rows, blocked_by = [], {}
    for d in rows_:
        p = policy[d["decision_id"]]
        # Quiet hours decide *when* to launch, not *who* is eligible.
        reasons = [c for c in p["blocked_by"] if c != "CHANNEL_TIME"]
        if d["decision_id"] in executed:
            reasons.append("ALREADY_CONTACTED")
        for r in reasons:
            blocked_by[r] = blocked_by.get(r, 0) + 1
        info = profile.get(d["crm_customer_id"], {})
        result_rows.append({
            "crm_customer_id": d["crm_customer_id"], "golden_customer_id": d["golden_customer_id"],
            "customer_name": info.get("customer_name"), "churn_prob": info.get("churn_prob"),
            "clv": info.get("clv"), "lifecycle_status": info.get("lifecycle_status") or d["lifecycle_status"],
            "channel": d["recommended_channel"], "eligible": not reasons, "blocked_by": reasons,
            "checks": [c for c in p["checks"] if c["check"] != "CHANNEL_TIME"],
        })
    result_rows.sort(key=lambda r: (not r["eligible"], -(r["churn_prob"] or 0)))
    eligible = [r for r in result_rows if r["eligible"]]
    channels: dict[str, int] = {}
    for r in eligible:
        channels[r["channel"]] = channels.get(r["channel"], 0) + 1
    data = {"list_id": list_id, "name": item["name"], "status": item["status"],
            "campaign_id": item["campaign_id"], "customers": len(ids), "checked": len(result_rows),
            "eligible": len(eligible), "blocked": len(result_rows) - len(eligible),
            "blocked_by": blocked_by, "eligible_channels": channels,
            "rules": [r for r in _policy_rules() if r["check"] != "CHANNEL_TIME"]}
    if include_rows:
        data["rows"] = result_rows
    data["eligible_ids"] = [r["crm_customer_id"] for r in eligible]
    return data


def create_campaign_from_risk_list(payload: dict[str, Any], *, user: AuthUser) -> dict[str, Any]:
    with connection() as conn:
        existing = conn.execute("SELECT campaign_id FROM campaigns WHERE request_id = ?",
                                (payload["request_id"],)).fetchone()
        if existing is not None:
            return {"success": True, "data": _campaign_detail(conn, existing["campaign_id"]),
                    "message": "Replayed.", "status": "OK"}
        item = _risk_list(conn, payload["list_id"])
    if item["status"] != "OPEN":
        raise HTTPException(status_code=409, detail=f"Risk list is {item['status']} (campaign {item['campaign_id']}).")
    check = risk_list_eligibility(payload["list_id"], preferred_channel=payload.get("preferred_channel"),
                                  include_rows=False)
    if not check["eligible"]:
        raise HTTPException(status_code=409, detail="No customer in the list passes consent and frequency checks.")
    target = {"crm_customer_ids": check["eligible_ids"], "selected_action": "RETENTION_OUTREACH",
              "preferred_channel": payload.get("preferred_channel"), "risk_list_id": payload["list_id"]}
    facts = {k: payload.get(k) for k in (*FACT_FIELDS, "offer_item_id")}
    facts["offer_name"] = facts.get("offer_name") or payload.get("offer")
    _validate_facts(facts)
    created = create_campaign({
        "request_id": payload["request_id"],
        "name": payload.get("name") or f"Retensi — {item['name']}",
        "objective": payload.get("objective") or "Mengaktifkan kembali pelanggan berisiko churn tinggi",
        "message": None, "offer": facts["offer_name"], "target": target,
        "max_audience": len(check["eligible_ids"]), "control_share": payload["control_share"],
        "random_seed": payload["random_seed"], "measurement_start": payload.get("measurement_start"),
        "measurement_end": payload.get("measurement_end"), "source": "CRM_RISK_LIST",
        "risk_list_id": payload["list_id"],
    }, user=user)
    campaign_id = created["data"]["campaign_id"]
    # Record the consent/frequency filter right after the campaign exists, so the
    # audit trail reads in FRD order: list -> campaign -> filtered audience -> message.
    actor, role = _actor(user)
    with connection() as conn:
        conn.execute("UPDATE risk_lists SET status = 'USED', campaign_id = ? WHERE list_id = ?",
                     (campaign_id, payload["list_id"]))
        audit(conn, entity_type="campaign", entity_id=campaign_id, action="ELIGIBILITY_CHECKED",
              actor_user_id=actor, actor_role=role,
              detail={"risk_list_id": payload["list_id"], "customers": check["customers"],
                      "eligible": check["eligible"], "blocked_by": check["blocked_by"]})
        audit(conn, entity_type="risk_list", entity_id=payload["list_id"], action="USED_BY_CAMPAIGN",
              actor_user_id=actor, actor_role=role, detail={"campaign_id": campaign_id})
    set_fact_package(campaign_id, facts, user=user, allow_incomplete=True)
    # First draft is prepared right away so Marketing sees it on the card; it is only a draft
    # (AI_DRAFT) and still has to be approved or rejected by a person before submission.
    try:
        generate_message(campaign_id, tone=None, user=user)
    except HTTPException:
        pass  # e.g. FACTS_INCOMPLETE: Marketing completes the fact package and generates manually.
    with connection() as conn:
        data = _campaign_detail(conn, campaign_id)
    return {"success": True, "data": {**data, "eligibility": {k: v for k, v in check.items() if k != "eligible_ids"}},
            "message": f"Campaign draft created for {check['eligible']} eligible customers "
                       f"({check['blocked']} excluded by consent/frequency/complaint).",
            "status": "OK"}


# ------------------------------------------------ message draft (AI nudge)
#
# The draft is produced by a template generator that reads the campaign and its
# audience (objective, offer, lifecycle, CLV tier, churn level, channel). No
# external language model is called and nothing is sent: a person must approve
# or reject the draft before the campaign can be submitted.

TONES = ("empati", "manfaat", "urgensi")


def _audience_stats(campaign: dict[str, Any]) -> dict[str, Any]:
    ids = campaign["target"].get("crm_customer_ids")
    if ids is None:
        where, params = _target_where(campaign["target"])
        sample = _fetch_decisions(where, params, order="d.expected_value DESC, d.golden_customer_id",
                                  limit=min(campaign["max_audience"], 2000))
        ids = [s["crm_customer_id"] for s in sample]
    profile = _risk_profile(ids)
    def top(key: str) -> str | None:
        counts: dict[str, int] = {}
        for p in profile.values():
            if p.get(key):
                counts[p[key]] = counts.get(p[key], 0) + 1
        return max(counts, key=counts.get) if counts else None
    probs = [float(p["churn_prob"]) for p in profile.values() if p["churn_prob"] is not None]
    return {"customers": len(ids), "avg_churn_prob": sum(probs) / len(probs) if probs else None,
            "top_lifecycle": top("lifecycle_status"), "top_clv_tier": top("clv_tier"),
            **_membership_mix(ids),
            "channel": campaign["target"].get("preferred_channel") or campaign["target"].get("recommended_channel") or "WhatsApp"}


def _membership_mix(ids: list[str]) -> dict[str, Any]:
    """Membership validity of the audience (same rolling rule as the Membership page).

    The draft may only say "membership segera berakhir" when that is true for most of
    the audience; otherwise the urgency comes from the offer's own validity."""
    from services.insights_service import EXPIRING_DAYS, MEMBERSHIP_DAYS
    if not ids:
        return {"membership_expiring_share": 0.0, "membership_expired_share": 0.0}
    row = query_rows(f"""
        WITH cutoff AS (SELECT max(transaction_date) AS d FROM transactions),
        last AS (
            SELECT customer_id, max(transaction_date) AS last_date FROM transactions
            WHERE status = 'Completed' AND list_contains(?, customer_id) GROUP BY 1)
        SELECT count(*) FILTER (WHERE left_days BETWEEN 0 AND {EXPIRING_DAYS}) AS expiring,
               count(*) FILTER (WHERE left_days < 0) AS expired
        FROM (SELECT date_diff('day', (SELECT d FROM cutoff),
                     CAST(last_date + INTERVAL {MEMBERSHIP_DAYS} DAY AS DATE)) AS left_days FROM last)""",
        [ids])[0]
    n = len(ids)
    return {"membership_expiring_share": int(row["expiring"] or 0) / n,
            "membership_expired_share": int(row["expired"] or 0) / n}


def _draft_variants(campaign: dict[str, Any], stats: dict[str, Any]) -> list[dict[str, Any]]:
    facts = _facts(campaign) or {}
    if facts.get("offer_name") and facts.get("discount_pct") is not None:
        offer = f"{facts['offer_name']} diskon {float(facts['discount_pct']):g}%"
    else:
        offer = campaign.get("offer") or "voucher treatment"
    validity = (f" Berlaku {facts['valid_days']} hari di {facts['branch_scope']}; {facts['terms']}."
                if facts.get("valid_days") and facts.get("branch_scope") and facts.get("terms") else "")
    short = stats["channel"] in ("SMS", "Push Notification")
    opt_out = " Balas STOP untuk berhenti." if stats["channel"] in ("WhatsApp", "SMS") else ""
    tier = stats.get("top_clv_tier")
    high_value = tier and str(tier).lower().startswith(("high", "tinggi", "platinum", "gold"))
    churn = stats.get("avg_churn_prob") or 0
    # Membership wording only when true for most of the audience (see _membership_mix).
    membership_claim_ok = (stats.get("membership_expiring_share") or 0) >= 0.5
    until = f" hanya {facts['valid_days']} hari" if facts.get("valid_days") else " untuk waktu terbatas"
    drafts = {
        "empati": (f"Halo {{nama}}, sudah lama kami tidak bertemu. Ada {offer} untuk kunjungan Anda "
                   f"berikutnya.{validity}{opt_out}"),
        "manfaat": (f"Halo {{nama}}, {'sebagai pelanggan prioritas, ' if high_value else ''}Anda punya "
                    f"{offer} yang siap dipakai untuk treatment atau produk pilihan Anda.{validity}{opt_out}"),
        "urgensi": (f"Halo {{nama}}, masa aktif membership Anda segera berakhir. Aktifkan kembali dengan satu "
                    f"transaksi dan dapatkan {offer}.{validity}{opt_out}") if membership_claim_ok else
                   (f"Halo {{nama}}, {offer} khusus untuk Anda{'' if validity else until}. Jangan sampai terlewat.{validity}{opt_out}"),
    }
    if short:
        drafts = {
            "empati": f"{{nama}}, kami rindu Anda! Pakai {offer} di kunjungan berikutnya.{opt_out}",
            "manfaat": f"{{nama}}, {offer} menunggu Anda di cabang terdekat.{opt_out}",
            "urgensi": (f"{{nama}}, membership hampir berakhir. Transaksi sekarang, dapat {offer}.{opt_out}"
                        if membership_claim_ok else f"{{nama}}, {offer}{until}. Pakai sekarang!{opt_out}"),
        }
    recommended = "urgensi" if churn >= 0.85 else "manfaat" if high_value else "empati"
    why = {
        "empati": "Nada hangat untuk pelanggan yang lama tidak datang.",
        "manfaat": "Menonjolkan nilai penawaran; cocok untuk tier CLV tinggi.",
        "urgensi": ("Batas waktu jelas; cocok untuk risiko churn sangat tinggi. "
                    + ("Mayoritas audiens membership-nya hampir habis." if membership_claim_ok else
                       f"Tidak menyebut membership: hanya {stats.get('membership_expiring_share', 0):.0%} audiens "
                       "yang membership-nya hampir habis, jadi batas waktunya dari masa berlaku penawaran.")),
    }
    return [{"tone": tone, "text": drafts[tone], "reason": why[tone], "recommended": tone == recommended,
             "characters": len(drafts[tone])} for tone in TONES]


def generate_message(campaign_id: str, *, tone: str | None, user: AuthUser) -> dict[str, Any]:
    with connection() as conn:
        campaign = _campaign(conn, campaign_id)
    if campaign["status"] not in ("DRAFT", "REJECTED"):
        raise HTTPException(status_code=409, detail="The message can only change while the campaign is a draft.")
    facts = _facts(campaign)
    missing = _missing_facts(facts)
    actor, role = _actor(user)
    if missing:
        with connection() as conn:
            audit(conn, entity_type="campaign", entity_id=campaign_id, action="MESSAGE_FACTS_INCOMPLETE",
                  actor_user_id=actor, actor_role=role, detail={"missing": missing})
        raise HTTPException(status_code=409, detail=f"FACTS_INCOMPLETE: lengkapi fact package ({', '.join(missing)}).")
    _incentive_ok(campaign_id)
    _nba_available()
    stats = _audience_stats(campaign)
    variants = _draft_variants(campaign, stats)
    chosen = next((v for v in variants if v["tone"] == tone), None) or next(v for v in variants if v["recommended"])
    blocked = guardrail_terms(chosen["text"], facts)
    with connection() as conn:
        version = _add_message_version(conn, campaign_id, chosen["text"],
                                       "BLOCKED" if blocked else "GENERATED_DRAFT",
                                       f"AI_TEMPLATE:{chosen['tone']}", facts, blocked, actor, role)
        conn.execute(
            "UPDATE campaigns SET message = ?, message_status = 'AI_DRAFT', message_source = ?, message_version = ?, "
            "message_variants_json = ?, message_reviewed_by = NULL, message_reviewed_at = NULL, "
            "message_review_comment = NULL, updated_at = ? WHERE campaign_id = ?",
            (chosen["text"], f"AI_TEMPLATE:{chosen['tone']}", version, json.dumps(variants), now_iso(), campaign_id))
        audit(conn, entity_type="campaign", entity_id=campaign_id,
              action="MESSAGE_BLOCKED_BY_GUARDRAIL" if blocked else "MESSAGE_DRAFTED",
              actor_user_id=actor, actor_role=role,
              detail={"tone": chosen["tone"], "version": version, "audience": stats, "sent": False,
                      "generator": "template-v1 (tanpa LLM eksternal)", "fact_package": facts, "blocked_terms": blocked})
        data = _campaign_detail(conn, campaign_id)
    return {"success": True, "data": {**data, "audience_stats": stats},
            "message": "Draft generated from the approved facts. It is not sent; approve or reject it.", "status": "OK"}


def review_message(campaign_id: str, *, approve: bool, comment: str, message: str | None,
                   user: AuthUser) -> dict[str, Any]:
    actor, role = _actor(user)
    with connection() as conn:
        campaign = _campaign(conn, campaign_id)
        if campaign["status"] not in ("DRAFT", "REJECTED"):
            raise HTTPException(status_code=409, detail="The message can only change while the campaign is a draft.")
        if campaign["message_status"] == "NONE" and not message:
            raise HTTPException(status_code=409, detail="Generate or write a message first.")
        text = message or campaign["message"]
        edited = bool(message) and message != campaign["message"]
        facts = _facts(campaign)
        blocked = guardrail_terms(text, facts)
        if edited:
            _add_message_version(conn, campaign_id, text, "BLOCKED" if blocked else "DRAFT", "HUMAN_EDIT", facts,
                                 blocked, actor, role)
            audit(conn, entity_type="campaign", entity_id=campaign_id, action="MESSAGE_EDITED",
                  actor_user_id=actor, actor_role=role, detail={"blocked_terms": blocked})
        if approve and blocked:
            if not edited:
                _add_message_version(conn, campaign_id, text, "BLOCKED", "HUMAN_REVIEW", facts, blocked, actor, role)
            audit(conn, entity_type="campaign", entity_id=campaign_id, action="MESSAGE_BLOCKED_BY_GUARDRAIL",
                  actor_user_id=actor, actor_role=role, detail={"blocked_terms": blocked})
    if approve and blocked:
        # The blocked attempt stays on record; the error is raised after the commit.
        raise HTTPException(status_code=409,
                            detail=f"Pesan tidak bisa disetujui, melanggar guardrail: {', '.join(blocked)}.")
    with connection() as conn:
        status = "APPROVED" if approve else "REJECTED"
        version = _add_message_version(conn, campaign_id, text, status, "HUMAN_REVIEW", facts, blocked,
                                       actor, role, review_note=comment)
        conn.execute(
            "UPDATE campaigns SET message = ?, message_status = ?, message_version = ?, message_reviewed_by = ?, "
            "message_reviewed_at = ?, message_review_comment = ?, updated_at = ? WHERE campaign_id = ?",
            (text, status, version, actor, now_iso(), comment, now_iso(), campaign_id))
        audit(conn, entity_type="campaign", entity_id=campaign_id, action=f"MESSAGE_{status}",
              actor_user_id=actor, actor_role=role,
              detail={"comment": comment, "edited_by_user": edited, "version": version,
                      "source": campaign["message_source"]})
        data = _campaign_detail(conn, campaign_id)
    return {"success": True, "data": data,
            "message": f"Message version {version} approved; the campaign can be submitted." if approve
            else "Message rejected; generate a new draft or edit it.", "status": "OK"}


# ------------------------------------------------ fact package, guardrails, incentive

FACT_FIELDS = ("offer_name", "discount_pct", "valid_days", "branch_scope", "terms")
INCENTIVE_AUTO_MAX, INCENTIVE_HARD_MAX = 20.0, 30.0
ESCALATION_DAYS = 7
PROHIBITED_CLAIMS = ("menyembuhkan", "sembuh", "dijamin", "jaminan hasil", "pasti berhasil", "100%", "permanen",
                     "terapi", "obat", "klinis terbukti", "terbukti secara klinis", "bebas risiko", "tanpa efek samping",
                     "diagnosis", "medis")


def _facts(campaign: dict[str, Any]) -> dict[str, Any] | None:
    facts = campaign.get("fact_package")
    if facts is None and campaign.get("fact_package_json"):
        facts = json.loads(campaign["fact_package_json"])
    return facts


def _missing_facts(facts: dict[str, Any] | None) -> list[str]:
    facts = facts or {}
    return [f for f in FACT_FIELDS if facts.get(f) in (None, "")]


def offer_catalog() -> dict[str, Any]:
    """Items Marketing may offer: the Product team's catalogue, active and in stock only."""
    from services.product_catalog_service import catalog

    data = catalog(search=None, item_type=None)["data"]
    items = [{k: i[k] for k in ("item_id", "item_type", "name", "category", "price", "stock", "stock_status")}
             for i in data["items"] if i["recommendable"]]
    items.sort(key=lambda i: (i["item_type"] != "SERVICE", i["category"], i["name"]))
    return {"success": True, "data": {"items": items, "excluded": len(data["items"]) - len(items),
                                      "rule": data.get("rule")},
            "message": "Penawaran yang boleh dipakai campaign: item aktif dengan stok tersedia (diatur tim Product).",
            "status": "OK"}


def _offer_item(item_id: str) -> dict[str, Any]:
    from services.product_catalog_service import catalog

    found = next((i for i in catalog(search=None, item_type=None)["data"]["items"] if i["item_id"] == item_id), None)
    if found is None:
        raise HTTPException(status_code=422, detail=f"OFFER_NOT_IN_CATALOG: {item_id} tidak ada di katalog Product.")
    return found


def _offer_problem(item: dict[str, Any]) -> str | None:
    if not item["is_active"]:
        return f"{item['item_id']} {item['name']} dinonaktifkan oleh tim Product"
    if item["stock_status"] == "OUT_OF_STOCK":
        return f"{item['item_id']} {item['name']} stoknya habis"
    return None


def _apply_offer_item(facts: dict[str, Any]) -> None:
    """An offer picked from the catalogue must be available; its catalogue name becomes the offer text."""
    item_id = facts.get("offer_item_id")
    if not item_id:
        return
    item = _offer_item(item_id)
    problem = _offer_problem(item)
    if problem:
        raise HTTPException(status_code=422, detail=f"OFFER_NOT_AVAILABLE: {problem}; pilih penawaran lain.")
    facts["offer_name"] = item["name"]
    facts["offer_category"] = item["category"]


def check_offer_available(campaign_id: str, *, point: str, user: AuthUser) -> None:
    """Before approval and launch: the catalogue item behind the offer must still be offerable."""
    with connection() as conn:
        campaign = _campaign(conn, campaign_id)
    facts = _facts(campaign) or {}
    if not facts.get("offer_item_id"):
        return
    problem = _offer_problem(_offer_item(facts["offer_item_id"]))
    if problem:
        actor, role = _actor(user)
        with connection() as conn:
            audit(conn, entity_type="campaign", entity_id=campaign_id, action="OFFER_BLOCKED",
                  actor_user_id=actor, actor_role=role,
                  detail={"point": point, "offer_item_id": facts["offer_item_id"], "reason": problem})
        raise HTTPException(status_code=409, detail=(
            f"OFFER_NOT_AVAILABLE: {problem}. Campaign tidak bisa {'disetujui' if point == 'APPROVAL' else 'diluncurkan'}; "
            "ganti penawaran di fact package (campaign perlu kembali ke draf) atau minta Product mengaktifkannya."))


def _validate_facts(facts: dict[str, Any]) -> None:
    _apply_offer_item(facts)
    pct = facts.get("discount_pct")
    if pct is not None and (float(pct) < 0 or float(pct) > INCENTIVE_HARD_MAX):
        raise HTTPException(status_code=422, detail=f"Diskon maksimum global {INCENTIVE_HARD_MAX:g}%.")
    if facts.get("valid_days") is not None and not 1 <= int(facts["valid_days"]) <= 90:
        raise HTTPException(status_code=422, detail="valid_days must be 1-90.")


def guardrail_terms(text: str | None, facts: dict[str, Any] | None) -> list[str]:
    """Prohibited claims, restricted attributes, and percentages not in the fact package."""
    import re
    from restricted_terms import find_restricted
    from services.governance_service import restricted_terms

    lowered = (text or "").casefold()
    found = [f"klaim terlarang: {t}" for t in PROHIBITED_CLAIMS
             if re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", lowered)]
    found += [f"atribut terbatas: {t}" for t in find_restricted(text or "", restricted_terms())]
    allowed = {f"{float(facts['discount_pct']):g}"} if facts and facts.get("discount_pct") is not None else set()
    for pct in (re.findall(r"(\d+(?:[.,]\d+)?)\s*%", text or "") if facts else []):
        if f"{float(pct.replace(',', '.')):g}" not in allowed and f"{pct}%" != "100%":
            found.append(f"angka di luar fact package: {pct}%")
    return found


def _add_message_version(conn, campaign_id: str, content: str, status: str, source: str,
                         facts: dict[str, Any] | None, blocked: list[str], actor: str, role: str,
                         review_note: str | None = None) -> int:
    version = (conn.execute("SELECT max(version) FROM campaign_messages WHERE campaign_id = ?",
                            (campaign_id,)).fetchone()[0] or 0) + 1
    reviewed = status in ("APPROVED", "REJECTED")
    conn.execute("INSERT INTO campaign_messages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (campaign_id, version, content, status, source, json.dumps(facts), json.dumps(blocked),
                  actor, role, now_iso(), actor if reviewed else None, now_iso() if reviewed else None, review_note))
    return version


def _expire_escalation(conn, esc: dict[str, Any]) -> dict[str, Any]:
    if esc["status"] == "PENDING" and esc["expires_at"] < now_iso():
        conn.execute("UPDATE incentive_escalations SET status = 'EXPIRED' WHERE campaign_id = ?", (esc["campaign_id"],))
        audit(conn, entity_type="campaign", entity_id=esc["campaign_id"], action="INCENTIVE_EXPIRED",
              actor_user_id="system", actor_role="system", detail={"discount_pct": esc["discount_pct"]})
        esc = {**esc, "status": "EXPIRED"}
    return esc


def _incentive_ok(campaign_id: str) -> None:
    with connection() as conn:
        found = rows(conn, "SELECT * FROM incentive_escalations WHERE campaign_id = ?", [campaign_id])
        if found:
            esc = _expire_escalation(conn, found[0])
            if esc["status"] != "APPROVED":
                raise HTTPException(status_code=409, detail=(
                    f"INCENTIVE_NOT_APPROVED: diskon {esc['discount_pct']:g}% melebihi batas otomatis "
                    f"{INCENTIVE_AUTO_MAX:g}% dan berstatus {esc['status']}. Minta persetujuan atau turunkan diskon."))


def set_fact_package(campaign_id: str, facts: dict[str, Any], *, user: AuthUser,
                     allow_incomplete: bool = True) -> dict[str, Any]:
    from services.governance_service import check_restricted

    actor, role = _actor(user)
    facts = {k: facts.get(k) for k in (*FACT_FIELDS, "offer_item_id")}
    _validate_facts(facts)
    text = " ".join(str(facts[k]) for k in FACT_FIELDS if facts.get(k) is not None)
    found = check_restricted(text, point="MESSAGE_GENERATION", user=user, entity=campaign_id)
    if found:
        raise HTTPException(status_code=422, detail=f"Fact package memakai atribut terbatas: {', '.join(found)}.")
    with connection() as conn:
        campaign = _campaign(conn, campaign_id)
        if campaign["status"] not in ("DRAFT", "REJECTED"):
            raise HTTPException(status_code=409, detail="Fact package can only change while the campaign is a draft.")
        reset = campaign["message_status"] in ("AI_DRAFT", "APPROVED")
        conn.execute("UPDATE campaigns SET fact_package_json = ?, offer = ?, updated_at = ?"
                     + (", message_status = 'NONE'" if reset else "") + " WHERE campaign_id = ?",
                     (json.dumps(facts), facts.get("offer_name"), now_iso(), campaign_id))
        audit(conn, entity_type="campaign", entity_id=campaign_id, action="FACT_PACKAGE_SET",
              actor_user_id=actor, actor_role=role, detail={"facts": facts, "message_reset": reset})
        pct = facts.get("discount_pct")
        if pct is not None and float(pct) > INCENTIVE_AUTO_MAX:
            conn.execute("INSERT OR REPLACE INTO incentive_escalations VALUES (?, ?, 'PENDING', ?, ?, ?, ?, NULL, NULL, NULL, NULL)",
                         (campaign_id, float(pct), actor, role, now_iso(),
                          (datetime.now(timezone.utc) + timedelta(days=ESCALATION_DAYS)).isoformat()))
            audit(conn, entity_type="campaign", entity_id=campaign_id, action="INCENTIVE_ESCALATED",
                  actor_user_id=actor, actor_role=role, detail={"discount_pct": pct, "auto_max": INCENTIVE_AUTO_MAX})
        else:
            conn.execute("DELETE FROM incentive_escalations WHERE campaign_id = ?", (campaign_id,))
        data = _campaign_detail(conn, campaign_id)
    if not allow_incomplete and data["missing_facts"]:
        raise HTTPException(status_code=409, detail=f"FACTS_INCOMPLETE: {', '.join(data['missing_facts'])}")
    return {"success": True, "data": data, "message": "Fact package saved.", "status": "OK"}


def decide_incentive(campaign_id: str, *, approve: bool, note: str, user: AuthUser) -> dict[str, Any]:
    actor, role = _actor(user)
    with connection() as conn:
        found = rows(conn, "SELECT * FROM incentive_escalations WHERE campaign_id = ?", [campaign_id])
        if not found:
            raise HTTPException(status_code=404, detail="No incentive escalation for this campaign.")
        esc = _expire_escalation(conn, found[0])
        if esc["status"] != "PENDING":
            raise HTTPException(status_code=409, detail=f"Escalation is {esc['status']}.")
        if role == esc["requested_role"]:
            raise HTTPException(status_code=403, detail="Penyetuju insentif harus berbeda dari pengaju.")
        status = "APPROVED" if approve else "REJECTED"
        conn.execute("UPDATE incentive_escalations SET status = ?, decided_by = ?, decided_role = ?, decided_at = ?, "
                     "note = ? WHERE campaign_id = ?", (status, actor, role, now_iso(), note, campaign_id))
        audit(conn, entity_type="campaign", entity_id=campaign_id, action=f"INCENTIVE_{status}",
              actor_user_id=actor, actor_role=role, detail={"discount_pct": esc["discount_pct"], "note": note})
        data = _campaign_detail(conn, campaign_id)
    return {"success": True, "data": data, "message": f"Incentive {status.lower()}.", "status": "OK"}


# ------------------------------------------------ human override (FR-NBA-005)

OVERRIDE_REASONS = ("CUSTOMER_REQUEST", "CS_CONTEXT", "STRATEGY_CHANGE", "DATA_ISSUE", "OTHER")


def override_decision(decision_id: str, payload: dict[str, Any], *, user: AuthUser) -> dict[str, Any]:
    _nba_available()
    actor, role = _actor(user)
    with connection() as conn:
        replay = rows(conn, "SELECT * FROM decision_overrides WHERE request_id = ?", [payload["request_id"]])
    if replay:
        return {"success": True, "data": replay[0], "message": "Replayed.", "status": "OK"}
    decision = _decisions_by_id([decision_id]).get(decision_id)
    if not decision:
        raise HTTPException(status_code=404, detail="Decision not found.")
    if any(e["execution_status"] == "EXECUTED" for e in store.executions_for([decision_id]).get(decision_id, [])):
        raise HTTPException(status_code=409, detail="Executed decisions cannot be overridden.")
    new_action = payload["new_action"]
    new_channel = payload.get("new_channel") or decision["recommended_channel"]
    blocked: list[str] = []
    if new_action != "NO_ACTION":
        candidate = {**decision, "selected_action": new_action, "recommended_channel": new_channel}
        policy = evaluate_policy([candidate])[decision_id]
        blocked = [c for c in policy["blocked_by"] if c != "CHANNEL_TIME"]
    status = "REFUSED" if blocked else "APPLIED"
    override_id = "OVR-" + new_id()[:12].upper()
    with connection() as conn:
        conn.execute("INSERT INTO decision_overrides VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (override_id, payload["request_id"], decision_id,
                      decision.get("original_action", decision["selected_action"]),
                      decision.get("original_channel", decision["recommended_channel"]), new_action, new_channel,
                      payload["reason_code"], payload["note"], status, json.dumps(blocked), actor, role, now_iso()))
        audit(conn, entity_type="decision", entity_id=decision_id,
              action="DECISION_OVERRIDDEN" if status == "APPLIED" else "OVERRIDE_REFUSED",
              actor_user_id=actor, actor_role=role,
              detail={"override_id": override_id, "from": decision["selected_action"], "to": new_action,
                      "channel": new_channel, "reason_code": payload["reason_code"], "blocked_by": blocked})
    if blocked:
        raise HTTPException(status_code=409, detail=f"OVERRIDE_REFUSED: aksi diblokir oleh {', '.join(blocked)}.")
    return {"success": True, "data": {"override_id": override_id, "decision_id": decision_id, "status": status,
                                      "new_action": new_action, "new_channel": new_channel},
            "message": "Override recorded as a linked decision.", "status": "OK"}


def override_stats() -> dict[str, Any]:
    with connection() as conn:
        found = rows(conn, "SELECT status, count(*) AS n FROM decision_overrides GROUP BY status")
    return {r["status"]: r["n"] for r in found}


# ------------------------------------------------ audience log: who is treatment, who is control, who bought

def campaign_audience_log(campaign_id: str, *, arm: str | None, transacted: bool | None,
                          limit: int, offset: int) -> dict[str, Any]:
    with connection() as conn:
        campaign = _campaign(conn, campaign_id)
        audience = rows(conn, """
            SELECT a.crm_customer_id, a.golden_customer_id, a.arm, a.selected_action, a.recommended_channel,
                   e.execution_status, e.execution_timestamp
            FROM campaign_audience a
            LEFT JOIN nba_executions e ON e.decision_id = a.decision_id AND e.campaign_id = a.campaign_id
            WHERE a.campaign_id = ? ORDER BY a.arm DESC, a.crm_customer_id""", [campaign_id])
    if not audience:
        return {"success": True, "data": {"campaign_id": campaign_id, "items": [], "total": 0, "summary": []},
                "message": "Audience is frozen at submission.", "status": "PARTIAL"}
    start, end = campaign["measurement_start"], campaign["measurement_end"]
    ids = [a["crm_customer_id"] for a in audience]
    tx = {}
    if start and end:
        tx = {r["customer_id"]: r for r in query_rows("""
            SELECT customer_id, count(*) AS transactions, sum(final_amount) AS revenue, min(transaction_date) AS first_date
            FROM transactions WHERE status = 'Completed'
              AND transaction_date BETWEEN CAST(? AS DATE) AND CAST(? AS DATE) AND list_contains(?, customer_id)
            GROUP BY customer_id""", [start, end, ids])}
    names = {r["customer_id"]: r["full_name"] for r in query_rows(
        "SELECT customer_id, full_name FROM crm_customers WHERE list_contains(?, customer_id)", [ids])}
    items = []
    for a in audience:
        t = tx.get(a["crm_customer_id"])
        items.append({**a, "customer_name": names.get(a["crm_customer_id"]),
                      "contacted": a["execution_status"] == "EXECUTED",
                      "transacted": bool(t), "transactions": t["transactions"] if t else 0,
                      "revenue": float(t["revenue"]) if t else 0.0,
                      "first_transaction": t["first_date"].isoformat() if t else None})
    summary = []
    for name in ("TREATMENT", "CONTROL"):
        group = [i for i in items if i["arm"] == name]
        if group:
            buyers = sum(1 for i in group if i["transacted"])
            summary.append({"arm": name, "customers": len(group), "contacted": sum(1 for i in group if i["contacted"]),
                            "transacted": buyers, "transacted_rate": buyers / len(group),
                            "revenue": sum(i["revenue"] for i in group)})
    filtered = [i for i in items if (arm is None or i["arm"] == arm)
                and (transacted is None or i["transacted"] == transacted)]
    return {"success": True,
            "data": {"campaign_id": campaign_id, "measurement_start": start, "measurement_end": end,
                     "assigned_at": campaign.get("submitted_at"), "random_seed": campaign["random_seed"],
                     "summary": summary, "total": len(filtered), "items": filtered[offset:offset + limit],
                     "note": "Arm ditetapkan acak dengan seed saat diajukan (setelah pesan disetujui) dan tidak bisa diubah. "
                             "Kontrol tidak pernah dihubungi."},
            "message": "Audience log with transactions in the measurement window.", "status": "OK"}
