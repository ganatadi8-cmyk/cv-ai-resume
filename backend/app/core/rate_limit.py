import time

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.rate_limit import RateLimit

WINDOW_SECONDS = 3600


def _caller_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64] or "unknown"
    return (request.client.host if request.client else "unknown")[:64]


def enforce_ai_rate_limit(request: Request, client_id: str | None, db: Session) -> None:
    limit = get_settings().rate_limit_requests_per_hour
    now = int(time.time())
    window_id = now // WINDOW_SECONDS
    retry_after = max(1, WINDOW_SECONDS - (now % WINDOW_SECONDS))

    identity = f"client:{client_id}" if client_id else f"ip:{_caller_ip(request)}"
    key = identity[:128]

    row = db.get(RateLimit, key)
    if row is None:
        row = RateLimit(key=key, window_id=window_id, count=1)
        db.add(row)
        db.commit()
        return

    if row.window_id != window_id:
        row.window_id = window_id
        row.count = 1
        db.commit()
        return

    if row.count >= limit:
        raise HTTPException(
            status_code=429,
            detail="Hourly AI usage limit reached. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    row.count += 1
    db.commit()
