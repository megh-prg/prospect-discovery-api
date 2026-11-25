"""Web discovery layer.

The app finds public pages (including public profiles on the social networks)
through a web search provider, and the platform modules query it with site:
filters. We never scrape or log into those sites directly. Two providers are
supported and selected with SEARCH_PROVIDER:

- google_cse: Google Programmable Search (Custom Search JSON API), free tier
  100 queries a day. Needs GOOGLE_SEARCH_API_KEY and GOOGLE_SEARCH_CX.
- serpapi:    SerpAPI's Google results endpoint, free tier 100 searches a
  month. Needs SERPAPI_API_KEY.

Both return the same SearchResult shape, so everything downstream is unchanged.
Results are cached per request to avoid repeat calls.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

_CSE_ENDPOINT = "https://www.googleapis.com/customsearch/v1"
_SERPAPI_ENDPOINT = "https://serpapi.com/search.json"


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

        num = min(num or self.settings.results_per_platform, 10)
        cache_key = (query, num)
        if cache_key in self._cache:
            return self._cache[cache_key]

        if self.settings.search_provider == "serpapi":
            results = await self._search_serpapi(query, num)
        else:
            results = await self._search_google_cse(query, num)

        self._cache[cache_key] = results
        return results

    # --- Google Programmable Search ---------------------------------------
    async def _search_google_cse(self, query: str, num: int) -> list[SearchResult]:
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
                return []
            raise SearchError(
                f"search failed ({exc.response.status_code}): {exc.response.text[:200]}"
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("search request error for %r: %s", query, exc)
            return []
        return self._parse_cse(resp.json())

    @staticmethod
    def _parse_cse(payload: dict) -> list[SearchResult]:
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

    # --- SerpAPI ----------------------------------------------------------
    async def _search_serpapi(self, query: str, num: int) -> list[SearchResult]:
        params = {
            "engine": self.settings.serpapi_engine,
            "q": query,
            "num": num,
            "api_key": self.settings.serpapi_api_key,
        }
        try:
            resp = await self.client.get(
                _SERPAPI_ENDPOINT, params=params, timeout=self.settings.http_timeout
            )
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            # 429 = plan limit reached; treat like an empty result, not a 500.
            if exc.response.status_code == 429:
                logger.warning("SerpAPI plan limit reached for query %r", query)
                return []
            raise SearchError(
                f"search failed ({exc.response.status_code}): {exc.response.text[:200]}"
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("search request error for %r: %s", query, exc)
            return []

        payload = resp.json()
        # SerpAPI answers 200 with an "error" field when a search yields nothing
        # or the request is rejected after billing; keep those soft.
        if payload.get("error"):
            logger.warning("SerpAPI returned no results for %r: %s", query, payload["error"])
            return []
        return self._parse_serpapi(payload)

    @staticmethod
    def _parse_serpapi(payload: dict) -> list[SearchResult]:
        out: list[SearchResult] = []
        for item in payload.get("organic_results", []) or []:
            out.append(
                SearchResult(
                    title=item.get("title", "") or "",
                    link=item.get("link", "") or "",
                    snippet=item.get("snippet", "") or "",
                    display_link=item.get("displayed_link", "") or "",
                    metatags={},
                )
            )
        return out
