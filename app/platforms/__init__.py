"""Platform adapter dispatcher — routes a draft to the correct platform publisher."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

# ─────────────────────────────────────────────────────────────────────────────
# Credential loader (env vars only — no secrets in code)
# ─────────────────────────────────────────────────────────────────────────────

_PLATFORM_ENV_KEYS = {
    "linkedin": ["CONTENTOS_LINKEDIN_ACCESS_TOKEN", "LINKEDIN_ACCESS_TOKEN"],
    "x":        ["CONTENTOS_X_ACCESS_TOKEN", "X_ACCESS_TOKEN", "TWITTER_ACCESS_TOKEN"],
    "youtube":  ["CONTENTOS_YOUTUBE_API_KEY", "YOUTUBE_API_KEY", "GOOGLE_API_KEY"],
    "facebook": ["CONTENTOS_FACEBOOK_PAGE_ACCESS_TOKEN", "FACEBOOK_PAGE_ACCESS_TOKEN"],
    "instagram":["CONTENTOS_FACEBOOK_PAGE_ACCESS_TOKEN", "CONTENTOS_INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_ACCESS_TOKEN"],
    "github":   ["CONTENTOS_GITHUB_TOKEN", "GITHUB_TOKEN"],
    "website":  ["CONTENTOS_WEBSITE_WEBHOOK_URL", "WEBSITE_WEBHOOK_URL"],
}

SUPPORTED_BRANDS = ("justmemedia", "lexsort")


def normalize_brand(brand: str = "") -> str:
    """Normalize a brand slug to one of SUPPORTED_BRANDS."""
    b = (brand or "").strip().lower().replace(" ", "")
    if b in SUPPORTED_BRANDS:
        return b
    if "lexsort" in b:
        return "lexsort"
    return "justmemedia"


def brand_env(brand: str, *keys: str, default: str = "") -> str:
    """Look up a brand-scoped env var first, then fall back to the base key."""
    b = normalize_brand(brand).upper()
    candidates: list[str] = []
    for key in keys:
        suffix = key[len("CONTENTOS_"):] if key.startswith("CONTENTOS_") else key
        candidates.append(f"CONTENTOS_{b}_{suffix}")
    candidates.extend(keys)
    for key in candidates:
        val = os.environ.get(key, "").strip()
        if val:
            return val
    return default


def load_platform_credential(platform: str, brand: str = "justmemedia") -> Optional[str]:
    """Return the first available credential env var for a platform/brand, or None."""
    keys = _PLATFORM_ENV_KEYS.get(platform.lower(), [])
    val = brand_env(brand, *keys) if keys else ""
    if val:
        return val
    if platform.lower() == "x":
        for extra in ("CONTENTOS_X_OAUTH_ACCESS_TOKEN", "CONTENTOS_X_CLIENT_ID"):
            extra_val = brand_env(brand, extra)
            if extra_val:
                return extra_val
    return None


def is_platform_configured(platform: str, brand: str = "justmemedia") -> bool:
    """True if at least one credential env var is set for the platform/brand."""
    return load_platform_credential(platform, brand=brand) is not None


# ─────────────────────────────────────────────────────────────────────────────
# Result type
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class PublishResult:
    ok: bool
    platform: str
    post_id: str = ""
    live_url: str = ""
    error: str = ""


# ─────────────────────────────────────────────────────────────────────────────
# Lazy adapter imports (avoid requiring optional deps at startup)
# ─────────────────────────────────────────────────────────────────────────────

_adapter_cache: dict[str, object] = {}


def _get_adapter(platform: str):
    """Import and cache the adapter for a platform."""
    if platform in _adapter_cache:
        return _adapter_cache[platform]

    mod = __import__(
        f"app.platforms.{platform.lower()}",
        fromlist=["publish"],
    )
    _adapter_cache[platform] = mod
    return mod


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def load_media_bytes(media_url: str) -> bytes:
    """Load media bytes from a local /api/media/ path or an HTTP(S) URL."""
    if not media_url:
        return b""
    if media_url.startswith("/api/media/"):
        from pathlib import Path
        from app.server import MEDIA_DIR
        name = Path(media_url).name
        p = MEDIA_DIR / name
        if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
            return p.read_bytes()
        return b""
    if media_url.startswith(("http://", "https://")):
        import urllib.request
        with urllib.request.urlopen(media_url, timeout=30) as resp:
            return resp.read()
    return b""


def publish(draft_id: int, title: str, body: str, platform: str,
            image_url: str = "", media_url: str = "",
            brand: str = "justmemedia") -> PublishResult:
    """Publish a draft to the given platform/brand using the real platform API.

    Returns a PublishResult with ok/post_id/live_url or error.
    """
    platform_key = platform.lower().strip()
    if platform_key not in _PLATFORM_ENV_KEYS:
        return PublishResult(ok=False, platform=platform,
                             error=f"Unknown platform: {platform}")

    resolved_brand = normalize_brand(brand)
    if not is_platform_configured(platform_key, brand=resolved_brand):
        return PublishResult(ok=False, platform=platform,
                             error=f"No credentials configured for {platform} ({resolved_brand}). "
                                   f"Set one of: {', '.join(_PLATFORM_ENV_KEYS[platform_key])}")

    try:
        adapter = _get_adapter(platform_key)
        return adapter.publish(
            draft_id=draft_id,
            title=title[:200],
            body=body,
            image_url=image_url,
            media_url=media_url,
            brand=resolved_brand,
        )
    except Exception as exc:  # noqa: BLE001 — surface any adapter failure
        return PublishResult(ok=False, platform=platform, error=str(exc))
