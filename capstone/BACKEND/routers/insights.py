"""Business insight endpoints built on the team outputs (see services/insights_service.py)."""

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query

from auth_service import require_roles
from routers.common import ApiEnvelope
from services import insights_service as insights

router = APIRouter(prefix="/api/insights", tags=["Insights"])
CRM_READ = require_roles("crm", "marketing", allow_demo_dashboard_access=True)
ALL_READ = require_roles("marketing", "crm", "sales", "product", allow_demo_dashboard_access=True)
Sort = Literal["clv", "churn", "risk_value", "expiry", "repeat_buy", "name"]


@router.get("/crm/overview", response_model=ApiEnvelope, dependencies=[Depends(ALL_READ)])
def overview() -> dict[str, Any]:
    return insights.get_overview()


@router.get("/crm/segmentation", response_model=ApiEnvelope, dependencies=[Depends(CRM_READ)])
def segmentation() -> dict[str, Any]:
    return insights.get_segmentation()


@router.get("/crm/churn", response_model=ApiEnvelope, dependencies=[Depends(CRM_READ)])
def churn() -> dict[str, Any]:
    return insights.get_churn()


@router.get("/crm/clv", response_model=ApiEnvelope, dependencies=[Depends(CRM_READ)])
def clv() -> dict[str, Any]:
    return insights.get_clv()


@router.get("/crm/membership", response_model=ApiEnvelope, dependencies=[Depends(CRM_READ)])
def membership() -> dict[str, Any]:
    return insights.get_membership()


@router.get("/crm/customers", response_model=ApiEnvelope, dependencies=[Depends(CRM_READ)])
def customer_list(
    lifecycle_status: str | None = Query(default=None, max_length=60),
    clv_tier: str | None = Query(default=None, max_length=30),
    membership_validity: str | None = Query(default=None, max_length=30),
    churn_risk_band: str | None = Query(default=None, max_length=20),
    membership_tier: str | None = Query(default=None, max_length=30),
    nba_action: str | None = Query(default=None, max_length=40),
    renewal_candidates: bool = Query(default=False),
    search: str | None = Query(default=None, max_length=100),
    sort: Sort = Query(default="clv"),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    if not insights.available():
        return insights._missing()
    data = insights.customers(
        filters={
            "lifecycle_status": lifecycle_status, "clv_tier": clv_tier,
            "membership_validity": membership_validity, "churn_risk_band": churn_risk_band,
            "membership_tier": membership_tier, "nba_action": nba_action,
        },
        search=search, sort=sort, limit=limit, offset=offset,
        where_extra=insights.renewal_where() if renewal_candidates else "",
    )
    return {"success": True, "data": data, "message": "Customer list.", "status": "OK"}


@router.get("/crm/complaints", response_model=ApiEnvelope, dependencies=[Depends(CRM_READ)])
def complaints() -> dict[str, Any]:
    return insights.get_complaints()


@router.get("/crm/complaints/open", response_model=ApiEnvelope, dependencies=[Depends(CRM_READ)])
def open_complaints(
    priority: str | None = Query(default=None, max_length=20),
    category: str | None = Query(default=None, max_length=60),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return {"success": True,
            "data": insights.get_open_complaints(priority=priority, category=category, limit=limit, offset=offset),
            "message": "Open complaints.", "status": "OK"}


@router.get("/sales/forecast", response_model=ApiEnvelope, dependencies=[Depends(ALL_READ)])
def forecast(reach: int = Query(default=2000, ge=0, le=50000),
             uplift_pct: float = Query(default=10.0, ge=0, le=50)) -> dict[str, Any]:
    from services import forecast_service

    return forecast_service.revenue_forecast(reach, uplift_pct)
