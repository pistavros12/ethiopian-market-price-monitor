"""Database connection helper for the Ethiopian Market Price Monitor."""

import os
from pathlib import Path
import psycopg


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_env_file(env_path: Path | None = None) -> None:
    """Load key=value pairs from .env without overriding existing env vars."""
    path = env_path or (PROJECT_ROOT / ".env")
    if not path.is_file():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def get_connection(dbname: str | None = None, autocommit: bool = False) -> psycopg.Connection:
    """Open a psycopg connection using DATABASE_URL or standard PG* env vars."""
    load_env_file()

    database_url = os.environ.get("DATABASE_URL")
    if database_url and dbname is None:
        return psycopg.connect(database_url, autocommit=autocommit)

    kwargs: dict[str, object] = {
        "dbname": dbname or os.environ.get("PGDATABASE", "market_price_monitor"),
        "autocommit": autocommit,
    }
    if os.environ.get("PGHOST"):
        kwargs["host"] = os.environ["PGHOST"]
    if os.environ.get("PGPORT"):
        kwargs["port"] = int(os.environ["PGPORT"])
    if os.environ.get("PGUSER"):
        kwargs["user"] = os.environ["PGUSER"]
    if os.environ.get("PGPASSWORD"):
        kwargs["password"] = os.environ["PGPASSWORD"]

    return psycopg.connect(**kwargs)
