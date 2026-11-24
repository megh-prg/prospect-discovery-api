"""Turn the query into structured fields.

The LLM does this when a key is set. Otherwise a rule-based parser makes a
best-effort guess so the pipeline still runs. The fallback never invents
prospects, it just parses the query text.
"""
from __future__ import annotations

import logging
import re

from app.schemas import Location, QueryUnderstanding, TargetType
from app.services.llm_service import LLMError, LLMService

logger = logging.getLogger(__name__)

_SYSTEM = (
    "You extract structured search parameters from a natural-language "
    "prospect-discovery query. Return ONLY JSON with keys: "
    "interest (string), audience (string), location (object with city, state, "
    "country), target_type ('individual' or 'business'), keywords (array of "
    "3-6 short search keywords). Use null for unknown fields. Expand country "
    "abbreviations (USA->United States, UK->United Kingdom, UAE->United Arab "
    "Emirates). Infer the full state/province from a city when confident "
    "(e.g. Washington DC -> District of Columbia)."
)

# Minimal deterministic knowledge for the fallback parser.
_COUNTRY_MAP = {
    "usa": "United States",
    "us": "United States",
    "u.s.a": "United States",
    "united states": "United States",
    "uk": "United Kingdom",
    "u.k": "United Kingdom",
    "united kingdom": "United Kingdom",
    "uae": "United Arab Emirates",
    "india": "India",
    "canada": "Canada",
    "australia": "Australia",
}
_BUSINESS_HINTS = (
    "owner", "owners", "agency", "agencies", "company", "companies",
    "founder", "founders", "business", "restaurant", "startup", "startups",
    "ceo", "clinic", "firm",
)


class QueryService:
    def __init__(self, llm: LLMService):
        self.llm = llm

    async def understand(self, query: str) -> tuple[QueryUnderstanding, bool]:
        """Return (understanding, llm_used)."""
        if self.llm.enabled:
            try:
                data = await self.llm.generate_json(_SYSTEM, f"Query: {query}")
                return self._from_llm(data), True
            except LLMError as exc:
                logger.warning("LLM query understanding failed, using fallback: %s", exc)
        return self._fallback(query), False

    # ------------------------------------------------------------------ LLM
    def _from_llm(self, data: dict) -> QueryUnderstanding:
        loc = data.get("location") or {}
        if not isinstance(loc, dict):
            loc = {}
        keywords = data.get("keywords") or []
        if not isinstance(keywords, list):
            keywords = []
        target = str(data.get("target_type") or "individual").lower()
        return QueryUnderstanding(
            interest=_clean(data.get("interest")),
            audience=_clean(data.get("audience")),
            location=Location(
                city=_clean(loc.get("city")),
                state=_clean(loc.get("state")),
                country=_clean(loc.get("country")),
            ),
            target_type=(
                TargetType.BUSINESS if target == "business" else TargetType.INDIVIDUAL
            ),
            keywords=[str(k).strip() for k in keywords if str(k).strip()][:6],
        )

    # -------------------------------------------------------------- fallback
    def _fallback(self, query: str) -> QueryUnderstanding:
        text = query.strip()
        lowered = text.lower()

        # Country: match the longest known country phrase present.
        country = None
        for key in sorted(_COUNTRY_MAP, key=len, reverse=True):
            if re.search(rf"\b{re.escape(key)}\b", lowered):
                country = _COUNTRY_MAP[key]
                break

        # Location: take the chunk after the first " in ".
        city = state = None
        parts = re.split(r"\bin\b", text, maxsplit=1, flags=re.IGNORECASE)
        audience = parts[0].strip() if parts else text
        if len(parts) > 1:
            loc_text = parts[1]
            # Drop the country token(s) from the location text.
            for key in _COUNTRY_MAP:
                loc_text = re.sub(rf"\bin\b|\b{re.escape(key)}\b", " ", loc_text,
                                  flags=re.IGNORECASE)
            loc_text = re.sub(r"\s+", " ", loc_text).strip(" ,")
            if loc_text:
                city = loc_text

        target = (
            TargetType.BUSINESS
            if any(h in lowered for h in _BUSINESS_HINTS)
            else TargetType.INDIVIDUAL
        )

        # Interest: first noun-ish chunk of the audience, minus trailing descriptors.
        interest = re.sub(
            r"\b(lovers|enthusiasts|fans|owners|founders|players)\b.*$",
            "", audience, flags=re.IGNORECASE,
        ).strip() or audience

        keywords = [w for w in re.findall(r"[a-zA-Z]{3,}", audience)][:6]

        return QueryUnderstanding(
            interest=interest or None,
            audience=audience or None,
            location=Location(city=city, state=state, country=country),
            target_type=target,
            keywords=keywords,
        )


def _clean(value) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    return s or None
