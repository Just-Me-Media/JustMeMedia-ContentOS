"""Website / CMS webhook publisher for JustMeMedia and LexSort domains.

Posts approved drafts as signed JSON payloads to a brand's configured blog/CMS
webhook endpoint.

Requires (per brand or base fallback):
  - CONTENTOS_WEBSITE_WEBHOOK_URL (or CONTENTOS_<BRAND>_WEBSITE_WEBHOOK_URL)
Optional:
  - CONTENTOS_WEBSITE_SECRET (HMAC-SHA256 X-ContentOS-Signature header)
  - CONTENTOS_WEBSITE_SITE_URL (base URL used to build fallback live links)
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import socket
import urllib.error
import urllib.parse
import urllib.request

from app.platforms import PublishResult, brand_env
from app.media_host import ensure_public_media_url


def validate_webhook_destination(url: str) -> str:
    """Validate destination URL to reduce SSRF risk while allowing localhost tests."""
    parsed = urllib.parse.urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Website webhook URL must use http:// or https:// with a valid host.")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("Website webhook URL is missing a hostname.")
    if host in ("localhost", "127.0.0.1", "::1"):
        return url.strip()
    if parsed.scheme != "https":
        raise ValueError("Remote website webhook URLs must use https://.")
    try:
        ip = ipaddress.ip_address(host)
        ips = [ip]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
            ips = [ipaddress.ip_address(info[4][0]) for info in infos if info[4]]
        except OSError:
            ips = []
    for addr in ips:
        if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved or addr.is_multicast:
            raise ValueError(f"Blocked non-public destination address: {addr}")
    return url.strip()


def _webhook_url(brand: str = "justmemedia") -> str:
    return brand_env(brand, "CONTENTOS_WEBSITE_WEBHOOK_URL", "WEBSITE_WEBHOOK_URL")


def _secret(brand: str = "justmemedia") -> str:
    return brand_env(brand, "CONTENTOS_WEBSITE_SECRET", "WEBSITE_SECRET")


def _site_url(brand: str = "justmemedia") -> str:
    return brand_env(brand, "CONTENTOS_WEBSITE_SITE_URL", "WEBSITE_SITE_URL").rstrip("/")


def publish(draft_id: int, title: str, body: str,
            image_url: str = "", media_url: str = "",
            brand: str = "justmemedia") -> PublishResult:
    """Publish an approved draft to the brand's Website / CMS webhook endpoint."""
    raw_url = _webhook_url(brand)
    if not raw_url:
        return PublishResult(
            ok=False, platform="website",
            error=f"Website webhook URL not configured for {brand}. Set CONTENTOS_{brand.upper()}_WEBSITE_WEBHOOK_URL.",
        )
    try:
        target_url = validate_webhook_destination(raw_url)
    except ValueError as exc:
        return PublishResult(ok=False, platform="website", error=str(exc))

    resolved_media = image_url or media_url
    if resolved_media.startswith("/api/media/"):
        pub_url, _ = ensure_public_media_url(resolved_media)
        if pub_url:
            resolved_media = pub_url

    payload = {
        "event": "contentos.publish",
        "draft_id": draft_id,
        "brand": brand,
        "title": title,
        "body": body,
        "media_url": resolved_media,
    }
    raw_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "JustMeMedia-ContentOS/1.1",
    }
    secret = _secret(brand)
    if secret:
        sig = hmac.new(secret.encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()
        headers["X-ContentOS-Signature"] = f"sha256={sig}"

    req = urllib.request.Request(target_url, data=raw_bytes, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            text = resp.read().decode("utf-8", errors="ignore")
            data = json.loads(text) if text.strip().startswith("{") else {}
        post_id = str(data.get("id") or data.get("post_id") or data.get("slug") or f"web-{draft_id}")
        live_url = str(data.get("live_url") or data.get("url") or "")
        if not live_url and _site_url(brand):
            live_url = f"{_site_url(brand)}/{post_id}"
        return PublishResult(ok=True, platform="website", post_id=post_id, live_url=live_url)
    except urllib.error.HTTPError as exc:
        err = exc.read().decode("utf-8", errors="ignore")[:500]
        return PublishResult(ok=False, platform="website", error=f"Website webhook {exc.code}: {err}")
    except Exception as exc:
        return PublishResult(ok=False, platform="website", error=str(exc))
