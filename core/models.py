from datetime import datetime
from peewee import (
    Model, AutoField, CharField, TextField, DateTimeField, ForeignKeyField,
    FloatField, BooleanField
)
from .db import db


class BaseModel(Model):
    class Meta:
        database = db


class Idea(BaseModel):
    id = AutoField()
    title = CharField(max_length=200)
    description = TextField(default="")
    created_at = DateTimeField(default=datetime.now)

    # визуальное пространство
    pos_x = FloatField(default=0.0)
    pos_y = FloatField(default=0.0)
    has_position = BooleanField(default=False)
    accent_color = CharField(max_length=7, default="#3b82f6")

    class Meta:
        table_name = "ideas"


class Goal(BaseModel):
    id = AutoField()
    name = CharField(max_length=200, unique=True)

    class Meta:
        table_name = "goals"


class Category(BaseModel):
    id = AutoField()
    name = CharField(max_length=200, unique=True)

    class Meta:
        table_name = "categories"


class IdeaGoal(BaseModel):
    idea = ForeignKeyField(Idea, backref="goal_links", on_delete="CASCADE")
    goal = ForeignKeyField(Goal, backref="idea_links", on_delete="CASCADE")

    class Meta:
        table_name = "idea_goals"
        indexes = ((("idea", "goal"), True),)


class IdeaCategory(BaseModel):
    idea = ForeignKeyField(Idea, backref="category_links", on_delete="CASCADE")
    category = ForeignKeyField(Category, backref="idea_links", on_delete="CASCADE")

    class Meta:
        table_name = "idea_categories"
        indexes = ((("idea", "category"), True),)


class Connection(BaseModel):
    id = AutoField()
    idea_a = ForeignKeyField(Idea, backref="connections_a", on_delete="CASCADE")
    idea_b = ForeignKeyField(Idea, backref="connections_b", on_delete="CASCADE")
    description = CharField(max_length=200)
    created_at = DateTimeField(default=datetime.now)

    class Meta:
        table_name = "connections"


def _ensure_column(table: str, column: str, ddl: str) -> None:
    cursor = db.execute_sql(f"PRAGMA table_info({table})")
    existing = {row[1] for row in cursor.fetchall()}
    if column not in existing:
        db.execute_sql(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def init_db():
    db.connect(reuse_if_open=True)
    db.create_tables([Idea, Goal, Category, IdeaGoal, IdeaCategory, Connection])

    # лёгкие миграции для уже существующей базы
    _ensure_column("ideas", "pos_x", "REAL DEFAULT 0")
    _ensure_column("ideas", "pos_y", "REAL DEFAULT 0")
    _ensure_column("ideas", "has_position", "INTEGER DEFAULT 0")
    _ensure_column("ideas", "accent_color", "TEXT DEFAULT '#3b82f6'")
