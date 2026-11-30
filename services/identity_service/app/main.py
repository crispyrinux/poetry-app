from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, String, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from poetry_common.config import get_env
from poetry_common.db import Base, make_engine, make_session_factory, init_database
from poetry_common.models import OutboxEvent, ProcessedEvent, utcnow
from poetry_common.observability import instrument_api
from poetry_common.outbox import add_outbox_event
from poetry_common.security import (
    create_access_token, create_refresh_token, hash_refresh_token,
    hash_password, verify_password, current_user,
)

SERVICE = "identity-service"
engine = make_engine(get_env("DATABASE_URL"))
SessionLocal = make_session_factory(engine)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    username: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    email: Mapped[str | None] = mapped_column(String(150), unique=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)
    email: str | None = Field(default=None, max_length=150)
    display_name: str = Field(min_length=1, max_length=80)


class LoginRequest(BaseModel):
    username: str
    password: str


app = FastAPI(title="Identity Service", version="1.0.0")
instrument_api(app, SERVICE)


@app.on_event("startup")
def startup() -> None:
    init_database(engine, Base)


@app.get("/health")
def health():
    return {"service": SERVICE, "status": "ok"}


@app.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest):
    username = payload.username.strip().lower()
    email = payload.email.strip().lower() if payload.email else None
    with SessionLocal.begin() as db:
        user = User(
            id=str(uuid.uuid4()),
            username=username,
            email=email,
            password_hash=hash_password(payload.password),
        )
        db.add(user)
        try:
            db.flush()
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="Username atau email sudah digunakan.") from exc

        from poetry_common.events import create_event
        event = create_event(
            "user.registered",
            {
                "user_id": user.id,
                "username": user.username,
                "display_name": payload.display_name.strip(),
            },
        )
        add_outbox_event(db, event)
        response = {"user_id": user.id, "username": user.username}
    return {"message": "Registrasi berhasil.", "user": response}


@app.post("/login")
def login(payload: LoginRequest, response: Response):
    with SessionLocal.begin() as db:
        user = db.scalar(select(User).where(User.username == payload.username.strip().lower()))
        if user is None or not verify_password(user.password_hash, payload.password):
            raise HTTPException(status_code=401, detail="Username atau password salah.")

        refresh_token = create_refresh_token()
        db.add(RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(refresh_token),
            expires_at=utcnow() + timedelta(days=7),
        ))
        result_user = {"user_id": user.id, "username": user.username}
        access_token = create_access_token(user.id, user.username)

    response.set_cookie(
        key="poetry_refresh",
        value=refresh_token,
        httponly=True,
        secure=get_env("COOKIE_SECURE", "false").lower() == "true",
        samesite="lax",
        max_age=7 * 24 * 60 * 60,
        path="/api/auth",
    )
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": int(get_env("JWT_ACCESS_MINUTES", "30")) * 60,
        "user": result_user,
    }


@app.post("/refresh")
def refresh_access(request: Request, response: Response):
    raw_token = request.cookies.get("poetry_refresh")
    if not raw_token:
        raise HTTPException(status_code=401, detail="Refresh token tidak ditemukan.")

    token_hash = hash_refresh_token(raw_token)
    with SessionLocal.begin() as db:
        stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
        if stored is None or stored.revoked_at is not None or stored.expires_at <= utcnow():
            raise HTTPException(status_code=401, detail="Refresh token tidak valid atau kedaluwarsa.")
        user = db.get(User, stored.user_id)
        if user is None:
            stored.revoked_at = utcnow()
            raise HTTPException(status_code=401, detail="Akun tidak ditemukan.")

        # Rotasi refresh token: token lama langsung dicabut setelah dipakai.
        stored.revoked_at = utcnow()
        new_refresh = create_refresh_token()
        db.add(RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(new_refresh),
            expires_at=utcnow() + timedelta(days=7),
        ))
        access_token = create_access_token(user.id, user.username)
        result_user = {"user_id": user.id, "username": user.username}

    response.set_cookie(
        key="poetry_refresh",
        value=new_refresh,
        httponly=True,
        secure=get_env("COOKIE_SECURE", "false").lower() == "true",
        samesite="lax",
        max_age=7 * 24 * 60 * 60,
        path="/api/auth",
    )
    return {"access_token": access_token, "token_type": "bearer", "expires_in": int(get_env("JWT_ACCESS_MINUTES", "30")) * 60, "user": result_user}


@app.post("/logout")
def logout(request: Request, response: Response):
    raw_token = request.cookies.get("poetry_refresh")
    if raw_token:
        with SessionLocal.begin() as db:
            stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_token)))
            if stored is not None and stored.revoked_at is None:
                stored.revoked_at = utcnow()
    response.delete_cookie("poetry_refresh", path="/api/auth")
    return {"message": "Berhasil logout."}


@app.get("/me")
async def me(user: dict[str, str] = Depends(current_user)):
    return user
