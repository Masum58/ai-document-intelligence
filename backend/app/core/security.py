import re
import secrets
from pathlib import Path
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import APIKeyHeader
from redis import Redis

from .config import settings
from ..pipeline.processor import SUPPORTED

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

_EXEC_SIGNATURES = (
    b"MZ",            # Windows PE / DOS executable
    b"\x7fELF",       # Linux ELF binary
    b"\xcf\xfa\xed\xfe",  # macOS Mach-O 64-bit
    b"\xfe\xed\xfa\xcf",
    b"\xca\xfe\xba\xbe",  # Mach-O universal / Java class
    b"#!",            # Shell script
)


def sanitize_filename(filename: str) -> str:
    """Strip directory components and unsafe characters to prevent path traversal."""
    base = Path(filename or "upload").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return cleaned[:180] or "upload"


def validate_upload_bytes(filename: str, content: bytes) -> str:
    """Validate extension, size limit, and block executable payloads.

    Corrupted or empty files with supported extensions are intentionally allowed into the
    pipeline so they are tracked as failed jobs and can be inspected/reprocessed.
    """
    ext = Path(filename or "").suffix.lower()
    if ext not in SUPPORTED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(SUPPORTED)}",
        )
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File '{filename}' exceeds {settings.max_upload_mb} MB limit",
        )
    for sig in _EXEC_SIGNATURES:
        if content.startswith(sig):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Executable content rejected for '{filename}'",
            )
    return ext.lstrip(".")


def require_api_key(api_key: str = Depends(_api_key_header)) -> None:
    """Enforce X-API-Key when API_KEY is configured in environment."""
    expected = settings.api_key.strip()
    if not expected:
        return
    if not api_key or not secrets.compare_digest(api_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key",
        )


def rate_limit(bucket: str = "api", max_requests: int = 120, window_seconds: int = 60):
    """FastAPI dependency enforcing per-IP Redis sliding counter rate limits."""

    def _checker(request: Request) -> None:
        client_ip = request.client.host if request.client else "unknown"
        key = f"rl:{bucket}:{client_ip}"
        try:
            r = Redis.from_url(settings.redis_url, socket_connect_timeout=1)
            count = r.incr(key)
            if count == 1:
                r.expire(key, window_seconds)
            if count > max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded. Please try again shortly.",
                )
        except HTTPException:
            raise
        except Exception:
            # Fail open if Redis is temporarily unavailable
            return

    return _checker
