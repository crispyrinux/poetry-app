from __future__ import annotations

import json
from sqlalchemy import select
from poetry_common.config import get_env
from poetry_common.db import make_engine, make_session_factory, init_database
from poetry_common.events import consume_forever
from poetry_common.models import Base, ProcessedEvent
from poetry_common.observability import start_worker_metrics
from app.main import Poem

SERVICE = "poetry-analysis-status-projector"
QUEUE_NAME = "poetry.analysis-status.events"
engine = make_engine(get_env("DATABASE_URL"))
SessionLocal = make_session_factory(engine)


def handle_event(event: dict) -> None:
    event_id = event["event_id"]
    data = event["data"]
    if event["event_type"] != "poem.analyzed":
        return

    poem_id = data["poem_id"]
    version = int(data.get("poem_version", 0))
    analysis_type = data.get("analysis_type")

    with SessionLocal.begin() as db:
        if db.get(ProcessedEvent, event_id):
            return

        poem = db.get(Poem, poem_id)
        if poem is not None and version == poem.version:
            if analysis_type == "auto_tagging":
                poem.auto_tags_ready = True
                poem.tags_json = json.dumps(data.get("tags", []), ensure_ascii=False)
            elif analysis_type == "theme_extraction":
                poem.themes_ready = True
                poem.themes_json = json.dumps(data.get("themes", []), ensure_ascii=False)
            poem.analysis_status = (
                "COMPLETED" if poem.auto_tags_ready and poem.themes_ready else "PROCESSING"
            )

        db.add(ProcessedEvent(event_id=event_id, event_type=event["event_type"]))


def main() -> None:
    init_database(engine, Base)
    start_worker_metrics(9114, SERVICE)
    consume_forever(QUEUE_NAME, ["poem.analyzed"], handle_event, SERVICE)


if __name__ == "__main__":
    main()
