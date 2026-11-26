"""The discovery pipeline.

Runs the stages in order: understand the query, search each platform, merge
duplicates, score and filter, pull public contacts, build the response. Missing
keys, quota limits and single-platform failures are reported in platform_notes
and warnings instead of raising a 500.
"""
from __future__ import annotations

import asyncio
import logging

import httpx

from app.config import Settings
from app.platforms import ALL_PLATFORMS
from app.platforms.base import RawProfile
from app.schemas import (
    DiscoveryResponse,
    Platform,
    Prospect,
    QueryUnderstanding,
    SocialLink,
)
from app.services.deduplication_service import ConsolidatedProspect, consolidate
from app.services.llm_service import LLMService
from app.services.profile_extractor import ContactExtractor
from app.services.query_service import QueryService
from app.services.relevance_service import RelevanceService
from app.services.search_service import SearchService
from app.utils.normalizers import link_dedup_key, normalize_whatsapp_url

logger = logging.getLogger(__name__)

# Minimal country-name -> ISO region map for phone-number parsing.
_REGION = {
    "united states": "US",
    "united kingdom": "GB",
    "united arab emirates": "AE",
    "india": "IN",
    "canada": "CA",
    "australia": "AU",
}


class ProspectDiscoveryService:
    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.settings = settings
        self.client = client
        self.llm = LLMService(settings, client)
        self.search = SearchService(settings, client)
        self.query_service = QueryService(self.llm)
        self.relevance = RelevanceService(self.llm, settings.use_llm_relevance)

    async def discover(self, query: str) -> DiscoveryResponse:
        warnings: list[str] = []
        platform_notes: dict[str, str] = {}

        # 1-4. Understand the query.
        understanding, llm_used = await self.query_service.understand(query)
        if not llm_used:
            warnings.append(
                "LLM not configured: query understood with the deterministic "
                "fallback parser (reduced accuracy)."
            )

        # 5-7. Multi-platform discovery.
        if not self.search.enabled:
            provider = self.settings.search_provider
            missing = (
                "SERPAPI_API_KEY" if provider == "serpapi"
                else "GOOGLE_SEARCH_API_KEY / GOOGLE_SEARCH_CX"
            )
            warnings.append(
                f"Search provider '{provider}' not configured ({missing} "
                "missing): no live discovery performed. Configure the keys in "
                ".env to return real prospects. No prospects are fabricated."
            )
            return DiscoveryResponse(
                success=True,
                query=query,
                understood_as=understanding,
                total_prospects=0,
                prospects=[],
                platform_notes={
                    p.platform.value: "skipped: search provider not configured"
                    for p in (cls(self.search) for cls in ALL_PLATFORMS)
                },
                warnings=warnings,
            )

        raw_profiles = await self._discover_all(understanding, platform_notes)

        # 8-10. Consolidate duplicates.
        consolidated = consolidate(raw_profiles)

        # Relevance evaluation + filtering.
        scored = await self.relevance.evaluate(consolidated, understanding)
        scored = scored[: self.settings.max_prospects]

        # Public contact extraction for the top prospects.
        region = _REGION.get((understanding.location.country or "").lower())
        extractor = ContactExtractor(self.settings, self.client)
        prospects = await self._build_prospects(scored, understanding, extractor, region)

        return DiscoveryResponse(
            success=True,
            query=query,
            understood_as=understanding,
            total_prospects=len(prospects),
            prospects=prospects,
            platform_notes=platform_notes,
            warnings=warnings,
        )

    # ------------------------------------------------------------------ steps
    async def _discover_all(
        self, u: QueryUnderstanding, notes: dict[str, str]
    ) -> list[RawProfile]:
        platforms = [cls(self.search) for cls in ALL_PLATFORMS]

        async def run(platform):
            try:
                found = await platform.discover(u)
                notes[platform.platform.value] = (
                    f"{len(found)} profile(s) found. {platform.integration_note}"
                )
                return found
            except Exception as exc:  # isolate failures per platform
                logger.warning("platform %s failed: %s", platform.platform, exc)
                notes[platform.platform.value] = f"error: {exc}. {platform.integration_note}"
                return []

        results = await asyncio.gather(*(run(p) for p in platforms))
        return [prof for batch in results for prof in batch]

    async def _build_prospects(
        self,
        scored: list[tuple[ConsolidatedProspect, float, str]],
        u: QueryUnderstanding,
        extractor: ContactExtractor,
        region: str | None,
    ) -> list[Prospect]:
        prospects: list[Prospect] = []
        for cp, score, reason in scored:
            links: list[SocialLink] = []
            website_urls: list[str] = []

            for platform, url in cp.links():
                if platform == Platform.WHATSAPP:
                    url = normalize_whatsapp_url(url)
                links.append(SocialLink(platform=platform, link=url, verified=True))
                if platform in (Platform.WEBSITE, Platform.WHATSAPP):
                    website_urls.append(url)

            # Extract public contact info from the prospect's own site(s).
            contacts_found = False
            for url in website_urls[:2]:
                contacts = await extractor.extract(url, region)
                if contacts.is_empty():
                    continue
                contacts_found = True
                for email in contacts.emails:
                    links.append(
                        SocialLink(platform=Platform.EMAIL, link=f"mailto:{email}")
                    )
                for phone in contacts.phones:
                    links.append(
                        SocialLink(platform=Platform.PHONE, link=f"tel:{phone}")
                    )
                for wa in contacts.whatsapp:
                    links.append(SocialLink(platform=Platform.WHATSAPP, link=wa))

            # De-duplicate links (platform+link) while preserving order.
            links = _dedupe_links(links)

            prospects.append(
                Prospect(
                    name=cp.name,
                    location=cp.location_hint or (u.location.as_text() or None),
                    social_link=links,
                    relevance=score,
                    relevance_reason=reason + ("; public contact(s) found" if contacts_found else ""),
                )
            )
        return prospects


def _dedupe_links(links: list[SocialLink]) -> list[SocialLink]:
    seen: set[tuple[str, str]] = set()
    out: list[SocialLink] = []
    for link in links:
        key = (link.platform.value, link_dedup_key(link.link))
        if key not in seen:
            seen.add(key)
            out.append(link)
    return out
