"""Validated requests for the decision workflow."""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = " ".join(value.split())
    return normalized or None


class DecisionReviewRequest(BaseModel):
    request_id: UUID
    decision_ids: list[str] = Field(min_length=1, max_length=500)
    status: Literal["APPROVED", "REJECTED"]
    reason: str = Field(min_length=5, max_length=1000)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        cleaned = _clean(value)
        if not cleaned or len(cleaned) < 5:
            raise ValueError("A reason of at least 5 characters is required.")
        return cleaned


class DecisionExecuteRequest(BaseModel):
    request_id: UUID
    decision_ids: list[str] = Field(min_length=1, max_length=500)


class OutcomeRequest(BaseModel):
    request_id: UUID
    outcome_status: Literal["ACCEPTED", "REJECTED", "IGNORED", "OPT_OUT"]
    related_transaction_id: str | None = Field(default=None, max_length=100)
    actual_revenue: float | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=1000)


class CampaignTarget(BaseModel):
    selected_action: Literal["CROSS_SELL", "UPSELL", "RETENTION_OUTREACH", "COMPLAINT_RESOLUTION"] | None = None
    recommended_channel: str | None = Field(default=None, max_length=50)
    lifecycle_status: str | None = Field(default=None, max_length=50)
    clv_tier: str | None = Field(default=None, max_length=20)
    propensity_field: Literal["repeat_buy", "winback", "high_value"] | None = None
    min_propensity: float | None = Field(default=None, ge=0, le=1)


class CampaignCreateRequest(BaseModel):
    request_id: UUID
    name: str = Field(min_length=3, max_length=120)
    objective: str = Field(min_length=3, max_length=500)
    # Optional: leave empty to generate an AI draft that a person approves.
    message: str | None = Field(default=None, max_length=2000)
    offer: str | None = Field(default=None, max_length=200)
    target: CampaignTarget
    max_audience: int = Field(default=1000, ge=1, le=20000)
    control_share: float = Field(default=0.2, ge=0, le=0.5)
    random_seed: int = Field(default=42, ge=0, le=2**31 - 1)
    measurement_start: date | None = None
    measurement_end: date | None = None

    @field_validator("name", "objective", "message", "offer")
    @classmethod
    def clean_text(cls, value: str | None) -> str | None:
        return _clean(value)

    @model_validator(mode="after")
    def check_window(self):
        if (self.measurement_start is None) != (self.measurement_end is None):
            raise ValueError("Give both measurement_start and measurement_end, or neither.")
        if self.measurement_start and self.measurement_end and self.measurement_start > self.measurement_end:
            raise ValueError("measurement_start must be on or before measurement_end.")
        return self


class RiskListCreateRequest(BaseModel):
    """CRM hands at-risk customers to Marketing: an explicit selection, or the
    top N by churn probability above a threshold."""
    request_id: UUID
    name: str = Field(min_length=3, max_length=120)
    note: str | None = Field(default=None, max_length=500)
    customer_ids: list[str] | None = Field(default=None, max_length=2000)
    top_n: int | None = Field(default=None, ge=1, le=2000)
    min_churn_prob: float | None = Field(default=None, ge=0, le=1)
    lifecycle_status: str | None = Field(default=None, max_length=60)

    @field_validator("name", "note")
    @classmethod
    def clean_text(cls, value: str | None) -> str | None:
        return _clean(value)


class CustomerIdsRequest(BaseModel):
    customer_ids: list[str] = Field(max_length=500)


class RiskCampaignCreateRequest(BaseModel):
    request_id: UUID
    list_id: str = Field(min_length=3, max_length=40)
    name: str | None = Field(default=None, max_length=120)
    objective: str | None = Field(default=None, max_length=500)
    offer: str | None = Field(default=None, max_length=200)
    preferred_channel: Literal["WhatsApp", "Email", "SMS", "Push Notification"] | None = "WhatsApp"
    control_share: float = Field(default=0.2, ge=0.05, le=0.5)
    random_seed: int = Field(default=42, ge=0, le=2**31 - 1)
    measurement_start: date | None = None
    measurement_end: date | None = None
    # Fact package (FR-NDG-002): the message may only use these approved facts.
    offer_item_id: str | None = Field(default=None, max_length=20, pattern=r"^[A-Z0-9_-]+$")
    offer_name: str | None = Field(default=None, max_length=120)
    discount_pct: float | None = Field(default=None, ge=0, le=100)
    valid_days: int | None = Field(default=None, ge=1, le=90)
    branch_scope: str | None = Field(default=None, max_length=120)
    terms: str | None = Field(default=None, max_length=300)

    @field_validator("name", "objective", "offer")
    @classmethod
    def clean_text(cls, value: str | None) -> str | None:
        return _clean(value)

    @model_validator(mode="after")
    def check_window(self):
        if (self.measurement_start is None) != (self.measurement_end is None):
            raise ValueError("Give both measurement_start and measurement_end, or neither.")
        if self.measurement_start and self.measurement_end and self.measurement_start > self.measurement_end:
            raise ValueError("measurement_start must be on or before measurement_end.")
        return self


class FactPackageRequest(BaseModel):
    offer_item_id: str | None = Field(default=None, max_length=20, pattern=r"^[A-Z0-9_-]+$")
    offer_name: str | None = Field(default=None, max_length=120)
    discount_pct: float | None = Field(default=None, ge=0, le=100)
    valid_days: int | None = Field(default=None, ge=1, le=90)
    branch_scope: str | None = Field(default=None, max_length=120)
    terms: str | None = Field(default=None, max_length=300)


class IncentiveDecisionRequest(BaseModel):
    approve: bool
    note: str = Field(min_length=3, max_length=500)


class OverrideRequest(BaseModel):
    request_id: UUID
    new_action: Literal["CROSS_SELL", "UPSELL", "RETENTION_OUTREACH", "COMPLAINT_RESOLUTION", "NO_ACTION"]
    new_channel: Literal["WhatsApp", "Email", "SMS", "Push Notification", "Relationship-Manager Task"] | None = None
    reason_code: Literal["CUSTOMER_REQUEST", "CS_CONTEXT", "STRATEGY_CHANGE", "DATA_ISSUE", "OTHER"]
    note: str = Field(min_length=5, max_length=500)


class MessageGenerateRequest(BaseModel):
    tone: Literal["empati", "manfaat", "urgensi"] | None = None


class MessageReviewRequest(BaseModel):
    approve: bool
    comment: str = Field(min_length=3, max_length=1000)
    message: str | None = Field(default=None, min_length=5, max_length=2000)

    @field_validator("comment", "message")
    @classmethod
    def clean_text(cls, value: str | None) -> str | None:
        return _clean(value)


class CampaignReviewRequest(BaseModel):
    approve: bool
    comment: str = Field(min_length=3, max_length=1000)
    # Demo sessions share one login across people, so the second reviewer in
    # Marketing names themselves; the name is written to the audit trail.
    reviewer_name: str | None = Field(default=None, min_length=3, max_length=80)

    @field_validator("comment", "reviewer_name")
    @classmethod
    def clean_text(cls, value: str | None) -> str | None:
        return _clean(value)


class CampaignCloseRequest(BaseModel):
    status: Literal["COMPLETED", "CANCELLED"]
    comment: str | None = Field(default=None, max_length=1000)


class IdentityQueueDecisionRequest(BaseModel):
    decision: Literal["MERGE_APPROVED", "KEEP_SEPARATE", "NEEDS_MORE_EVIDENCE"]
    reason: str = Field(min_length=5, max_length=1000)


class RmTaskUpdateRequest(BaseModel):
    status: Literal["NO_ANSWER", "CONTACTED"]
    result: Literal["INTERESTED", "NOT_INTERESTED", "COMPLAINT", "DO_NOT_CONTACT"] | None = None
    note: str = Field(min_length=3, max_length=500)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str) -> str:
        cleaned = _clean(value)
        if not cleaned or len(cleaned) < 3:
            raise ValueError("Write a short note about the call (at least 3 characters).")
        return cleaned

    @model_validator(mode="after")
    def result_for_contacted(self) -> "RmTaskUpdateRequest":
        if self.status == "CONTACTED" and self.result is None:
            raise ValueError("Choose the call result for a contacted customer.")
        return self
