from __future__ import annotations

import json
from datetime import datetime
from fastapi import FastAPI, HTTPException, Query
from sqlalchemy import DateTime, String, Text, and_, func, or_, select
from sqlalchemy.orm import Mapped, mapped_column

from poetry_common.cache import cache_get, cache_set, get_redis_client
from poetry_common.config import get_env
from poetry_common.db import Base, make_engine, make_session_factory, init_database
from poetry_common.observability import instrument_api

SERVICE = "search-service"
engine = make_engine(get_env("DATABASE_URL"))
SessionLocal = make_session_factory(engine)
redis_client = get_redis_client()


class SearchDocument(Base):
    __tablename__ = "search_documents"
    poem_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    author_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    author_username: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    tags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    themes_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    tags_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    themes_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    visibility: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    poem_version: Mapped[int] = mapped_column(nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime, nullable=False)


class SearchTombstone(Base):
    __tablename__ = "search_tombstones"
    poem_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    deleted_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


app = FastAPI(title="Search Service", version="1.0.0")
instrument_api(app, SERVICE)


@app.on_event("startup")
def startup() -> None:
    init_database(engine, Base)


@app.get("/health")
def health():
    return {"service": SERVICE, "status": "ok"}


@app.get("/search")
def search(q: str = Query(min_length=2, max_length=80), limit: int = Query(default=20, ge=1, le=50)):
    normalized = " ".join(q.lower().split())
    cache_key = f"search:{normalized}:{limit}"
    cached = cache_get(redis_client, cache_key)
    if cached is not None:
        return cached

    escaped_query = normalized.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped_query}%"
    with SessionLocal() as db:
        statement = select(SearchDocument).where(
            SearchDocument.visibility == "PUBLIC",
            or_(
                func.lower(SearchDocument.title).like(pattern, escape="\\"),
                func.lower(SearchDocument.content).like(pattern, escape="\\"),
                func.lower(SearchDocument.tags_text).like(pattern, escape="\\"),
                func.lower(SearchDocument.themes_text).like(pattern, escape="\\"),
            ),
        ).order_by(SearchDocument.created_at.desc()).limit(limit)
        rows = db.scalars(statement).all()
        items = []
        for row in rows:
            items.append({
                "poem_id": row.poem_id,
                "author_id": row.author_id,
                "author_username": row.author_username,
                "title": row.title,
                "excerpt": row.content[:220],
                "tags": json.loads(row.tags_json or "[]"),
                "themes": json.loads(row.themes_json or "[]"),
                "created_at": row.created_at.isoformat(),
            })
        result = {"query": q, "items": items, "count": len(items)}
        cache_set(redis_client, cache_key, result, ttl=20)
        return result
