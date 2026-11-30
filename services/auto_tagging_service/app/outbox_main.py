from poetry_common.config import get_env
from poetry_common.db import make_engine, init_database
from poetry_common.models import Base
from poetry_common.outbox import run_outbox_publisher


def main() -> None:
    database_url = get_env("DATABASE_URL")
    engine = make_engine(database_url)
    init_database(engine, Base)
    run_outbox_publisher(database_url, "auto-tagging-outbox")


if __name__ == "__main__":
    main()
