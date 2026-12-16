"""Validated requests for CRM identity review."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class IdentityReviewRequest(BaseModel):
    request_id: UUID
    source_system: str = Field(min_length=1, max_length=100)
    source_id: str = Field(min_length=1, max_length=200)
    decision: Literal[
        "confirmed_same_customer",
        "confirmed_distinct_customers",
        "source_key_reused",
        "unable_to_determine",
    ]
    reason: str = Field(min_length=10, max_length=1000)

    @field_validator("source_system", "source_id", "reason")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("This value must not be empty.")
        return normalized


class IdentityManualDecisionRequest(BaseModel):
    """CRM decision on one queued identity match (FRD manual review)."""

    request_id: UUID
    decision: Literal["SAME_PERSON", "DIFFERENT_PERSON", "NEEDS_MORE_EVIDENCE"]
    reason: str = Field(min_length=10, max_length=1000)
    reviewer_name: str | None = Field(default=None, max_length=80)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if len(normalized) < 10:
            raise ValueError("The reason must contain at least 10 characters.")
        return normalized

    @field_validator("reviewer_name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = " ".join(value.split())
        return normalized or None
