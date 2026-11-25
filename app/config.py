"""App settings, read from environment variables or a local .env file.

Keys are never hardcoded. See .env.example for the full list.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed, validated application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ----- LLM provider -----
    llm_provider: Literal["gemini", "openai", "anthropic"] = "gemini"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-flash-lite-latest"

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    anthropic_api_key: str = ""
    anthropic_model: str = "claude-haiku-4-5"

    # ----- Search / discovery provider -----
    search_provider: Literal["google_cse", "serpapi"] = "google_cse"
    google_search_api_key: str = ""
    google_search_cx: str = ""
    serpapi_api_key: str = ""
    serpapi_engine: str = "google"

    # ----- Tunables -----
    results_per_platform: int = 8
    max_prospects: int = 25
    http_timeout: float = 12.0
    enable_contact_extraction: bool = True
    max_contact_fetches: int = 10
    use_llm_relevance: bool = True

    # ----- Derived helpers -----
    @property
    def llm_api_key(self) -> str:
        """Return the API key for the currently selected LLM provider."""
        return {
            "gemini": self.gemini_api_key,
            "openai": self.openai_api_key,
            "anthropic": self.anthropic_api_key,
        }.get(self.llm_provider, "")

    @property
    def llm_model(self) -> str:
        """Return the model name for the currently selected LLM provider."""
        return {
            "gemini": self.gemini_model,
            "openai": self.openai_model,
            "anthropic": self.anthropic_model,
        }.get(self.llm_provider, "")

    @property
    def llm_enabled(self) -> bool:
        """True when an LLM key is configured for the selected provider."""
        return bool(self.llm_api_key)

    @property
    def search_enabled(self) -> bool:
        """True when the discovery/search provider is fully configured."""
        if self.search_provider == "serpapi":
            return bool(self.serpapi_api_key)
        return bool(self.google_search_api_key and self.google_search_cx)


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor (dependency-injection friendly)."""
    return Settings()
