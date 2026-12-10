"""экспорт и импорт всей базы данных"""
from datetime import datetime
from pathlib import Path
import sqlite3

from . import db as db_module
from .models import init_db

_REQUIRED_TABLES = {
    "ideas", "goals", "categories", "idea_goals", "idea_categories", "connections"
}


def _validate_database(path: Path) -> None:
    if not path.is_file():
        raise ValueError("Файл базы данных не найден.")
    try:
        with sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True) as conn:
            result = conn.execute("PRAGMA quick_check").fetchone()
            if not result or result[0] != "ok":
                raise ValueError("Проверка целостности базы данных не пройдена.")
            tables = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            missing = _REQUIRED_TABLES - tables
            if missing:
                raise ValueError(
                    "Это не база SYNAPSE или в ней отсутствуют таблицы: "
                    + ", ".join(sorted(missing))
                )
    except sqlite3.DatabaseError as exc:
        raise ValueError(f"Не удалось прочитать базу данных: {exc}") from exc


def export_database(destination: str | Path) -> Path:
    """Создать согласованную копию базы, включая данные из WAL."""
    destination = Path(destination).expanduser().resolve()
    if destination == db_module.DB_PATH.resolve():
        raise ValueError("Нельзя экспортировать базу поверх рабочего файла.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp_path = destination.with_name(f".{destination.name}.export_tmp")
    temp_path.unlink(missing_ok=True)
    db_module.db.connect(reuse_if_open=True)
    try:
        with sqlite3.connect(str(temp_path)) as target:
            db_module.db.connection().backup(target)
        _validate_database(temp_path)
        temp_path.replace(destination)
        return destination
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise


def import_database(source: str | Path) -> Path:
    """Импортировать базу, предварительно сохранив текущую резервную копию."""
    source = Path(source).expanduser().resolve()
    if source == db_module.DB_PATH.resolve():
        raise ValueError("Выбран уже используемый файл базы данных.")
    _validate_database(source)

    # Сохраняем текущую базу отдельно перед заменой.
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safety_copy = db_module.DB_PATH.with_name(f"ideas_before_import_{stamp}.db")
    if db_module.DB_PATH.exists():
        export_database(safety_copy)

    temp_path = db_module.DB_PATH.with_name(f".{db_module.DB_PATH.stem}_import_tmp.db")
    replaced = False
    try:
        temp_path.unlink(missing_ok=True)
        with sqlite3.connect(str(source)) as source_conn:
            with sqlite3.connect(str(temp_path)) as target_conn:
                source_conn.backup(target_conn)
        _validate_database(temp_path)

        db_module.db.close()
        # Удаляем только служебные файлы закрытой базы после её checkpoint/close.
        Path(str(db_module.DB_PATH) + "-wal").unlink(missing_ok=True)
        Path(str(db_module.DB_PATH) + "-shm").unlink(missing_ok=True)
        temp_path.replace(db_module.DB_PATH)
        replaced = True
        init_db()  # Добавляет новые столбцы, если импортированная база старая.
        return safety_copy if safety_copy.exists() else db_module.DB_PATH
    except Exception:
        temp_path.unlink(missing_ok=True)
        db_module.db.close()
        # Если замена уже состоялась, по возможности откатываемся к сохранённой базе.
        if replaced and safety_copy.exists():
            rollback_path = db_module.DB_PATH.with_name(f".{db_module.DB_PATH.stem}_rollback.db")
            try:
                with sqlite3.connect(str(safety_copy)) as source_conn:
                    with sqlite3.connect(str(rollback_path)) as target_conn:
                        source_conn.backup(target_conn)
                Path(str(db_module.DB_PATH) + "-wal").unlink(missing_ok=True)
                Path(str(db_module.DB_PATH) + "-shm").unlink(missing_ok=True)
                rollback_path.replace(db_module.DB_PATH)
            finally:
                rollback_path.unlink(missing_ok=True)
        db_module.db.connect(reuse_if_open=True)
        raise

