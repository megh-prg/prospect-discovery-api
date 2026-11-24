"""Discovery through Google Programmable Search (Custom Search JSON API).

The one discovery source the app uses. The Custom Search API indexes public
pages across the web, including public profiles on the social networks, and the
platform modules query it with site: filters. We never scrape or log into those
sites directly. Free tier is 100 queries a day. Results are cached per request
to avoid repeat calls.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

_CSE_ENDPOINT = "https://www.googleapis.com/customsearch/v1"


@dataclass
class SearchResult:
    title: str
    link: str
    snippet: str = ""
    display_link: str = ""
    metatags: dict = field(default_factory=dict)


class SearchError(RuntimeError):
    pass


class SearchService:
    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.settings = settings
        self.client = client
        self._cache: dict[tuple[str, int], list[SearchResult]] = {}

    @property
    def enabled(self) -> bool:
        return self.settings.search_enabled

    async def search(self, query: str, num: int | None = None) -> list[SearchResult]:
        """Run a single web search query. Returns [] on soft failures."""
        if not self.enabled:
            raise SearchError("search provider is not configured")

        num = min(num or self.settings.results_per_platform, 10)  # CSE hard cap = 10
        cache_key = (query, num)
        if cache_key in self._cache:
            return self._cache[cache_key]

        params = {
            "key": self.settings.google_search_api_key,
            "cx": self.settings.google_search_cx,
            "q": query,
            "num": num,
        }
        try:
            resp = await self.client.get(
                _CSE_ENDPOINT, params=params, timeout=self.settings.http_timeout
            )
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            # 429 = quota exceeded; surface as empty + warning rather than 500.
            if exc.response.status_code == 429:
                logger.warning("Google CSE quota exceeded for query %r", query)
                self._cache[cache_key] = []
                return []
            raise SearchError(
                f"search failed ({exc.response.status_code}): {exc.response.text[:200]}"
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("search request error for %r: %s", query, exc)
            self._cache[cache_key] = []
            return []

        results = self._parse(resp.json())
        self._cache[cache_key] = results
        return results

    @staticmethod
    def _parse(payload: dict) -> list[SearchResult]:
        out: list[SearchResult] = []
        for item in payload.get("items", []) or []:
            pagemap = item.get("pagemap", {}) or {}
            metatags = {}
            if pagemap.get("metatags"):
                metatags = pagemap["metatags"][0] or {}
            out.append(
                SearchResult(
                    title=item.get("title", "") or "",
                    link=item.get("link", "") or "",
                    snippet=item.get("snippet", "") or "",
                    display_link=item.get("displayLink", "") or "",
                    metatags=metatags,
                )
            )
        return out
