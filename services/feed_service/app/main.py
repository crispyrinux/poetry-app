from __future__ import annotations

import base64
import json
from datetime import datetime
from fastapi import FastAPI, HTTPException, Query
from sqlalchemy import DateTime, Integer, String, Text, and_, or_, select
from sqlalchemy.orm import Mapped, mapped_column

from poetry_common.cache import cache_delete_pattern, cache_get, cache_set, get_redis_client
from poetry_common.config import get_env
from poetry_common.db import Base, make_engine, make_session_factory, init_database
from poetry_common.observability import instrument_api
from poetry_common.models import utcnow

SERVICE = "public-feed-service"
engine = make_engine(get_env("DATABASE_URL"))
SessionLocal = make_session_factory(engine)
redis_client = get_redis_client()


class FeedItem(Base):
    __tablename__ = "feed_items"
    poem_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    author_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    author_username: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    author_display_name: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    author_bio: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    author_avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    visibility: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    poem_version: Mapped[int] = mapped_column(Integer, nullable=False)
    analysis_status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    auto_tags_ready: Mapped[bool] = mapped_column(default=False, nullable=False)
    themes_ready: Mapped[bool] = mapped_column(default=False, nullable=False)
    like_updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    tags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    themes_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    like_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class FeedProfile(Base):
    __tablename__ = "feed_profiles"
    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    username: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    bio: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class FeedTombstone(Base):
    __tablename__ = "feed_tombstones"
    poem_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    deleted_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


app = FastAPI(title="Public Feed Service", version="1.0.0")
instrument_api(app, SERVICE)


@app.on_event("startup")
def startup() -> None:
    init_database(engine, Base)


@app.get("/health")
def health():
    return {"service": SERVICE, "status": "ok"}


def make_cursor(item: FeedItem) -> str:
    raw = json.dumps({"created_at": item.created_at.isoformat(), "poem_id": item.poem_id}).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def parse_cursor(cursor: str | None):
    if not cursor:
        return None
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
        return datetime.fromisoformat(data["created_at"]), str(data["poem_id"])
    except (ValueError, KeyError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Cursor pagination tidak valid.") from exc


def serialize(item: FeedItem) -> dict:
    return {
        "poem_id": item.poem_id,
        "author_id": item.author_id,
        "author_username": item.author_username,
        "author_display_name": item.author_display_name or item.author_username,
        "author_bio": item.author_bio,
        "author_avatar_url": item.author_avatar_url,
        "title": item.title,
        "content": item.content,
        "excerpt": item.content[:220],
        "visibility": item.visibility,
        "poem_version": item.poem_version,
        "analysis_status": item.analysis_status,
        "auto_tags_ready": item.auto_tags_ready,
        "themes_ready": item.themes_ready,
        "tags": json.loads(item.tags_json or "[]"),
        "themes": json.loads(item.themes_json or "[]"),
        "like_count": item.like_count,
        "created_at": item.created_at.isoformat(),
        "updated_at": item.updated_at.isoformat(),
    }


def read_page(query, limit: int, cursor: str | None, cache_key: str, sort: str = "latest"):
    cached = cache_get(redis_client, cache_key)
    if cached is not None:
        return cached
    decoded = parse_cursor(cursor)
    with SessionLocal() as db:
        statement = query
        if decoded:
            cursor_time, cursor_id = decoded
            statement = statement.where(
                or_(
                    FeedItem.created_at < cursor_time,
                    and_(FeedItem.created_at == cursor_time, FeedItem.poem_id < cursor_id),
                )
            )
        if sort == "popular":
            statement = statement.order_by(FeedItem.like_count.desc(), FeedItem.created_at.desc(), FeedItem.poem_id.desc())
        else:
            statement = statement.order_by(FeedItem.created_at.desc(), FeedItem.poem_id.desc())
        statement = statement.limit(limit + 1)
        rows = db.scalars(statement).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        items = [serialize(row) for row in rows]
        next_cursor = make_cursor(rows[-1]) if has_more and rows and sort == "latest" else None
        if sort == "popular":
            has_more = False
        result = {"items": items, "next_cursor": next_cursor, "has_more": has_more}
        cache_set(redis_client, cache_key, result, ttl=25)
        return result


@app.get("/feed")
def get_feed(
    limit: int = Query(default=20, ge=1, le=50),
    cursor: str | None = None,
    sort: str = Query(default="latest", pattern="^(latest|popular)$"),
):
    # Popular feed uses a fresh first page in this MVP; cursor-based latest stays stable.
    if sort == "popular":
        cursor = None
    key = f"feed:{sort}:{limit}:{cursor or 'first'}"
    query = select(FeedItem).where(FeedItem.visibility == "PUBLIC")
    return read_page(query, limit, cursor, key, sort)


@app.get("/users/{user_id}/poems")
def get_user_poems(user_id: str, limit: int = Query(default=20, ge=1, le=50), cursor: str | None = None):
    key = f"feed:user:{user_id}:{limit}:{cursor or 'first'}"
    query = select(FeedItem).where(FeedItem.visibility == "PUBLIC", FeedItem.author_id == user_id)
    return read_page(query, limit, cursor, key)


@app.get("/poems/{poem_id}")
def get_public_poem(poem_id: str):
    key = f"feed:poem:{poem_id}"
    cached = cache_get(redis_client, key)
    if cached is not None:
        return cached
    with SessionLocal() as db:
        item = db.get(FeedItem, poem_id)
        if item is None or item.visibility != "PUBLIC":
            raise HTTPException(status_code=404, detail="Puisi publik tidak ditemukan.")
        result = serialize(item)
        cache_set(redis_client, key, result, ttl=60)
        return result
