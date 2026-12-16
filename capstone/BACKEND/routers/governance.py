"""AI governance endpoints: models, drift, features, restricted attributes,
rules, data quality, access log, decision trace, identity merge, revenue
adjustments."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from auth_service import require_roles
from auth_store import AuthUser
from routers.common import ApiEnvelope
from services import governance_service as gov

router = APIRouter(prefix="/api/governance", tags=["AI Governance"])

ANY_ROLE = require_roles("crm", "marketing", "sales", "product", allow_demo_dashboard_access=True)
CRM_ONLY = require_roles("crm", allow_demo_dashboard_access=True, demo_allowed_roles=("crm",))
FINANCE = require_roles("sales", "crm", allow_demo_dashboard_access=True)

Purpose = Literal["CUSTOMER_SERVICE", "CAMPAIGN_REVIEW", "RETENTION_ANALYSIS", "AUDIT", "IDENTITY_REVIEW"]


class ModelRegisterRequest(BaseModel):
    model_type: Literal["CHURN", "PROPENSITY_REPEAT_BUY", "PROPENSITY_WINBACK", "PROPENSITY_HIGH_VALUE", "CLV",
                        "PROPENSITY_SERVICE_BOOKING", "PROPENSITY_RETAIL_PURCHASE", "RFM", "LIFECYCLE", "NBA_RULES"]
    version: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9._-]+$")
    algorithm: str = Field(min_length=3, max_length=200)
    outcome_window_days: int | None = Field(default=None, ge=1, le=365)
    copy_evidence_from: str | None = None
    evidence: dict[str, Any] | None = None


class ReasonRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class FeatureRequest(BaseModel):
    feature_name: str = Field(min_length=2, max_length=80, pattern=r"^[a-z][a-z0-9_]*$")
    dtype: Literal["INTEGER", "DOUBLE", "BOOLEAN", "VARCHAR"]
    definition: str = Field(min_length=5, max_length=500)
    data_source: str = Field(min_length=3, max_length=300)
    calculation: str = Field(min_length=3, max_length=500)
    time_window: str = Field(min_length=3, max_length=200)
    missing_treatment: str = Field(min_length=3, max_length=200)
    allowed_use: Literal["MODEL", "RULE", "BOTH"] = "MODEL"


class RestrictedRequest(BaseModel):
    term: str = Field(min_length=2, max_length=60)
    category: str = Field(min_length=2, max_length=60)


class TextCheckRequest(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    point: Literal["INGESTION", "FEATURE_DEFINITION", "RULE_DEFINITION", "MESSAGE_GENERATION"]


class RuleRequest(BaseModel):
    rule_id: str = Field(min_length=3, max_length=60, pattern=r"^[A-Z][A-Z0-9_]*$")
    rule_type: Literal["ELIGIBILITY", "EXCLUSION", "CONTACT_POLICY"]
    scope: str = Field(min_length=3, max_length=60)
    condition_text: str = Field(min_length=3, max_length=500)
    reason_code: str = Field(min_length=3, max_length=60)


class AckRequest(BaseModel):
    metric: str = Field(min_length=3, max_length=80)
    reason: str = Field(min_length=5, max_length=500)


class MergeRequest(BaseModel):
    request_id: UUID
    surviving_id: str = Field(min_length=3, max_length=40)
    absorbed_id: str = Field(min_length=3, max_length=40)
    reason: str = Field(min_length=5, max_length=500)


class IdentityResolveRequest(BaseModel):
    decision: Literal["SAME_PERSON", "DIFFERENT_PERSON"]
    target_golden_id: str | None = Field(default=None, max_length=40)
    reason: str = Field(min_length=5, max_length=500)


class AdjustmentRequest(BaseModel):
    request_id: UUID
    transaction_id: str = Field(min_length=3, max_length=60)
    amount: float = Field(gt=0)
    reason: Literal["REFUND", "CANCELLATION", "PARTIAL_REFUND"]


@router.get("/models", response_model=ApiEnvelope, dependencies=[Depends(ANY_ROLE)])
def models() -> dict[str, Any]:
    return gov.list_models()


@router.post("/models", response_model=ApiEnvelope)
def register_model(body: ModelRegisterRequest, user: AuthUser = Depends(ANY_ROLE)) -> dict[str, Any]:
    return gov.register_model(body.model_dump(), user=user)


@router.post("/models/{model_id}/{action}", response_model=ApiEnvelope)
def transition_model(model_id: str, action: Literal["submit", "promote", "reject", "suspend", "retire"],
                     body: ReasonRequest, user: AuthUser = Depends(ANY_ROLE)) -> dict[str, Any]:
    return gov.transition_model(model_id, action=action, reason=body.reason, user=user)


@router.get("/explainability", response_model=ApiEnvelope, dependencies=[Depends(ANY_ROLE)])
def explainability() -> dict[str, Any]:
    return gov.explainability()


@router.get("/drift", response_model=ApiEnvelope, dependencies=[Depends(ANY_ROLE)])
def drift() -> dict[str, Any]:
    return gov.drift_report()


@router.post("/drift/run", response_model=ApiEnvelope)
def run_drift(user: AuthUser = Depends(ANY_ROLE)) -> dict[str, Any]:
    return gov.run_monitoring(user=user)


@router.get("/features", response_model=ApiEnvelope, dependencies=[Depends(ANY_ROLE)])
def features() -> dict[str, Any]:
    return gov.list_features()


@router.post("/features", response_model=ApiEnvelope)
def create_feature(body: FeatureRequest, user: AuthUser = Depends(ANY_ROLE)) -> dict[str, Any]:
    return gov.create_feature_version(body.model_dump(), user=user)


@router.post("/features/{feature_name}/{version}/activate", response_model=ApiEnvelope)
def activate_feature(feature_name: str, version: int, user: AuthUser = Depends(ANY_ROLE)) -> dict[str, Any]:
    return gov.activate_feature(feature_name, version, user=user)


@router.post("/features/leakage-test", response_model=ApiEnvelope)
def leakage_test(user: AuthUser = Depends(ANY_ROLE)) -> dict[str, Any]:
    return gov.run_leakage_test(user=user)


@router.get("/restricted", response_model=ApiEnvelope, dependencies=[Depends(ANY_ROLE)])
def restricted() -> dict[str, Any]:
    return gov.list_restricted()


@router.post("/restricted", response_model=ApiEnvelope)
def add_restricted(body: RestrictedRequest, user: AuthUser = Depends(ANY_ROLE)) -> dict[str, Any]:
    return gov.add_restricted(body.term, body.category, user=user)


@router.post("/restricted/check", response_model=ApiEnvelope)
def check_restricted(body: TextCheckRequest, user: AuthUser = Depends(ANY_ROLE)) -> dict[str, Any]:
    return gov.check_text(body.text, point=body.point, user=user)


@router.get("/rules", response_model=ApiEnvelope, dependencies=[Depends(ANY_ROLE)])
def rules() -> dict[str, Any]:
    return gov.list_rules()


@router.post("/rules", response_model=ApiEnvelope)
def create_rule(body: RuleRequest, user: AuthUser = Depends(ANY_ROLE)) -> dict[str, Any]:
    return gov.create_rule(body.model_dump(), user=user)


@router.get("/data-quality", response_model=ApiEnvelope, dependencies=[Depends(ANY_ROLE)])
def data_quality() -> dict[str, Any]:
    return gov.quality_report()


@router.post("/data-quality/acknowledge", response_model=ApiEnvelope)
def acknowledge(body: AckRequest, user: AuthUser = Depends(ANY_ROLE)) -> dict[str, Any]:
    return gov.acknowledge_quality(body.metric, body.reason, user=user)


@router.get("/access-log", response_model=ApiEnvelope, dependencies=[Depends(ANY_ROLE)])
def access_log(customer_id: str | None = Query(default=None, max_length=40),
               limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
    return gov.access_log(customer_id, limit)


@router.get("/customers/{customer_id}/prediction", response_model=ApiEnvelope, dependencies=[Depends(ANY_ROLE)])
def prediction(customer_id: str) -> dict[str, Any]:
    return gov.prediction_for(customer_id)


@router.get("/customers/{customer_id}/trace", response_model=ApiEnvelope)
def trace(customer_id: str, purpose: Purpose = Query(default="AUDIT"),
          user: AuthUser = Depends(ANY_ROLE)) -> dict[str, Any]:
    return gov.decision_trace(customer_id, user=user, purpose=purpose)


@router.get("/identity/pending", response_model=ApiEnvelope, dependencies=[Depends(ANY_ROLE)])
def identity_pending(user: AuthUser = Depends(ANY_ROLE)) -> dict[str, Any]:
    from config import PUBLIC_DEMO
    show_contact = str(getattr(user, "role", "")).upper() == "CRM" and not PUBLIC_DEMO
    return gov.pending_identities(show_contact=show_contact)


@router.post("/identity/pending/{review_id}/resolve", response_model=ApiEnvelope)
def identity_resolve(review_id: str, body: IdentityResolveRequest, user: AuthUser = Depends(CRM_ONLY)) -> dict[str, Any]:
    return gov.resolve_identity(review_id, body.model_dump(), user=user)


@router.get("/identity/merges", response_model=ApiEnvelope, dependencies=[Depends(ANY_ROLE)])
def merges() -> dict[str, Any]:
    return gov.list_merges()


@router.post("/identity/merge", response_model=ApiEnvelope)
def merge(body: MergeRequest, user: AuthUser = Depends(CRM_ONLY)) -> dict[str, Any]:
    payload = body.model_dump()
    payload["request_id"] = str(body.request_id)
    return gov.merge_identities(payload, user=user)


@router.post("/identity/merges/{merge_id}/unmerge", response_model=ApiEnvelope)
def unmerge(merge_id: str, body: ReasonRequest, user: AuthUser = Depends(CRM_ONLY)) -> dict[str, Any]:
    return gov.unmerge_identities(merge_id, body.reason, user=user)


@router.post("/revenue/adjustments", response_model=ApiEnvelope)
def adjustment(body: AdjustmentRequest, user: AuthUser = Depends(FINANCE)) -> dict[str, Any]:
    payload = body.model_dump()
    payload["request_id"] = str(body.request_id)
    return gov.record_adjustment(payload, user=user)
