from typing import Any, Dict, Optional
from sqlalchemy.orm import Session
from app.models import SystemLog


def log_event(
    db: Session,
    event_type: str,
    message: str,
    severity: str = "info",
    actor_user_id: Optional[int] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> None:
    try:
        entry = SystemLog(
            actor_user_id=actor_user_id,
            event_type=event_type,
            severity=severity,
            message=message,
            metadata_json=metadata or {},
        )
        db.add(entry)
        db.commit()
    except Exception:
        db.rollback()
