from __future__ import annotations

import uuid
from datetime import datetime
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from poetry_common.config import get_env
from poetry_common.cache import cache_delete_pattern, cache_get, cache_set, get_redis_client
from poetry_common.db import Base, make_engine, make_session_factory, init_database
from poetry_common.models import utcnow
from poetry_common.observability import instrument_api
from poetry_common.security import current_user
from poetry_common.events import create_event
from poetry_common.outbox import add_outbox_event

SERVICE = "profile-service"
engine = make_engine(get_env("DATABASE_URL"))
SessionLocal = make_session_factory(engine)
redis_client = get_redis_client()


class Profile(Base):
    __tablename__ = "profiles"
    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    username: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    bio: Mapped[str] = mapped_column(Text, default="", nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class ProfileUpdate(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)
    bio: str = Field(default="", max_length=500)
    avatar_url: str | None = Field(default=None, max_length=500)


app = FastAPI(title="Profile Service", version="1.0.0")
instrument_api(app, SERVICE)


@app.on_event("startup")
def startup() -> None:
    init_database(engine, Base)


@app.get("/health")
def health():
    return {"service": SERVICE, "status": "ok"}


@app.get("/profiles/me")
async def my_profile(user: dict[str, str] = Depends(current_user)):
    with SessionLocal() as db:
        profile = db.get(Profile, user["user_id"])
        if profile is None:
            raise HTTPException(status_code=404, detail="Profil sedang disiapkan.")
        return serialize(profile)


@app.get("/profiles/{user_id}")
def get_profile(user_id: str):
    cache_key = f"profile:{user_id}"
    cached = cache_get(redis_client, cache_key)
    if cached is not None:
        return cached
    with SessionLocal() as db:
        profile = db.get(Profile, user_id)
        if profile is None:
            raise HTTPException(status_code=404, detail="Profil belum tersedia.")
        result = serialize(profile)
        cache_set(redis_client, cache_key, result, ttl=120)
        return result


@app.patch("/profiles/me")
async def update_profile(payload: ProfileUpdate, user: dict[str, str] = Depends(current_user)):
    with SessionLocal.begin() as db:
        profile = db.get(Profile, user["user_id"])
        if profile is None:
            profile = Profile(
                user_id=user["user_id"],
                username=user["username"],
                display_name=payload.display_name.strip(),
            )
            db.add(profile)
        profile.display_name = payload.display_name.strip()
        profile.bio = payload.bio.strip()
        profile.avatar_url = payload.avatar_url
        event = create_event("profile.updated", serialize(profile))
        add_outbox_event(db, event)
        result = serialize(profile)
    cache_delete_pattern(redis_client, f"profile:{user['user_id']}")
    return result


def serialize(profile: Profile) -> dict:
    return {
        "user_id": profile.user_id,
        "username": profile.username,
        "display_name": profile.display_name,
        "bio": profile.bio,
        "avatar_url": profile.avatar_url,
        "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
    }
