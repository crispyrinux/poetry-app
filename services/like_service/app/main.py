from __future__ import annotations

import uuid
from datetime import datetime
from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import DateTime, String, UniqueConstraint, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column

from poetry_common.db import Base, make_engine, make_session_factory, init_database
from poetry_common.config import get_env
from poetry_common.models import utcnow
from poetry_common.observability import instrument_api
from poetry_common.security import current_user
from poetry_common.events import create_event
from poetry_common.outbox import add_outbox_event

SERVICE = "like-service"
engine = make_engine(get_env("DATABASE_URL"))
SessionLocal = make_session_factory(engine)


class PoemLike(Base):
    __tablename__ = "poem_likes"
    __table_args__ = (UniqueConstraint("poem_id", "user_id", name="uq_like_user_poem"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    poem_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class LikeablePoem(Base):
    __tablename__ = "likeable_poems"
    poem_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    visibility: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    poem_version: Mapped[int] = mapped_column(nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class DeletedPoem(Base):
    __tablename__ = "deleted_poems"
    poem_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    deleted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


app = FastAPI(title="Like Service", version="1.0.0")
instrument_api(app, SERVICE)


@app.on_event("startup")
def startup() -> None:
    init_database(engine, Base)


@app.get("/health")
def health():
    return {"service": SERVICE, "status": "ok"}


def count_likes(db, poem_id: str) -> int:
    return int(db.scalar(select(func.count()).select_from(PoemLike).where(PoemLike.poem_id == poem_id)) or 0)


@app.get("/likes/status")
async def bulk_like_status(
    poem_ids: str = Query(min_length=1, max_length=2000),
    user: dict[str, str] = Depends(current_user),
):
    ids = list(dict.fromkeys(part.strip() for part in poem_ids.split(",") if part.strip()))
    if not ids or len(ids) > 50:
        raise HTTPException(status_code=400, detail="Maksimal 50 poem_id per request.")

    with SessionLocal() as db:
        public_ids = set(db.scalars(
            select(LikeablePoem.poem_id).where(
                LikeablePoem.poem_id.in_(ids),
                LikeablePoem.visibility == "PUBLIC",
            )
        ).all())
        liked_ids = set(db.scalars(
            select(PoemLike.poem_id).where(
                PoemLike.user_id == user["user_id"],
                PoemLike.poem_id.in_(public_ids),
            )
        ).all()) if public_ids else set()
        rows = db.execute(
            select(PoemLike.poem_id, func.count(PoemLike.id))
            .where(PoemLike.poem_id.in_(public_ids))
            .group_by(PoemLike.poem_id)
        ).all() if public_ids else []
        counts = {poem_id: int(total) for poem_id, total in rows}

    return {
        "items": {
            poem_id: {"liked": poem_id in liked_ids, "like_count": counts.get(poem_id, 0)}
            for poem_id in ids
        }
    }


@app.post("/likes/{poem_id}")
async def like_poem(poem_id: str, user: dict[str, str] = Depends(current_user)):
    try:
        with SessionLocal.begin() as db:
            poem = db.get(LikeablePoem, poem_id)
            if poem is None or poem.visibility != "PUBLIC" or db.get(DeletedPoem, poem_id) is not None:
                raise HTTPException(status_code=404, detail="Puisi publik tidak ditemukan.")
            existing = db.scalar(select(PoemLike).where(PoemLike.poem_id == poem_id, PoemLike.user_id == user["user_id"]))
            changed = False
            if existing is None:
                db.add(PoemLike(poem_id=poem_id, user_id=user["user_id"]))
                db.flush()
                changed = True
            total = count_likes(db, poem_id)
            if changed:
                event = create_event("like.created", {
                    "poem_id": poem_id,
                    "user_id": user["user_id"],
                    "like_count": total,
                })
                add_outbox_event(db, event)
    except IntegrityError:
        # Concurrent duplicate request: the unique constraint wins; return the current state.
        with SessionLocal() as db:
            total = count_likes(db, poem_id)
        changed = False
    return {"poem_id": poem_id, "liked": True, "like_count": total, "changed": changed}


@app.delete("/likes/{poem_id}")
async def unlike_poem(poem_id: str, user: dict[str, str] = Depends(current_user)):
    with SessionLocal.begin() as db:
        existing = db.scalar(select(PoemLike).where(PoemLike.poem_id == poem_id, PoemLike.user_id == user["user_id"]))
        changed = existing is not None
        if existing is not None:
            db.delete(existing)
            db.flush()
        total = count_likes(db, poem_id)
        if changed:
            event = create_event("like.removed", {
                "poem_id": poem_id,
                "user_id": user["user_id"],
                "like_count": total,
            })
            add_outbox_event(db, event)
    return {"poem_id": poem_id, "liked": False, "like_count": total, "changed": changed}


@app.get("/likes/{poem_id}/status")
async def like_status(poem_id: str, user: dict[str, str] = Depends(current_user)):
    with SessionLocal() as db:
        poem = db.get(LikeablePoem, poem_id)
        if poem is None or poem.visibility != "PUBLIC" or db.get(DeletedPoem, poem_id) is not None:
            raise HTTPException(status_code=404, detail="Puisi publik tidak ditemukan.")
        liked = db.scalar(select(PoemLike.id).where(PoemLike.poem_id == poem_id, PoemLike.user_id == user["user_id"])) is not None
        total = count_likes(db, poem_id)
    return {"poem_id": poem_id, "liked": liked, "like_count": total}
