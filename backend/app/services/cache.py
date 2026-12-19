import threading
import time
from typing import Any, Optional, Tuple
from app.config import get_settings

_lock = threading.Lock()
_store: dict[str, Tuple[float, Any]] = {}


def cache_get(key: str) -> Optional[Any]:
    now = time.time()
    with _lock:
        item = _store.get(key)
        if not item:
            return None
        expires_at, value = item
        if now >= expires_at:
            _store.pop(key, None)
            return None
        return value


def cache_set(key: str, value: Any, ttl_seconds: Optional[int] = None) -> None:
    ttl = ttl_seconds if ttl_seconds is not None else get_settings().cache_ttl_seconds
    with _lock:
        _store[key] = (time.time() + ttl, value)


def cache_stats() -> dict:
    now = time.time()
    with _lock:
        active = sum(1 for exp, _ in _store.values() if exp > now)
        return {"entries": len(_store), "active_entries": active}
