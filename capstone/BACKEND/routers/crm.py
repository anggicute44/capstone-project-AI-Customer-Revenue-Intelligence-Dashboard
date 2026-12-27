"""CRM dashboard endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from auth_service import require_roles
from auth_store import AuthUser
from routers.common import ApiEnvelope, DateRange, validated_date_range
from schemas.identity_resolution import IdentityManualDecisionRequest, IdentityReviewRequest
from services import (
    crm_service,
    customer_360_service,
    identity_frd_service,
    identity_resolution_service,
    nba_decisions_service,
    rescore_service,
)

router = APIRouter(prefix="/api/crm", tags=["CRM"])
CUSTOMER_READ_ROLES = ("marketing", "crm", "sales", "product")
CUSTOMER_READ_ACCESS = require_roles(
    *CUSTOMER_READ_ROLES,
    allow_demo_dashboard_access=True,
    demo_allowed_roles=CUSTOMER_READ_ROLES,
)


@router.get(
    "/overview",
    response_model=ApiEnvelope,
    dependencies=[
        Depends(require_roles("crm", allow_demo_dashboard_access=True))
    ],
)
def overview() -> dict[str, Any]:
    return crm_service.get_overview()


@router.get(
    "/churn",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def churn() -> dict[str, Any]:
    return crm_service.get_churn()


@router.get(
    "/clv",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def clv() -> dict[str, Any]:
    return crm_service.get_clv()


@router.get(
    "/customer-analysis",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_analysis(
    dates: DateRange = Depends(validated_date_range),
) -> dict[str, Any]:
    return crm_service.get_customer_analysis(dates)


@router.get(
    "/customer-lifecycle",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_lifecycle() -> dict[str, Any]:
    return crm_service.get_customer_lifecycle()


@router.get(
    "/customer-segmentation",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_segmentation() -> dict[str, Any]:
    return crm_service.get_customer_segmentation()


@router.get(
    "/branch-intelligence",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def branch_intelligence() -> dict[str, Any]:
    return crm_service.get_branch_intelligence()


@router.get(
    "/action-review-queue",
    response_model=ApiEnvelope,
    dependencies=[
        Depends(require_roles("crm", allow_demo_dashboard_access=True))
    ],
)
def action_review_queue(
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=25, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return crm_service.get_action_review_queue(
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/membership-renewal",
    response_model=ApiEnvelope,
    dependencies=[
        Depends(require_roles("crm", allow_demo_dashboard_access=True))
    ],
)
def membership_renewal(
    search: str | None = Query(default=None, max_length=100),
    membership_status: str | None = Query(
        default=None,
        pattern="^(Active|Inactive)$",
    ),
    renewal_opportunity: str = Query(
        default="ALL",
        pattern="^(ALL|AVAILABLE|NOT_AVAILABLE)$",
    ),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    dates: DateRange = Depends(validated_date_range),
) -> dict[str, Any]:
    return crm_service.get_membership_renewal(
        search=search,
        membership_status=membership_status,
        expiry_start=dates,
        renewal_opportunity=renewal_opportunity,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/membership-history",
    response_model=ApiEnvelope,
    dependencies=[
        Depends(require_roles("crm", allow_demo_dashboard_access=True))
    ],
)
def membership_history(
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return crm_service.get_membership_history(
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/nba/overview",
    response_model=ApiEnvelope,
    dependencies=[Depends(require_roles("crm", allow_demo_dashboard_access=True))],
)
def nba_overview() -> dict[str, Any]:
    return nba_decisions_service.get_overview()


@router.get(
    "/nba/decisions",
    response_model=ApiEnvelope,
    dependencies=[Depends(require_roles("crm", allow_demo_dashboard_access=True))],
)
def nba_decisions(
    lifecycle_status: str | None = Query(default=None, max_length=100),
    clv_tier: str | None = Query(default=None, max_length=100),
    selected_action: str | None = Query(default=None, max_length=100),
    reason_code: str | None = Query(default=None, max_length=100),
    recommended_channel: str | None = Query(default=None, max_length=100),
    contact_frequency_30d: int | None = Query(default=None, ge=0),
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return nba_decisions_service.get_decisions(
        lifecycle_status=lifecycle_status,
        clv_tier=clv_tier,
        selected_action=selected_action,
        reason_code=reason_code,
        recommended_channel=recommended_channel,
        contact_frequency=contact_frequency_30d,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/nba/history/{golden_customer_id}",
    response_model=ApiEnvelope,
    dependencies=[Depends(require_roles("crm", allow_demo_dashboard_access=True))],
)
def nba_decision_history(golden_customer_id: str) -> dict[str, Any]:
    return nba_decisions_service.get_customer_history(golden_customer_id)


@router.get(
    "/nba/decisions/{decision_id}/tracking",
    response_model=ApiEnvelope,
    dependencies=[Depends(require_roles("crm", allow_demo_dashboard_access=True))],
)
def nba_decision_tracking(decision_id: str) -> dict[str, Any]:
    return nba_decisions_service.get_tracking(decision_id)


@router.get(
    "/identity-resolution",
    response_model=ApiEnvelope,
    dependencies=[Depends(require_roles("crm", allow_demo_dashboard_access=True, demo_allowed_roles=("crm",)))],
)
def identity_resolution(
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    review_limit: int = Query(default=25, ge=1, le=100),
    review_offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return identity_resolution_service.get_identity_resolution(
        search=search,
        limit=limit,
        offset=offset,
        review_limit=review_limit,
        review_offset=review_offset,
    )


CRM_IDENTITY = require_roles("crm", allow_demo_dashboard_access=True, demo_allowed_roles=("crm",))


def _show_contact() -> bool:
    from config import PUBLIC_DEMO

    return not PUBLIC_DEMO   # public demo: phone/email are masked, match badges stay visible


@router.get(
    "/identity-resolution/frd",
    response_model=ApiEnvelope,
    dependencies=[Depends(CRM_IDENTITY)],
)
def identity_resolution_frd(
    status: str | None = Query(default="OPEN", pattern="^(OPEN|DECIDED|ALL)$"),
    source_system: str | None = Query(default=None, max_length=20),
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=10, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    if not identity_frd_service.available():
        return {"success": True, "data": {"available": False}, "status": "PARTIAL",
                "message": "FRD identity tables are not in hasil.duckdb."}
    return identity_frd_service.get_overview(status=status, source_system=source_system, search=search,
                                             limit=limit, offset=offset, show_contact=_show_contact())


@router.get(
    "/identity-resolution/frd/golden/{identifier}",
    response_model=ApiEnvelope,
    dependencies=[Depends(CRM_IDENTITY)],
)
def identity_golden_profile(identifier: str) -> dict[str, Any]:
    return identity_frd_service.get_golden_profile(identifier, show_contact=_show_contact())


@router.post(
    "/identity-resolution/frd/{review_id}/decision",
    response_model=ApiEnvelope,
)
def identity_manual_decision(
    review_id: str,
    body: IdentityManualDecisionRequest,
    current_user: AuthUser = Depends(CRM_IDENTITY),
) -> dict[str, Any]:
    payload = body.model_dump()
    payload["request_id"] = str(payload["request_id"])
    return identity_frd_service.record_decision(review_id, payload, user=current_user)


@router.post(
    "/identity-resolution/reviews",
    response_model=ApiEnvelope,
)
def record_identity_review(
    review: IdentityReviewRequest,
    current_user: AuthUser = Depends(require_roles("crm", allow_demo_dashboard_access=True, demo_allowed_roles=("crm",))),
) -> dict[str, Any]:
    return identity_resolution_service.record_identity_review_decision(
        review,
        reviewer_user_id=current_user.user_id,
    )


@router.get(
    "/customers/overview",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customers_overview(
    dates: DateRange = Depends(validated_date_range),
) -> dict[str, Any]:
    return customer_360_service.get_overview(dates)


@router.get(
    "/customers",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customers(
    search: str | None = Query(default=None, max_length=100),
    membership_tier: str | None = Query(default=None, max_length=100),
    membership_status: str | None = Query(default=None, max_length=100),
    branch_id: str | None = Query(default=None, max_length=100),
    churn_pred: int | None = Query(default=None, ge=0, le=1),
    rfm_score: int | None = Query(default=None, ge=3, le=15),
    churn_risk_band: str | None = Query(default=None, pattern="^(LOW|MEDIUM|HIGH|VERY_HIGH)$"),
    lifecycle_stage: str | None = Query(default=None, max_length=60),
    rfm_segment: str | None = Query(default=None, max_length=60),
    identity_status: str | None = Query(default=None, pattern="^(PENDING_REVIEW|RESOLVED_MANUAL)$"),
    nba_action: str | None = Query(default=None, max_length=60),
    reco_type: str | None = Query(default=None, pattern="^(CROSS_SELL|UPSELL|BELI_ULANG)$"),
    sort_by: str = Query(
        default="customer_name",
        pattern="^(customer_name|customer_since|historical_spending|last_transaction_date|stored_clv|churn_prob|membership_tier)$",
    ),
    sort_order: str = Query(default="asc", pattern="^(asc|desc)$"),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return customer_360_service.get_directory(
        search=search,
        membership_tier=membership_tier,
        membership_status=membership_status,
        branch_id=branch_id,
        churn_pred=churn_pred,
        rfm_score=rfm_score,
        churn_risk_band=churn_risk_band,
        lifecycle_stage=lifecycle_stage,
        rfm_segment=rfm_segment,
        identity_status=identity_status,
        nba_action=nba_action,
        reco_type=reco_type,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/customers/{customer_id}",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_detail(
    customer_id: str,
    purpose: str = Query(default="CUSTOMER_SERVICE", max_length=40),
    user: AuthUser = Depends(CUSTOMER_READ_ACCESS),
) -> dict[str, Any]:
    result = customer_360_service.get_customer_detail(customer_id)
    from services.governance_service import log_access

    log_access(customer_id, view="CUSTOMER_360", purpose=purpose, user=user)  # FR-C360-001
    return result


@router.get(
    "/customers/by-golden-id/{golden_customer_id}/profile",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_profile_by_golden_id(
    golden_customer_id: str,
    purpose: str = Query(default="CUSTOMER_SERVICE", max_length=40),
    user: AuthUser = Depends(CUSTOMER_READ_ACCESS),
) -> dict[str, Any]:
    result = customer_360_service.get_customer_profile_by_golden_id(golden_customer_id)
    from services.governance_service import log_access

    log_access(golden_customer_id, view="CUSTOMER_360", purpose=purpose, user=user)
    return result


@router.get(
    "/customers/{customer_id}/transactions",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_transactions(
    customer_id: str,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return customer_360_service.get_customer_transactions(
        customer_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/customers/{customer_id}/transactions/{transaction_id}/items",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_transaction_items(
    customer_id: str,
    transaction_id: str,
) -> dict[str, Any]:
    return customer_360_service.get_customer_transaction_items(
        customer_id,
        transaction_id,
    )


@router.get(
    "/customers/by-golden-id/{golden_customer_id}/transactions/summary",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_transaction_history_summary(
    golden_customer_id: str,
) -> dict[str, Any]:
    return customer_360_service.get_customer_transaction_history_summary(
        golden_customer_id
    )


@router.get(
    "/customers/by-golden-id/{golden_customer_id}/transactions",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_transaction_history(
    golden_customer_id: str,
    date_range: DateRange = Depends(validated_date_range),
    branch_id: str | None = Query(default=None, max_length=100),
    transaction_status: str | None = Query(default=None, max_length=100),
    search: str | None = Query(default=None, max_length=100),
    sort_by: str = Query(default="transaction_date", pattern="^(transaction_date|amount)$"),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$"),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return customer_360_service.get_customer_transaction_history(
        golden_customer_id,
        start_date=date_range.start_date,
        end_date=date_range.end_date,
        branch_id=branch_id,
        transaction_status=transaction_status,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/customers/by-golden-id/{golden_customer_id}/transactions/{transaction_id}",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_transaction_history_detail(
    golden_customer_id: str,
    transaction_id: str,
) -> dict[str, Any]:
    return customer_360_service.get_customer_transaction_detail(
        golden_customer_id,
        transaction_id,
    )


@router.get(
    "/customers/by-golden-id/{golden_customer_id}/purchase-history",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_purchase_history(
    golden_customer_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return customer_360_service.get_customer_purchase_history(
        golden_customer_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/customers/by-golden-id/{golden_customer_id}/spending-trend",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_spending_trend(
    golden_customer_id: str,
    date_range: DateRange = Depends(validated_date_range),
) -> dict[str, Any]:
    return customer_360_service.get_customer_spending_trend(
        golden_customer_id,
        start_date=date_range.start_date,
        end_date=date_range.end_date,
    )


@router.get(
    "/customers/by-golden-id/{golden_customer_id}/intelligence",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_intelligence(
    golden_customer_id: str,
) -> dict[str, Any]:
    return customer_360_service.get_customer_intelligence(
        golden_customer_id
    )


@router.get(
    "/customers/{customer_id}/membership-history",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_membership_history(
    customer_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return customer_360_service.get_customer_membership_history(
        customer_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/customers/{customer_id}/products",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_products(customer_id: str) -> dict[str, Any]:
    return customer_360_service.get_customer_products(customer_id)


@router.get(
    "/customers/{customer_id}/interactions",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_interactions(
    customer_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return customer_360_service.get_customer_interactions(
        customer_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/customers/{customer_id}/private",
    response_model=ApiEnvelope,
)
def customer_private_data(
    customer_id: str,
    user: AuthUser = Depends(require_roles("crm")),
) -> dict[str, Any]:
    from auth_service import is_shared_user
    from config import PUBLIC_DEMO

    if PUBLIC_DEMO and is_shared_user(user):
        raise HTTPException(status_code=403, detail="Contact data is hidden on the public demo.")
    return customer_360_service.get_customer_private_data(customer_id)


@router.get(
    "/customers/by-golden-id/{golden_customer_id}/rescore",
    response_model=ApiEnvelope,
    dependencies=[Depends(CUSTOMER_READ_ACCESS)],
)
def customer_rescore_latest(golden_customer_id: str) -> dict[str, Any]:
    from services.common import response

    found = rescore_service.latest([golden_customer_id]).get(golden_customer_id)
    return response({"available": rescore_service.artifacts_available(), "result": found},
                    "Skor ulang terakhir untuk Golden ID ini." if found else "Belum ada skor ulang.")


@router.post(
    "/customers/by-golden-id/{golden_customer_id}/rescore",
    response_model=ApiEnvelope,
)
def customer_rescore(
    golden_customer_id: str,
    current_user: AuthUser = Depends(require_roles("crm", allow_demo_dashboard_access=True,
                                                   demo_allowed_roles=("crm",))),
) -> dict[str, Any]:
    """Re-score one Golden ID with the stored models (FRD: scoring only, no retraining)."""
    from services.common import response

    if not rescore_service.artifacts_available():
        raise HTTPException(status_code=409, detail="hasil.duckdb belum memuat model_artifacts; "
                                                    "jalankan PERBARUI_APLIKASI.bat.")
    try:
        result = rescore_service.rescore_golden(golden_customer_id, trigger="MANUAL_BUTTON",
                                                actor=current_user.user_id, role=current_user.role)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return response({"result": result}, "Skor ulang selesai dengan model tersimpan.")
