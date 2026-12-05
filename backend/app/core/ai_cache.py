import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session

from app.models.ai_cache import AICache


def make_cache_key(kind: str, payload: Any) -> str:
    serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(f"{kind}:{serialized}".encode("utf-8")).hexdigest()
    return digest


def get_cached_json(db: Session, cache_key: str) -> dict[str, Any] | None:
    row = db.get(AICache, cache_key)
    if row is None:
        return None
    try:
        return json.loads(row.payload_json)
    except json.JSONDecodeError:
        return None


def set_cached_json(db: Session, cache_key: str, kind: str, data: dict[str, Any]) -> None:
    serialized = json.dumps(data, ensure_ascii=False)
    existing = db.get(AICache, cache_key)
    if existing is None:
        db.add(AICache(cache_key=cache_key, kind=kind, payload_json=serialized))
    else:
        existing.payload_json = serialized
    db.commit()
