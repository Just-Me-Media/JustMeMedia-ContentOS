"""Cloudflare R2 / S3-compatible public media uploader using standard-library SigV4."""

from __future__ import annotations

import hashlib
import hmac
import mimetypes
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


def r2_configured() -> bool:
    """Return True when all required Cloudflare R2 upload credentials are present."""
    has_endpoint = bool(os.environ.get("R2_ENDPOINT", "").strip() or os.environ.get("R2_ACCOUNT_ID", "").strip())
    return bool(
        has_endpoint
        and os.environ.get("R2_ACCESS_KEY_ID", "").strip()
        and os.environ.get("R2_SECRET_ACCESS_KEY", "").strip()
        and os.environ.get("R2_BUCKET", "").strip()
        and os.environ.get("R2_PUBLIC_BASE_URL", "").strip()
    )


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sigv4_headers(method: str, endpoint_url: str, object_path: str, payload: bytes,
                   content_type: str, access_key: str, secret_key: str, region: str = "auto") -> dict[str, str]:
    parsed = urllib.parse.urlparse(endpoint_url)
    host = parsed.netloc
    now = datetime.now(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(payload).hexdigest()

    canonical_headers = (
        f"content-type:{content_type}\n"
        f"host:{host}\n"
        f"x-amz-content-sha256:{payload_hash}\n"
        f"x-amz-date:{amz_date}\n"
    )
    signed_headers = "content-type;host;x-amz-content-sha256;x-amz-date"
    canonical_request = "\n".join([
        method,
        object_path,
        "",
        canonical_headers,
        signed_headers,
        payload_hash,
    ])
    scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join([
        "AWS4-HMAC-SHA256",
        amz_date,
        scope,
        hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
    ])
    k_date = _sign(f"AWS4{secret_key}".encode("utf-8"), date_stamp)
    k_region = _sign(k_date, region)
    k_service = _sign(k_region, "s3")
    k_signing = _sign(k_service, "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    auth = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return {
        "Content-Type": content_type,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
        "Authorization": auth,
    }


def upload_media_file(filepath: Path, key_prefix: str = "contentos") -> str:
    """Upload a local media file to Cloudflare R2 and return its public HTTPS URL."""
    if not r2_configured():
        raise RuntimeError("Cloudflare R2 is not configured.")
    if not filepath.is_file():
        raise FileNotFoundError(f"Media file not found: {filepath}")

    account_id = os.environ.get("R2_ACCOUNT_ID", "").strip()
    endpoint = os.environ.get("R2_ENDPOINT", "").strip() or f"https://{account_id}.r2.cloudflarestorage.com"
    endpoint = endpoint.rstrip("/")
    bucket = os.environ.get("R2_BUCKET", "").strip()
    access_key = os.environ.get("R2_ACCESS_KEY_ID", "").strip()
    secret_key = os.environ.get("R2_SECRET_ACCESS_KEY", "").strip()
    public_base = os.environ.get("R2_PUBLIC_BASE_URL", "").strip().rstrip("/")

    data = filepath.read_bytes()
    content_type = mimetypes.guess_type(filepath.name)[0] or "application/octet-stream"
    object_key = f"{key_prefix.strip('/')}/{filepath.name}" if key_prefix else filepath.name
    object_path = f"/{bucket}/{urllib.parse.quote(object_key, safe='/')}"

    headers = _sigv4_headers("PUT", endpoint, object_path, data, content_type, access_key, secret_key)
    req = urllib.request.Request(f"{endpoint}{object_path}", data=data, headers=headers, method="PUT")
    with urllib.request.urlopen(req, timeout=30) as resp:
        if resp.status not in (200, 201, 204):
            raise RuntimeError(f"R2 upload failed with HTTP {resp.status}")
    return f"{public_base}/{object_key}"


def ensure_public_media_url(media_url: str) -> tuple[str, str]:
    """Return (public_https_url, error_message) for a media URL."""
    raw = (media_url or "").strip()
    if not raw:
        return "", ""
    if raw.startswith(("http://", "https://")):
        return raw, ""
    if raw.startswith("/api/media/"):
        if not r2_configured():
            return "", (
                "Local /api/media/ images cannot be fetched by Instagram directly. "
                "Configure Cloudflare R2 keys in Settings → Accounts & Keys to auto-upload public media."
            )
        from app.server import MEDIA_DIR
        fp = MEDIA_DIR / Path(raw).name
        try:
            return upload_media_file(fp), ""
        except Exception as exc:
            return "", f"Public R2 upload failed: {exc}"
    return "", "Unsupported media URL format."
