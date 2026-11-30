from __future__ import annotations

import json
from datetime import datetime
from sqlalchemy import select
from poetry_common.cache import cache_delete_pattern, get_redis_client
from poetry_common.config import get_env
from poetry_common.db import Base, make_engine, make_session_factory, init_database
from poetry_common.events import consume_forever
from poetry_common.models import ProcessedEvent, utcnow
from poetry_common.observability import start_worker_metrics
from app.main import FeedItem, FeedProfile, FeedTombstone

SERVICE = "feed-projector-worker"
QUEUE_NAME = "feed.projection.events"
engine = make_engine(get_env("DATABASE_URL"))
SessionLocal = make_session_factory(engine)
redis_client = get_redis_client()


def parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)


def handle_event(event: dict) -> None:
    event_id = event["event_id"]
    event_type = event["event_type"]
    data = event["data"]
    with SessionLocal.begin() as db:
        if db.get(ProcessedEvent, event_id):
            return

        poem_id = data.get("poem_id")
        tombstone = db.get(FeedTombstone, poem_id) if poem_id else None
        if tombstone is not None and event_type != "poem.deleted":
            db.add(ProcessedEvent(event_id=event_id, event_type=event_type))
            return

        if event_type in {"poem.created", "poem.updated"}:
            poem_id = data["poem_id"]
            item = db.get(FeedItem, poem_id)
            version = int(data.get("poem_version", 1))
            profile = db.get(FeedProfile, data["author_id"])
            if item is None:
                item = FeedItem(
                    poem_id=poem_id,
                    author_id=data["author_id"],
                    author_username=data["author_username"],
                    author_display_name=profile.display_name if profile else data.get("author_username", ""),
                    author_bio=profile.bio if profile else "",
                    author_avatar_url=profile.avatar_url if profile else None,
                    title=data["title"],
                    content=data["content"],
                    visibility=data.get("visibility", "PUBLIC"),
                    poem_version=version,
                    analysis_status="PENDING",
                    auto_tags_ready=False,
                    themes_ready=False,
                    tags_json="[]",
                    themes_json="[]",
                    like_count=0,
                    created_at=parse_datetime(data["created_at"]),
                    updated_at=parse_datetime(data.get("updated_at", data["created_at"])),
                )
                db.add(item)
            elif version >= item.poem_version:
                if version > item.poem_version:
                    item.tags_json = "[]"
                    item.themes_json = "[]"
                    item.analysis_status = "PENDING"
                    item.auto_tags_ready = False
                    item.themes_ready = False
                item.author_id = data["author_id"]
                item.author_username = data["author_username"]
                if profile is not None:
                    item.author_display_name = profile.display_name
                    item.author_bio = profile.bio
                    item.author_avatar_url = profile.avatar_url
                item.title = data["title"]
                item.content = data["content"]
                item.visibility = data.get("visibility", "PUBLIC")
                item.poem_version = version
                item.updated_at = parse_datetime(data.get("updated_at", data["created_at"]))

        elif event_type == "poem.deleted":
            item = db.get(FeedItem, data["poem_id"])
            if item is not None:
                db.delete(item)
            if db.get(FeedTombstone, data["poem_id"]) is None:
                db.add(FeedTombstone(poem_id=data["poem_id"], deleted_at=utcnow()))

        elif event_type == "poem.analyzed":
            item = db.get(FeedItem, data["poem_id"])
            version = int(data.get("poem_version", 0))
            if item is None and data.get("poem_snapshot"):
                snapshot = data["poem_snapshot"]
                snapshot_author_id = snapshot.get("author_id") or "unknown"
                profile = db.get(FeedProfile, snapshot_author_id)
                item = FeedItem(
                    poem_id=data["poem_id"],
                    author_id=snapshot_author_id,
                    author_username=snapshot.get("author_username") or "unknown",
                    author_display_name=profile.display_name if profile else (snapshot.get("author_username") or "unknown"),
                    author_bio=profile.bio if profile else "",
                    author_avatar_url=profile.avatar_url if profile else None,
                    title=snapshot.get("title", ""),
                    content=snapshot.get("content", ""),
                    visibility=snapshot.get("visibility", "PUBLIC"),
                    poem_version=version,
                    analysis_status="PENDING",
                    auto_tags_ready=False,
                    themes_ready=False,
                    tags_json="[]",
                    themes_json="[]",
                    like_count=0,
                    created_at=parse_datetime(snapshot.get("created_at") or event["occurred_at"]),
                    updated_at=parse_datetime(snapshot.get("updated_at") or snapshot.get("created_at") or event["occurred_at"]),
                )
                db.add(item)
            if item is not None and version >= item.poem_version:
                if data.get("analysis_type") == "auto_tagging":
                    item.tags_json = json.dumps(data.get("tags", []), ensure_ascii=False)
                    item.auto_tags_ready = True
                elif data.get("analysis_type") == "theme_extraction":
                    item.themes_json = json.dumps(data.get("themes", []), ensure_ascii=False)
                    item.themes_ready = True
                item.analysis_status = "COMPLETED" if item.auto_tags_ready and item.themes_ready else "PROCESSING"

        elif event_type in {"user.registered", "profile.updated"}:
            profile = db.get(FeedProfile, data["user_id"])
            if profile is None:
                profile = FeedProfile(
                    user_id=data["user_id"],
                    username=data["username"],
                    display_name=data.get("display_name") or data["username"],
                    bio=data.get("bio", ""),
                    avatar_url=data.get("avatar_url"),
                    updated_at=parse_datetime(data.get("updated_at") or event["occurred_at"]),
                )
                db.add(profile)
            else:
                profile.username = data["username"]
                profile.display_name = data.get("display_name") or data["username"]
                profile.bio = data.get("bio", profile.bio)
                profile.avatar_url = data.get("avatar_url", profile.avatar_url)
                profile.updated_at = parse_datetime(data.get("updated_at") or event["occurred_at"])
            for item in db.scalars(select(FeedItem).where(FeedItem.author_id == data["user_id"])).all():
                item.author_display_name = profile.display_name
                item.author_bio = profile.bio
                item.author_avatar_url = profile.avatar_url

        elif event_type in {"like.created", "like.removed"}:
            item = db.get(FeedItem, data["poem_id"])
            if item is not None:
                event_time = parse_datetime(event.get("occurred_at", utcnow().isoformat()))
                if item.like_updated_at is None or event_time >= item.like_updated_at:
                    item.like_count = max(0, int(data.get("like_count", item.like_count)))
                    item.like_updated_at = event_time

        db.add(ProcessedEvent(event_id=event_id, event_type=event_type))

    cache_delete_pattern(redis_client, "feed:*")


def main() -> None:
    init_database(engine, Base)
    start_worker_metrics(9111, SERVICE)
    consume_forever(
        QUEUE_NAME,
        ["poem.created", "poem.updated", "poem.deleted", "poem.analyzed", "like.created", "like.removed", "profile.updated", "user.registered"],
        handle_event,
        SERVICE,
    )


if __name__ == "__main__":
    main()
