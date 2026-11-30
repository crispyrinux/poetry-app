from __future__ import annotations

import json
import uuid
from datetime import datetime
from sqlalchemy import DateTime, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column

from poetry_common.config import get_env
from poetry_common.db import Base, make_engine, make_session_factory, init_database
from poetry_common.events import consume_forever, create_event
from poetry_common.models import ProcessedEvent, utcnow
from poetry_common.observability import start_worker_metrics
from poetry_common.outbox import add_outbox_event
from app.themes import extract_themes

SERVICE = "theme-extraction-worker"
QUEUE_NAME = "analysis.theme-extraction.events"
engine = make_engine(get_env("DATABASE_URL"))
SessionLocal = make_session_factory(engine)


class ThemeResult(Base):
    __tablename__ = "theme_results"
    __table_args__ = (UniqueConstraint("poem_id", "poem_version", name="uq_theme_poem_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    poem_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    poem_version: Mapped[int] = mapped_column(nullable=False)
    themes_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class DeletedPoem(Base):
    __tablename__ = "deleted_poems"
    poem_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    deleted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)



def handle_event(event: dict) -> None:
    event_id = event["event_id"]
    event_type = event["event_type"]
    data = event["data"]
    poem_id = data["poem_id"]
    version = int(data.get("poem_version", 1))

    with SessionLocal.begin() as db:
        if db.get(ProcessedEvent, event_id):
            return
        tombstone = db.get(DeletedPoem, poem_id)
        if event_type != "poem.deleted" and tombstone is not None:
            db.add(ProcessedEvent(event_id=event_id, event_type=event_type))
            return
        if event_type == "poem.deleted":
            if tombstone is None:
                db.add(DeletedPoem(poem_id=poem_id))
            db.query(ThemeResult).filter(ThemeResult.poem_id == poem_id).delete(synchronize_session=False)
        else:
            themes = extract_themes(str(data.get("title", "")), str(data.get("content", "")))
            current = db.scalar(
                select(ThemeResult).where(
                    ThemeResult.poem_id == poem_id,
                    ThemeResult.poem_version == version,
                )
            )
            if current is None:
                db.add(ThemeResult(poem_id=poem_id, poem_version=version, themes_json=json.dumps(themes, ensure_ascii=False)))
            else:
                current.themes_json = json.dumps(themes, ensure_ascii=False)
                current.created_at = utcnow()

            result_event = create_event(
                "poem.analyzed",
                {
                    "poem_id": poem_id,
                    "poem_version": version,
                    "analysis_type": "theme_extraction",
                    "analysis_status": "completed",
                    "algorithm": "dictionary-scoring-v1",
                    "themes": themes,
                    "poem_snapshot": {
                        "author_id": data.get("author_id"),
                        "author_username": data.get("author_username"),
                        "title": data.get("title", ""),
                        "content": data.get("content", ""),
                        "visibility": data.get("visibility", "PUBLIC"),
                        "created_at": data.get("created_at"),
                        "updated_at": data.get("updated_at", data.get("created_at")),
                    },
                },
                correlation_id=event.get("correlation_id"),
            )
            add_outbox_event(db, result_event)
        db.add(ProcessedEvent(event_id=event_id, event_type=event_type))


def main() -> None:
    init_database(engine, Base)
    start_worker_metrics(9110, SERVICE)
    consume_forever(QUEUE_NAME, ["poem.created", "poem.updated", "poem.deleted"], handle_event, SERVICE)


if __name__ == "__main__":
    main()
