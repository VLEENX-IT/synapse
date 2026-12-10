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
    last_touched_at = DateTimeField(default=datetime.now)
    last_reminded_at = DateTimeField(null=True)

    # визуальное пространство
    pos_x = FloatField(default=0.0)
    pos_y = FloatField(default=0.0)
    has_position = BooleanField(default=False)
    accent_color = CharField(max_length=7, default="#8b7bb8")
    status = CharField(max_length=40, default="В работе")
    deleted_at = DateTimeField(null=True)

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


class Cluster(BaseModel):
    id = AutoField()
    name = CharField(max_length=200, unique=True)
    color = CharField(max_length=7, default="#8b5cf6")

    class Meta:
        table_name = "clusters"


class IdeaCluster(BaseModel):
    idea = ForeignKeyField(Idea, backref="cluster_links", on_delete="CASCADE")
    cluster = ForeignKeyField(Cluster, backref="idea_links", on_delete="CASCADE")

    class Meta:
        table_name = "idea_clusters"
        indexes = ((('idea', 'cluster'), True),)


class Connection(BaseModel):
    id = AutoField()
    idea_a = ForeignKeyField(Idea, backref="connections_a", on_delete="CASCADE")
    idea_b = ForeignKeyField(Idea, backref="connections_b", on_delete="CASCADE")
    relation_type = CharField(max_length=40, default="Связь")
    description = CharField(max_length=200, default="")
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
    db.create_tables([Idea, Goal, Category, IdeaGoal, IdeaCategory, Cluster, IdeaCluster, Connection])

    # лёгкие миграции для уже существующей базы
    _ensure_column("ideas", "pos_x", "REAL DEFAULT 0")
    _ensure_column("ideas", "pos_y", "REAL DEFAULT 0")
    _ensure_column("ideas", "has_position", "INTEGER DEFAULT 0")
    _ensure_column("ideas", "accent_color", "TEXT DEFAULT '#8b7bb8'")
    _ensure_column("ideas", "status", "TEXT DEFAULT 'В работе'")
    _ensure_column("ideas", "deleted_at", "DATETIME")
    _ensure_column("ideas", "last_touched_at", "DATETIME")
    _ensure_column("ideas", "last_reminded_at", "DATETIME")
    _ensure_column("connections", "relation_type", "TEXT DEFAULT 'Связь'")
    db.execute_sql("UPDATE ideas SET last_touched_at = created_at WHERE last_touched_at IS NULL")
    db.execute_sql("UPDATE ideas SET accent_color = '#8b7bb8' WHERE accent_color = '#3b82f6'")
