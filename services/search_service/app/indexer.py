from __future__ import annotations

import json
from datetime import datetime
from sqlalchemy import DateTime, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from poetry_common.cache import cache_delete_pattern, get_redis_client
from poetry_common.config import get_env
from poetry_common.db import Base, make_engine, make_session_factory, init_database
from poetry_common.events import consume_forever
from poetry_common.models import ProcessedEvent
from poetry_common.observability import start_worker_metrics
from app.main import SearchDocument, SearchTombstone

SERVICE = "search-indexer-worker"
QUEUE_NAME = "search.index.events"
engine = make_engine(get_env("DATABASE_URL"))
SessionLocal = make_session_factory(engine)
redis_client = get_redis_client()


def parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)


def handle_event(event: dict) -> None:
    event_id = event["event_id"]
    event_type = event["event_type"]
    data = event["data"]
    poem_id = data["poem_id"]
    with SessionLocal.begin() as db:
        if db.get(ProcessedEvent, event_id):
            return
        tombstone = db.get(SearchTombstone, poem_id)
        if tombstone is not None and event_type != "poem.deleted":
            db.add(ProcessedEvent(event_id=event_id, event_type=event_type))
            return
        if event_type == "poem.deleted":
            row = db.get(SearchDocument, poem_id)
            if row is not None:
                db.delete(row)
            if tombstone is None:
                db.add(SearchTombstone(poem_id=poem_id, deleted_at=datetime.utcnow()))
        elif event_type in {"poem.created", "poem.updated"}:
            row = db.get(SearchDocument, poem_id)
            version = int(data.get("poem_version", 1))
            if row is None:
                row = SearchDocument(
                    poem_id=poem_id,
                    author_id=data["author_id"],
                    author_username=data["author_username"],
                    title=data["title"],
                    content=data["content"],
                    visibility=data.get("visibility", "PUBLIC"),
                    poem_version=version,
                    created_at=parse_datetime(data["created_at"]),
                )
                db.add(row)
            elif version >= row.poem_version:
                row.author_id = data["author_id"]
                row.author_username = data["author_username"]
                row.title = data["title"]
                row.content = data["content"]
                row.visibility = data.get("visibility", "PUBLIC")
                row.poem_version = version
                if version > 1:
                    row.tags_json = "[]"
                    row.themes_json = "[]"
                    row.tags_text = ""
                    row.themes_text = ""
        elif event_type == "poem.analyzed":
            row = db.get(SearchDocument, poem_id)
            version = int(data.get("poem_version", 0))
            if row is None and data.get("poem_snapshot"):
                snapshot = data["poem_snapshot"]
                row = SearchDocument(
                    poem_id=poem_id,
                    author_id=snapshot.get("author_id") or "unknown",
                    author_username=snapshot.get("author_username") or "unknown",
                    title=snapshot.get("title", ""),
                    content=snapshot.get("content", ""),
                    visibility=snapshot.get("visibility", "PUBLIC"),
                    poem_version=version,
                    created_at=parse_datetime(snapshot.get("created_at") or event["occurred_at"]),
                )
                db.add(row)
            if row is not None and version >= row.poem_version:
                if data.get("analysis_type") == "auto_tagging":
                    tags = data.get("tags", [])
                    row.tags_json = json.dumps(tags, ensure_ascii=False)
                    row.tags_text = " ".join(tag.get("keyword", "") for tag in tags)
                elif data.get("analysis_type") == "theme_extraction":
                    themes = data.get("themes", [])
                    row.themes_json = json.dumps(themes, ensure_ascii=False)
                    row.themes_text = " ".join(theme.get("theme", "") for theme in themes)
        db.add(ProcessedEvent(event_id=event_id, event_type=event_type))
    cache_delete_pattern(redis_client, "search:*")


def main() -> None:
    init_database(engine, Base)
    start_worker_metrics(9112, SERVICE)
    consume_forever(QUEUE_NAME, ["poem.created", "poem.updated", "poem.deleted", "poem.analyzed"], handle_event, SERVICE)


if __name__ == "__main__":
    main()
