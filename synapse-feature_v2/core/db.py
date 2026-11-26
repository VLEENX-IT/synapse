from pathlib import Path
from peewee import SqliteDatabase

DB_PATH = Path.home() / ".idea_app" / "ideas.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def set_database_path(path: str | Path) -> Path:
    global DB_PATH
    target = Path(path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if not db.is_closed():
        db.close()
    db.init(str(target), pragmas={
        "journal_mode": "wal",
        "foreign_keys": 1,
        "synchronous": 1,
    })
    DB_PATH = target
    return target

db = SqliteDatabase(
    str(DB_PATH),
    pragmas={
        "journal_mode": "wal",
        "foreign_keys": 1,
        "synchronous": 1,
    },
)