from pathlib import Path
from peewee import SqliteDatabase

DB_PATH = Path.home() / ".idea_app" / "ideas.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

db = SqliteDatabase(
    str(DB_PATH),
    pragmas={
        "journal_mode": "wal",
        "foreign_keys": 1,
        "synchronous": 1,
    },
)