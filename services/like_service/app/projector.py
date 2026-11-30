from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from poetry_common.config import get_env
from poetry_common.db import Base, make_engine, make_session_factory, init_database
from poetry_common.events import consume_forever
from poetry_common.models import ProcessedEvent, utcnow
from poetry_common.observability import start_worker_metrics
from app.main import DeletedPoem, LikeablePoem, PoemLike

SERVICE = "like-poem-projector"
QUEUE_NAME = "like.poem-projection.events"
engine = make_engine(get_env("DATABASE_URL"))
SessionLocal = make_session_factory(engine)


def parse_datetime(value: str | None) -> datetime:
    if not value:
        return utcnow()
    return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)


def handle_event(event: dict) -> None:
    event_id = event["event_id"]
    event_type = event["event_type"]
    data = event["data"]
    poem_id = data["poem_id"]

    with SessionLocal.begin() as db:
        if db.get(ProcessedEvent, event_id):
            return

        if event_type == "poem.deleted":
            if db.get(DeletedPoem, poem_id) is None:
                db.add(DeletedPoem(poem_id=poem_id, deleted_at=utcnow()))
            item = db.get(LikeablePoem, poem_id)
            if item is not None:
                db.delete(item)
            db.query(PoemLike).filter(PoemLike.poem_id == poem_id).delete(synchronize_session=False)

        elif event_type in {"poem.created", "poem.updated"}:
            # A delayed create/update must not recreate a poem after deletion.
            if db.get(DeletedPoem, poem_id) is None:
                version = int(data.get("poem_version", 1))
                item = db.get(LikeablePoem, poem_id)
                if item is None:
                    db.add(LikeablePoem(
                        poem_id=poem_id,
                        visibility=data.get("visibility", "PUBLIC"),
                        poem_version=version,
                        updated_at=parse_datetime(data.get("updated_at")),
                    ))
                elif version >= item.poem_version:
                    item.visibility = data.get("visibility", "PUBLIC")
                    item.poem_version = version
                    item.updated_at = parse_datetime(data.get("updated_at"))

        db.add(ProcessedEvent(event_id=event_id, event_type=event_type))


def main() -> None:
    init_database(engine, Base)
    start_worker_metrics(9115, SERVICE)
    consume_forever(
        QUEUE_NAME,
        ["poem.created", "poem.updated", "poem.deleted"],
        handle_event,
        SERVICE,
    )


if __name__ == "__main__":
    main()
