"""Request and response models.

The response matches the shape asked for: success, query, total_prospects and a
prospects array, where each prospect has a name, an optional location and a
social_link array of {platform, link} objects.
"""
from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------
class Platform(str, Enum):
    """Supported discovery / contact platforms (Section 3)."""

    GOOGLE = "Google"
    LINKEDIN = "LinkedIn"
    X = "X"
    YOUTUBE = "YouTube"
    INSTAGRAM = "Instagram"
    WHATSAPP = "WhatsApp"
    FACEBOOK = "Facebook"
    EMAIL = "Email"
    THREADS = "Threads"
    PHONE = "Phone"  # phone numbers are surfaced as tel: links in social_link
    WEBSITE = "Website"  # personal / business site discovered via Google


class TargetType(str, Enum):
    INDIVIDUAL = "individual"
    BUSINESS = "business"


# ---------------------------------------------------------------------------
# Request
# ---------------------------------------------------------------------------
class ProspectQuery(BaseModel):
    """Incoming natural-language discovery query."""

    query: str = Field(
        ...,
        min_length=3,
        max_length=300,
        description="Natural-language prospect discovery query.",
        examples=["Football lovers in Washington DC in USA"],
    )

    @field_validator("query")
    @classmethod
    def _strip_and_check(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("query must not be empty")
        return v


# ---------------------------------------------------------------------------
# Query understanding (Section 1)
# ---------------------------------------------------------------------------
class Location(BaseModel):
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None

    def as_text(self) -> str:
        parts = [p for p in (self.city, self.state, self.country) if p]
        return ", ".join(parts)


class QueryUnderstanding(BaseModel):
    """Structured parameters extracted from the natural-language query."""

    interest: Optional[str] = None
    audience: Optional[str] = None
    location: Location = Field(default_factory=Location)
    target_type: TargetType = TargetType.INDIVIDUAL
    keywords: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Response (Section 5)
# ---------------------------------------------------------------------------
class SocialLink(BaseModel):
    platform: Platform
    link: str
    # Whether the link came from an authorized source (so far always true, since
    # nothing is inferred). Kept so inferred links could be flagged later.
    verified: bool = True


class Prospect(BaseModel):
    name: str
    location: Optional[str] = None
    social_link: list[SocialLink] = Field(default_factory=list)
    # How well this prospect matches the query, 0 to 1.
    relevance: float = Field(default=0.0, ge=0.0, le=1.0)
    relevance_reason: Optional[str] = None


class DiscoveryResponse(BaseModel):
    success: bool = True
    query: str
    understood_as: QueryUnderstanding
    total_prospects: int = 0
    prospects: list[Prospect] = Field(default_factory=list)
    # Which platforms returned results or were skipped, and why.
    platform_notes: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    success: bool = False
    query: Optional[str] = None
    error: str
    detail: Optional[str] = None
