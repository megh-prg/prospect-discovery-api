"""Per-platform discovery modules.

Each platform is its own module with a BasePlatform subclass. The registry
below lets the pipeline loop over them and isolate each one's failures.
"""
from __future__ import annotations

from app.platforms.base import BasePlatform, RawProfile
from app.platforms.facebook import FacebookPlatform
from app.platforms.google import GooglePlatform
from app.platforms.instagram import InstagramPlatform
from app.platforms.linkedin import LinkedInPlatform
from app.platforms.threads import ThreadsPlatform
from app.platforms.whatsapp import WhatsAppPlatform
from app.platforms.x_platform import XPlatform
from app.platforms.youtube import YouTubePlatform

ALL_PLATFORMS: list[type[BasePlatform]] = [
    GooglePlatform,
    LinkedInPlatform,
    XPlatform,
    YouTubePlatform,
    InstagramPlatform,
    FacebookPlatform,
    ThreadsPlatform,
    WhatsAppPlatform,
]

__all__ = ["BasePlatform", "RawProfile", "ALL_PLATFORMS"]
