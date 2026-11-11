"""CLI: create the database named in DATABASE_URL (utf8mb4 / utf8mb4_unicode_ci).

    cd backend
    python -m scripts.create_db

Safe to run more than once (CREATE DATABASE IF NOT EXISTS). Same effect as
database/create_database.sql or creating the database in phpMyAdmin.
"""
import re
import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings


def main() -> int:
    url = make_url(get_settings().database_url)
    if not url.drivername.startswith(("mysql", "mariadb")):
        print(f"DATABASE_URL is not MySQL/MariaDB ({url.drivername}); nothing to create.")
        return 0
    name = url.database
    if not name or not re.fullmatch(r"[A-Za-z0-9_]+", name):
        print(f"Refusing to create database with unexpected name: {name!r}", file=sys.stderr)
        return 1

    server_engine = create_engine(url._replace(database=None))  # connect without selecting a DB
    try:
        with server_engine.begin() as conn:
            # Identifier validated above; DDL cannot take bound parameters.
            conn.execute(text(
                f"CREATE DATABASE IF NOT EXISTS `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            ))
            version = conn.execute(text("SELECT VERSION()")).scalar()
    except Exception as exc:  # noqa: BLE001
        print(f"Could not connect to the database server at {url.host}:{url.port}: {exc}", file=sys.stderr)
        print("Is MySQL started in the XAMPP Control Panel?", file=sys.stderr)
        return 1
    finally:
        server_engine.dispose()

    print(f"Database `{name}` is ready (server {version}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
