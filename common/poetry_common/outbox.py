from __future__ import annotations

from datetime import datetime, timedelta
import json
import logging
import time
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import make_engine, make_session_factory
from .events import publish_event
from .models import OutboxEvent, Base, utcnow

logger = logging.getLogger(__name__)


def add_outbox_event(db: Session, event: dict) -> None:
    db.add(
        OutboxEvent(
            event_id=event["event_id"],
            event_type=event["event_type"],
            payload=json.dumps(event, ensure_ascii=False),
        )
    )


def run_outbox_publisher(database_url: str, service_name: str) -> None:
    engine = make_engine(database_url)
    factory = make_session_factory(engine)
    Base.metadata.create_all(engine)
    logger.info("Outbox publisher %s started", service_name)

    while True:
        try:
            published_one = False
            with factory.begin() as db:
                statement = (
                    select(OutboxEvent)
                    .where(OutboxEvent.published_at.is_(None))
                    .order_by(OutboxEvent.created_at)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
                row = db.scalar(statement)
                if row is not None:
                    event = json.loads(row.payload)
                    try:
                        publish_event(event)
                        row.published_at = utcnow()
                        row.last_error = None
                        published_one = True
                    except Exception as exc:
                        row.attempts += 1
                        row.last_error = str(exc)[:2000]
                        logger.warning("Outbox %s belum terkirim (%s kali): %s", row.event_id, row.attempts, exc)
            if not published_one:
                time.sleep(1)
        except KeyboardInterrupt:
            break
        except Exception:
            logger.exception("Outbox publisher %s mengalami error", service_name)
            time.sleep(3)
