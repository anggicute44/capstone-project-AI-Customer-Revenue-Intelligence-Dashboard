"""Decision workflow endpoints: NBA approval/execution/outcome, campaigns,
experiments, propensity, and the workflow audit log."""

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query

from auth_service import require_roles
from auth_store import AuthUser
from routers.common import ApiEnvelope
from schemas.workflow import (
    CampaignCloseRequest,
    CampaignCreateRequest,
    CampaignReviewRequest,
    CampaignTarget,
    CustomerIdsRequest,
    DecisionExecuteRequest,
    DecisionReviewRequest,
    IdentityQueueDecisionRequest,
    FactPackageRequest,
    IncentiveDecisionRequest,
    MessageGenerateRequest,
    OverrideRequest,
    MessageReviewRequest,
    OutcomeRequest,
    RiskCampaignCreateRequest,
    RiskListCreateRequest,
    RmTaskUpdateRequest,
)
from services import decision_workflow_service as workflow

router = APIRouter(prefix="/api/workflow", tags=["Decision workflow"])
# Local demo sessions (START_VTEKI.bat) are allowed with the same role limits.
READ = require_roles("crm", "marketing", allow_demo_dashboard_access=True)
CRM_WRITE = require_roles("crm", allow_demo_dashboard_access=True, demo_allowed_roles=("crm",))
# CRM only picks the at-risk customers and hands the list over. Everything after
# that (campaign, consent/frequency filter, message, approval, launch, results)
# runs in Marketing; the campaign approver is a second Marketing reviewer.
CAMPAIGN_WRITE = require_roles("marketing", allow_demo_dashboard_access=True)
CAMPAIGN_REVIEW = require_roles("marketing", allow_demo_dashboard_access=True)
# Discounts above the automatic limit still need a different role's sign-off.
INCENTIVE_REVIEW = require_roles("crm", "marketing", allow_demo_dashboard_access=True)
ALL_ROLES = require_roles("marketing", "crm", "sales", "product", allow_demo_dashboard_access=True)
# Sales / RM call queue: the RM (Sales role) records each call; CRM and Marketing may read it.
RM_READ = require_roles("sales", "crm", "marketing", allow_demo_dashboard_access=True)
RM_WRITE = require_roles("sales", allow_demo_dashboard_access=True)
WorkflowStatus = Literal["PENDING", "APPROVED", "REJECTED", "EXECUTED"]


def _target(
    selected_action: str | None = Query(default=None, max_length=40),
    recommended_channel: str | None = Query(default=None, max_length=50),
    lifecycle_status: str | None = Query(default=None, max_length=50),
    clv_tier: str | None = Query(default=None, max_length=20),
    reason_code: str | None = Query(default=None, max_length=60),
    search: str | None = Query(default=None, max_length=100),
) -> dict[str, Any]:
    return {
        "selected_action": selected_action,
        "recommended_channel": recommended_channel,
        "lifecycle_status": lifecycle_status,
        "clv_tier": clv_tier,
        "reason_code": reason_code,
        "search": search,
    }


@router.get("/funnel", response_model=ApiEnvelope, dependencies=[Depends(READ)])
def funnel() -> dict[str, Any]:
    return workflow.get_funnel()


@router.get("/nba/queue", response_model=ApiEnvelope, dependencies=[Depends(READ)])
def nba_queue(
    target: dict[str, Any] = Depends(_target),
    workflow_status: WorkflowStatus | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return workflow.get_queue(target=target, workflow_status=workflow_status, limit=limit, offset=offset)


@router.post("/nba/review", response_model=ApiEnvelope)
def nba_review(body: DecisionReviewRequest, user: AuthUser = Depends(CRM_WRITE)) -> dict[str, Any]:
    return workflow.review_decisions(
        decision_ids=body.decision_ids, status=body.status, reason=body.reason,
        request_id=str(body.request_id), user=user,
    )


@router.post("/nba/execute", response_model=ApiEnvelope)
def nba_execute(body: DecisionExecuteRequest, user: AuthUser = Depends(CRM_WRITE)) -> dict[str, Any]:
    return workflow.execute_decisions(
        decision_ids=body.decision_ids, request_id=str(body.request_id), user=user,
    )


@router.post("/nba/decisions/{decision_id}/outcome", response_model=ApiEnvelope)
def nba_outcome(decision_id: str, body: OutcomeRequest, user: AuthUser = Depends(CRM_WRITE)) -> dict[str, Any]:
    return workflow.record_outcome(
        decision_id=decision_id, outcome_status=body.outcome_status, request_id=str(body.request_id),
        related_transaction_id=body.related_transaction_id, actual_revenue=body.actual_revenue,
        notes=body.notes, user=user,
    )


@router.get("/nba/decisions/{decision_id}", response_model=ApiEnvelope, dependencies=[Depends(READ)])
def nba_tracking(decision_id: str) -> dict[str, Any]:
    return {"success": True, "data": workflow.get_decision_tracking(decision_id),
            "message": "Approval, execution, outcome, and campaign history.", "status": "OK"}


@router.get("/audit", response_model=ApiEnvelope, dependencies=[Depends(READ)])
def audit_log(
    entity_type: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return workflow.get_audit_log(entity_type=entity_type, limit=limit, offset=offset)


@router.post("/campaigns/preview", response_model=ApiEnvelope, dependencies=[Depends(READ)])
def campaign_preview(target: CampaignTarget, max_audience: int = Query(default=1000, ge=1, le=20000)) -> dict[str, Any]:
    return {"success": True, "data": workflow.preview_audience(target.model_dump(exclude_none=True), max_audience),
            "message": "Audience preview from NBA decisions; policy evaluated on a sample.", "status": "OK"}


@router.get("/campaigns", response_model=ApiEnvelope, dependencies=[Depends(READ)])
def campaigns(status: str | None = Query(default=None, max_length=20)) -> dict[str, Any]:
    return workflow.list_campaigns(status=status)


@router.post("/campaigns", response_model=ApiEnvelope)
def create_campaign(body: CampaignCreateRequest, user: AuthUser = Depends(CAMPAIGN_WRITE)) -> dict[str, Any]:
    payload = body.model_dump()
    payload["request_id"] = str(body.request_id)
    payload["target"] = body.target.model_dump(exclude_none=True)
    for key in ("measurement_start", "measurement_end"):
        payload[key] = payload[key].isoformat() if payload[key] else None
    return workflow.create_campaign(payload, user=user)


@router.get("/journeys", response_model=ApiEnvelope, dependencies=[Depends(CAMPAIGN_WRITE)])
def journeys() -> dict[str, Any]:
    return workflow.list_journeys()


@router.get("/campaigns/{campaign_id}/journey", response_model=ApiEnvelope, dependencies=[Depends(CAMPAIGN_WRITE)])
def campaign_journey(campaign_id: str) -> dict[str, Any]:
    return workflow.get_campaign_journey(campaign_id)


@router.get("/campaigns/{campaign_id}", response_model=ApiEnvelope, dependencies=[Depends(READ)])
def campaign(campaign_id: str) -> dict[str, Any]:
    return workflow.get_campaign(campaign_id)


@router.post("/campaigns/{campaign_id}/submit", response_model=ApiEnvelope)
def submit_campaign(campaign_id: str, user: AuthUser = Depends(CAMPAIGN_WRITE)) -> dict[str, Any]:
    return workflow.submit_campaign(campaign_id, user=user)


@router.post("/campaigns/{campaign_id}/review", response_model=ApiEnvelope)
def review_campaign(campaign_id: str, body: CampaignReviewRequest, user: AuthUser = Depends(CAMPAIGN_REVIEW)) -> dict[str, Any]:
    return workflow.review_campaign(campaign_id, approve=body.approve, comment=body.comment, user=user,
                                    reviewer_name=body.reviewer_name)


@router.post("/campaigns/{campaign_id}/launch", response_model=ApiEnvelope)
def launch_campaign(campaign_id: str, user: AuthUser = Depends(CAMPAIGN_WRITE)) -> dict[str, Any]:
    return workflow.launch_campaign(campaign_id, user=user)


@router.post("/campaigns/{campaign_id}/close", response_model=ApiEnvelope)
def close_campaign(campaign_id: str, body: CampaignCloseRequest, user: AuthUser = Depends(CAMPAIGN_WRITE)) -> dict[str, Any]:
    return workflow.close_campaign(campaign_id, to_status=body.status, comment=body.comment, user=user)


@router.post("/risk-lists", response_model=ApiEnvelope)
def create_risk_list(body: RiskListCreateRequest, user: AuthUser = Depends(CRM_WRITE)) -> dict[str, Any]:
    payload = body.model_dump()
    payload["request_id"] = str(body.request_id)
    return workflow.create_risk_list(payload, user=user)


@router.get("/risk-lists/preview", response_model=ApiEnvelope, dependencies=[Depends(READ)])
def risk_list_preview(top_n: int = Query(default=10, ge=1, le=2000),
                      min_churn_prob: float = Query(default=0.7, ge=0, le=1),
                      lifecycle_status: str | None = Query(default=None, max_length=60),
                      search: str | None = Query(default=None, max_length=80)) -> dict[str, Any]:
    return workflow.preview_risk_candidates(top_n, min_churn_prob, lifecycle_status or None,
                                            (search or "").strip() or None)


@router.get("/risk-lists", response_model=ApiEnvelope, dependencies=[Depends(READ)])
def risk_lists(status: Literal["OPEN", "USED", "CLOSED"] | None = Query(default=None)) -> dict[str, Any]:
    return workflow.list_risk_lists(status)


@router.post("/campaign-membership", response_model=ApiEnvelope, dependencies=[Depends(READ)])
def campaign_membership(body: CustomerIdsRequest) -> dict[str, Any]:
    return workflow.campaign_membership(body.customer_ids)


@router.get("/risk-lists/{list_id}/eligibility", response_model=ApiEnvelope, dependencies=[Depends(READ)])
def risk_list_eligibility(
    list_id: str,
    preferred_channel: Literal["WhatsApp", "Email", "SMS", "Push Notification"] | None = Query(default="WhatsApp"),
) -> dict[str, Any]:
    data = workflow.risk_list_eligibility(list_id, preferred_channel=preferred_channel)
    data.pop("eligible_ids", None)
    return {"success": True, "data": data,
            "message": "Consent, complaint, holdout and frequency checks (quiet hours are checked at launch).",
            "status": "OK"}


@router.post("/campaigns/from-risk-list", response_model=ApiEnvelope)
def campaign_from_risk_list(body: RiskCampaignCreateRequest, user: AuthUser = Depends(CAMPAIGN_WRITE)) -> dict[str, Any]:
    payload = body.model_dump()
    payload["request_id"] = str(body.request_id)
    for key in ("measurement_start", "measurement_end"):
        payload[key] = payload[key].isoformat() if payload[key] else None
    return workflow.create_campaign_from_risk_list(payload, user=user)


@router.get("/campaigns/{campaign_id}/audience", response_model=ApiEnvelope, dependencies=[Depends(READ)])
def campaign_audience(campaign_id: str,
                      arm: Literal["TREATMENT", "CONTROL"] | None = Query(default=None),
                      transacted: bool | None = Query(default=None),
                      limit: int = Query(default=50, ge=1, le=5000),
                      offset: int = Query(default=0, ge=0)) -> dict[str, Any]:
    return workflow.campaign_audience_log(campaign_id, arm=arm, transacted=transacted, limit=limit, offset=offset)


@router.get("/offer-catalog", response_model=ApiEnvelope, dependencies=[Depends(CAMPAIGN_WRITE)])
def offer_catalog() -> dict[str, Any]:
    return workflow.offer_catalog()


@router.post("/campaigns/{campaign_id}/fact-package", response_model=ApiEnvelope)
def set_fact_package(campaign_id: str, body: FactPackageRequest,
                     user: AuthUser = Depends(CAMPAIGN_WRITE)) -> dict[str, Any]:
    return workflow.set_fact_package(campaign_id, body.model_dump(), user=user)


@router.post("/campaigns/{campaign_id}/incentive", response_model=ApiEnvelope)
def decide_incentive(campaign_id: str, body: IncentiveDecisionRequest,
                     user: AuthUser = Depends(INCENTIVE_REVIEW)) -> dict[str, Any]:
    return workflow.decide_incentive(campaign_id, approve=body.approve, note=body.note, user=user)


@router.post("/decisions/{decision_id}/override", response_model=ApiEnvelope)
def override_decision(decision_id: str, body: OverrideRequest, user: AuthUser = Depends(CRM_WRITE)) -> dict[str, Any]:
    payload = body.model_dump()
    payload["request_id"] = str(body.request_id)
    return workflow.override_decision(decision_id, payload, user=user)


@router.post("/campaigns/{campaign_id}/message/generate", response_model=ApiEnvelope)
def generate_message(campaign_id: str, body: MessageGenerateRequest,
                     user: AuthUser = Depends(CAMPAIGN_WRITE)) -> dict[str, Any]:
    return workflow.generate_message(campaign_id, tone=body.tone, user=user)


@router.post("/campaigns/{campaign_id}/message/review", response_model=ApiEnvelope)
def review_message(campaign_id: str, body: MessageReviewRequest,
                   user: AuthUser = Depends(CAMPAIGN_WRITE)) -> dict[str, Any]:
    return workflow.review_message(campaign_id, approve=body.approve, comment=body.comment,
                                   message=body.message, user=user)


@router.get("/experiments", response_model=ApiEnvelope, dependencies=[Depends(READ)])
def experiments() -> dict[str, Any]:
    return workflow.list_experiments()


@router.get("/experiments/{campaign_id}", response_model=ApiEnvelope, dependencies=[Depends(READ)])
def experiment(campaign_id: str) -> dict[str, Any]:
    return workflow.get_experiment_results(campaign_id)


@router.get("/propensity", response_model=ApiEnvelope, dependencies=[Depends(ALL_ROLES)])
def propensity() -> dict[str, Any]:
    return workflow.get_propensity_overview()


@router.post("/identity-queue/{review_id}", response_model=ApiEnvelope)
def identity_queue_decision(review_id: str, body: IdentityQueueDecisionRequest,
                            user: AuthUser = Depends(CRM_WRITE)) -> dict[str, Any]:
    return workflow.record_identity_queue_decision(
        review_id=review_id, decision=body.decision, reason=body.reason, user=user)


@router.get("/rm-tasks", response_model=ApiEnvelope, dependencies=[Depends(RM_READ)])
def rm_tasks(status: Literal["OPEN", "NO_ANSWER", "CONTACTED"] | None = Query(default=None),
             campaign_id: str | None = Query(default=None, max_length=40),
             limit: int = Query(default=50, ge=1, le=200),
             offset: int = Query(default=0, ge=0)) -> dict[str, Any]:
    return workflow.list_rm_tasks(status=status, campaign_id=campaign_id, limit=limit, offset=offset)


@router.post("/rm-tasks/{task_id}", response_model=ApiEnvelope)
def update_rm_task(task_id: str, body: RmTaskUpdateRequest, user: AuthUser = Depends(RM_WRITE)) -> dict[str, Any]:
    return workflow.update_rm_task(task_id, status=body.status, result=body.result, note=body.note, user=user)
