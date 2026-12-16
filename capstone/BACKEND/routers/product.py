"""Product dashboard endpoints."""

from typing import Any
from typing import Literal

from fastapi import APIRouter, Depends, Query

from auth_service import require_roles
from routers.common import ApiEnvelope, DateRange, validated_date_range
from services import product_service

router = APIRouter(
    prefix="/api/product",
    tags=["Product"],
    dependencies=[
        Depends(require_roles("product", allow_demo_dashboard_access=True))
    ],
)


@router.get("/overview", response_model=ApiEnvelope)
def overview(
    dates: DateRange = Depends(validated_date_range),
) -> dict[str, Any]:
    return product_service.get_overview(dates)


@router.get("/eligibility/mapping-preview", response_model=ApiEnvelope)
def eligibility_mapping_preview() -> dict[str, Any]:
    return product_service.get_eligibility_mapping_preview()


@router.get("/performance", response_model=ApiEnvelope)
def performance(
    dates: DateRange = Depends(validated_date_range),
    search: str | None = Query(default=None, max_length=100),
    active: bool | None = None,
) -> dict[str, Any]:
    return product_service.get_performance(dates, search=search, active=active)


@router.get("/categories", response_model=ApiEnvelope)
def categories(
    dates: DateRange = Depends(validated_date_range),
    search: str | None = Query(default=None, max_length=100),
    active: bool | None = None,
) -> dict[str, Any]:
    return product_service.get_categories(dates, search=search, active=active)


@router.get("/catalog", response_model=ApiEnvelope)
def catalog(
    dates: DateRange = Depends(validated_date_range),
    search: str | None = Query(default=None, max_length=100),
    category: str | None = Query(default=None, max_length=100),
    item_type: Literal["PRODUCT", "SERVICE"] | None = None,
    active: bool | None = None,
    sort_by: Literal[
        "item_name",
        "category",
        "price",
        "units_sold",
        "item_revenue",
        "transaction_count",
        "item_type",
    ] = "item_revenue",
    sort_order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return product_service.get_catalog(
        dates,
        search=search,
        category=category,
        item_type=item_type,
        active=active,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )


@router.get("/trend", response_model=ApiEnvelope)
def trend(
    dates: DateRange = Depends(validated_date_range),
    search: str | None = Query(default=None, max_length=100),
    active: bool | None = None,
) -> dict[str, Any]:
    return product_service.get_trend(dates, search=search, active=active)


@router.get("/branches", response_model=ApiEnvelope)
def branch_performance(
    dates: DateRange = Depends(validated_date_range),
    search: str | None = Query(default=None, max_length=100),
    active: bool | None = None,
) -> dict[str, Any]:
    return product_service.get_branch_performance(dates, search=search, active=active)


@router.get("/affinity", response_model=ApiEnvelope)
def affinity(
    dates: DateRange = Depends(validated_date_range),
    branch_id: str | None = Query(default=None, max_length=100),
    product_id: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return product_service.get_affinity(
        dates,
        branch_id=branch_id,
        product_id=product_id,
        limit=limit,
        offset=offset,
    )


@router.get("/insights", response_model=ApiEnvelope)
def insights(
    dates: DateRange = Depends(validated_date_range),
) -> dict[str, Any]:
    return product_service.get_insights(dates)


# ---------------------------------------------------------------- catalogue management

from uuid import UUID  # noqa: E402

from pydantic import BaseModel, Field  # noqa: E402

from auth_store import AuthUser  # noqa: E402
from services import product_catalog_service as catalog_service  # noqa: E402

PRODUCT_USER = require_roles("product", allow_demo_dashboard_access=True)


class CatalogItemRequest(BaseModel):
    item_type: Literal["PRODUCT", "SERVICE"]
    name: str = Field(min_length=3, max_length=120)
    category: str = Field(min_length=2, max_length=60)
    price: int = Field(gt=0, le=100_000_000)
    is_active: bool = True
    initial_stock: int | None = Field(default=None, ge=0, le=1_000_000)


class StockRequest(BaseModel):
    request_id: UUID
    movement_type: Literal["SET", "IN", "OUT"]
    quantity: int = Field(ge=0, le=1_000_000)
    reason: str = Field(min_length=3, max_length=300)


class StatusRequest(BaseModel):
    is_active: bool
    reason: str = Field(min_length=3, max_length=300)


@router.get("/items", response_model=ApiEnvelope)
def catalog(search: str | None = Query(default=None, max_length=100),
            item_type: Literal["PRODUCT", "SERVICE"] | None = None) -> dict[str, Any]:
    return catalog_service.catalog(search=search, item_type=item_type)


@router.post("/items", response_model=ApiEnvelope)
def add_catalog_item(body: CatalogItemRequest, user: AuthUser = Depends(PRODUCT_USER)) -> dict[str, Any]:
    return catalog_service.add_item(body.model_dump(), user=user)


@router.get("/eligibility/rules", response_model=ApiEnvelope)
def eligibility_rules() -> dict[str, Any]:
    return catalog_service.eligibility_summary()


@router.get("/items/{item_id}", response_model=ApiEnvelope)
def catalog_item(item_id: str) -> dict[str, Any]:
    return catalog_service.item_history(item_id)


@router.post("/items/{item_id}/stock", response_model=ApiEnvelope)
def stock(item_id: str, body: StockRequest, user: AuthUser = Depends(PRODUCT_USER)) -> dict[str, Any]:
    payload = body.model_dump()
    payload["request_id"] = str(body.request_id)
    return catalog_service.move_stock(item_id, payload, user=user)


@router.post("/items/{item_id}/status", response_model=ApiEnvelope)
def status(item_id: str, body: StatusRequest, user: AuthUser = Depends(PRODUCT_USER)) -> dict[str, Any]:
    return catalog_service.set_status(item_id, body.is_active, body.reason, user=user)
