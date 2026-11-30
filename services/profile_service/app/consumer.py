from __future__ import annotations

from poetry_common.config import get_env
from poetry_common.db import make_engine, make_session_factory, init_database
from poetry_common.events import consume_forever
from poetry_common.observability import start_worker_metrics
from poetry_common.models import Base, ProcessedEvent
from app.main import Profile

SERVICE = "profile-projector"
engine = make_engine(get_env("DATABASE_URL"))
SessionLocal = make_session_factory(engine)


def handle_event(event: dict) -> None:
    event_id = event["event_id"]
    event_type = event["event_type"]
    data = event["data"]
    with SessionLocal.begin() as db:
        if db.get(ProcessedEvent, event_id):
            return
        if event_type == "user.registered":
            profile = db.get(Profile, data["user_id"])
            if profile is None:
                db.add(Profile(
                    user_id=data["user_id"],
                    username=data["username"],
                    display_name=data.get("display_name") or data["username"],
                    bio="",
                ))
        db.add(ProcessedEvent(event_id=event_id, event_type=event_type))


def main() -> None:
    init_database(engine, Base)
    start_worker_metrics(9113, SERVICE)
    consume_forever("profile.events", ["user.registered"], handle_event, SERVICE)


if __name__ == "__main__":
    main()
