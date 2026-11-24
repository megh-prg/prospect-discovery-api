"""Base class shared by all platform discovery modules."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from urllib.parse import urlparse

from app.schemas import Platform, QueryUnderstanding
from app.services.search_service import SearchResult, SearchService
from app.utils.normalizers import clean_whitespace, extract_handle, normalize_name

logger = logging.getLogger(__name__)


@dataclass
class RawProfile:
    """A single discovered public profile before consolidation."""

    name: str
    platform: Platform
    url: str
    snippet: str = ""
    handle: str | None = None
    location_hint: str = ""
    source_query: str = ""
    extra_text: str = ""  # title + snippet + metatags, used for relevance/contacts

    def identity_text(self) -> str:
        return clean_whitespace(f"{self.name} {self.snippet} {self.extra_text}")


class BasePlatform:
    """Discovers public profiles for one platform via authorized web search.

    Subclasses set `platform`, `domains` (the host(s) that mark a result as a
    profile on this platform), and may override `build_queries` /
    `is_profile_url` for platform-specific behavior.
    """

    platform: Platform = Platform.GOOGLE
    domains: tuple[str, ...] = ()
    # Human-readable note on how this platform is integrated / its limits.
    integration_note: str = ""

    def __init__(self, search: SearchService):
        self.search = search

    # --- query construction ------------------------------------------------
    def build_queries(self, u: QueryUnderstanding) -> list[str]:
        """Build `site:`-scoped search queries for this platform."""
        terms = self._query_terms(u)
        site_filter = " OR ".join(f"site:{d}" for d in self.domains)
        if site_filter:
            return [f"({site_filter}) {terms}".strip()]
        return [terms]

    def _query_terms(self, u: QueryUnderstanding) -> str:
        bits: list[str] = []
        if u.interest:
            bits.append(f'"{u.interest}"')
        elif u.audience:
            bits.append(u.audience)
        loc = u.location.as_text()
        if loc:
            bits.append(f'"{u.location.city or loc}"')
        return clean_whitespace(" ".join(bits))

    # --- result filtering --------------------------------------------------
    def is_profile_url(self, url: str) -> bool:
        """Return True if the URL looks like an individual/business profile on
        this platform (not a generic listing / search / login page)."""
        host = (urlparse(url).hostname or "").lower()
        return any(host == d or host.endswith("." + d) for d in self.domains)

    # --- discovery ---------------------------------------------------------
    async def discover(self, u: QueryUnderstanding) -> list[RawProfile]:
        profiles: list[RawProfile] = []
        for query in self.build_queries(u):
            try:
                results = await self.search.search(query)
            except Exception as exc:  # isolate per-platform failures
                logger.warning("%s discovery failed: %s", self.platform, exc)
                continue
            for r in results:
                if self.is_profile_url(r.link):
                    profiles.append(self._to_profile(r, query))
        return profiles

    def _to_profile(self, r: SearchResult, query: str) -> RawProfile:
        name = normalize_name(
            r.metatags.get("og:title") or r.metatags.get("title") or r.title
        )
        extra = clean_whitespace(
            " ".join(
                str(v)
                for v in (
                    r.title,
                    r.snippet,
                    r.metatags.get("og:description"),
                    r.metatags.get("description"),
                )
                if v
            )
        )
        return RawProfile(
            name=name or r.title,
            platform=self.platform,
            url=r.link,
            snippet=clean_whitespace(r.snippet),
            handle=extract_handle(r.link),
            source_query=query,
            extra_text=extra,
        )
