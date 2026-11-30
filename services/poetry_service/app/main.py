from __future__ import annotations

import uuid
import json
from datetime import datetime
from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Integer, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from poetry_common.config import get_env
from poetry_common.db import Base, make_engine, make_session_factory, init_database
from poetry_common.models import utcnow
from poetry_common.observability import instrument_api
from poetry_common.security import current_user
from poetry_common.events import create_event
from poetry_common.outbox import add_outbox_event

SERVICE = "poetry-command-service"
engine = make_engine(get_env("DATABASE_URL"))
SessionLocal = make_session_factory(engine)


class Poem(Base):
    __tablename__ = "poems"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    author_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    author_username: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    visibility: Mapped[str] = mapped_column(String(12), default="PUBLIC", nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    analysis_status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False)
    auto_tags_ready: Mapped[bool] = mapped_column(default=False, nullable=False)
    themes_ready: Mapped[bool] = mapped_column(default=False, nullable=False)
    tags_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    themes_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class PoemCreate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=10, max_length=12000)
    visibility: str = Field(default="PUBLIC", pattern="^(PUBLIC|PRIVATE)$")


class PoemUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=10, max_length=12000)
    visibility: str = Field(default="PUBLIC", pattern="^(PUBLIC|PRIVATE)$")


app = FastAPI(title="Poetry Command Service", version="1.0.0")
instrument_api(app, SERVICE)


@app.on_event("startup")
def startup() -> None:
    init_database(engine, Base)


@app.get("/health")
def health():
    return {"service": SERVICE, "status": "ok"}


@app.post("/poems", status_code=status.HTTP_201_CREATED)
async def create_poem(payload: PoemCreate, user: dict[str, str] = Depends(current_user)):
    with SessionLocal.begin() as db:
        poem = Poem(
            id=str(uuid.uuid4()),
            author_id=user["user_id"],
            author_username=user["username"],
            title=payload.title.strip(),
            content=payload.content.strip(),
            visibility=payload.visibility,
        )
        db.add(poem)
        db.flush()
        event = create_event("poem.created", poem_event_data(poem))
        add_outbox_event(db, event)
        result = serialize(poem)
    return {"message": "Puisi tersimpan. Analisis berjalan di belakang layar.", "poem": result}


@app.get("/poems/mine")
async def my_poems(user: dict[str, str] = Depends(current_user), limit: int = 50):
    limit = max(1, min(limit, 100))
    with SessionLocal() as db:
        poems = db.scalars(
            select(Poem).where(Poem.author_id == user["user_id"]).order_by(Poem.created_at.desc()).limit(limit)
        ).all()
        return {"items": [serialize(poem) for poem in poems]}


@app.get("/poems/{poem_id}")
async def get_my_poem(poem_id: str, user: dict[str, str] = Depends(current_user)):
    with SessionLocal() as db:
        poem = db.get(Poem, poem_id)
        if poem is None or poem.author_id != user["user_id"]:
            raise HTTPException(status_code=404, detail="Puisi tidak ditemukan.")
        return serialize(poem)


@app.put("/poems/{poem_id}")
async def update_poem(poem_id: str, payload: PoemUpdate, user: dict[str, str] = Depends(current_user)):
    with SessionLocal.begin() as db:
        poem = db.get(Poem, poem_id)
        if poem is None or poem.author_id != user["user_id"]:
            raise HTTPException(status_code=404, detail="Puisi tidak ditemukan.")
        poem.title = payload.title.strip()
        poem.content = payload.content.strip()
        poem.visibility = payload.visibility
        poem.version += 1
        poem.analysis_status = "PENDING"
        poem.auto_tags_ready = False
        poem.themes_ready = False
        poem.tags_json = "[]"
        poem.themes_json = "[]"
        poem.updated_at = utcnow()
        event = create_event("poem.updated", poem_event_data(poem))
        add_outbox_event(db, event)
        result = serialize(poem)
    return {"message": "Puisi berhasil diperbarui. Analisis ulang sedang berjalan.", "poem": result}


@app.delete("/poems/{poem_id}", status_code=status.HTTP_200_OK)
async def delete_poem(poem_id: str, user: dict[str, str] = Depends(current_user)):
    with SessionLocal.begin() as db:
        poem = db.get(Poem, poem_id)
        if poem is None or poem.author_id != user["user_id"]:
            raise HTTPException(status_code=404, detail="Puisi tidak ditemukan.")
        event = create_event("poem.deleted", {
            "poem_id": poem.id,
            "author_id": poem.author_id,
            "poem_version": poem.version,
        })
        add_outbox_event(db, event)
        db.delete(poem)
    return {"message": "Puisi berhasil dihapus."}


def poem_event_data(poem: Poem) -> dict:
    return {
        "poem_id": poem.id,
        "poem_version": poem.version,
        "author_id": poem.author_id,
        "author_username": poem.author_username,
        "title": poem.title,
        "content": poem.content,
        "visibility": poem.visibility,
        "analysis_status": poem.analysis_status,
        "auto_tags_ready": poem.auto_tags_ready,
        "themes_ready": poem.themes_ready,
        "tags": json.loads(poem.tags_json or "[]"),
        "themes": json.loads(poem.themes_json or "[]"),
        "created_at": poem.created_at.isoformat(),
        "updated_at": poem.updated_at.isoformat(),
    }


def serialize(poem: Poem) -> dict:
    return poem_event_data(poem)
