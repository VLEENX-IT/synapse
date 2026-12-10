from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional, Tuple
import random
from .search import SearchResult, search_ideas
from .models import Idea, Goal, Category, IdeaGoal, IdeaCategory, Cluster, IdeaCluster, Connection


# ---------- Идеи ----------

def create_idea(title: str, description: str = "") -> Idea:
    title = (title or "").strip()
    if not title:
        raise ValueError("Заголовок не может быть пустым")
    return Idea.create(
        title=title,
        description=(description or "").strip(),
        created_at=datetime.now(),
        last_touched_at=datetime.now(),
    )


def update_idea(idea: Idea, title: str, description: str) -> Idea:
    title = (title or "").strip()
    if title:
        idea.title = title
    idea.description = (description or "").strip()
    idea.last_touched_at = datetime.now()
    idea.save()
    return idea


def mark_idea_touched(idea: Idea) -> None:
    idea.last_touched_at = datetime.now()
    idea.save(only=[Idea.last_touched_at])


def delete_idea(idea: Idea) -> None:
    """Move an idea to the recycle bin instead of deleting it permanently."""
    idea.deleted_at = datetime.now()
    idea.save(only=[Idea.deleted_at])


def restore_idea(idea: Idea) -> None:
    idea.deleted_at = None
    idea.save(only=[Idea.deleted_at])


def purge_expired_ideas(days: int = 30) -> int:
    from datetime import timedelta
    cutoff = datetime.now() - timedelta(days=max(1, int(days)))
    expired = list(Idea.select().where(Idea.deleted_at.is_null(False), Idea.deleted_at <= cutoff))
    for idea in expired:
        idea.delete_instance(recursive=True)
    return len(expired)


def list_deleted_ideas() -> List[Idea]:
    return list(Idea.select().where(Idea.deleted_at.is_null(False)).order_by(Idea.deleted_at.desc()))


def set_idea_status(idea: Idea, status: str) -> None:
    allowed = {"В работе", "Прототип", "Готово", "Отложено", "Архив"}
    if status not in allowed:
        raise ValueError("Неизвестный статус")
    idea.status = status
    idea.last_touched_at = datetime.now()
    idea.save(only=[Idea.status, Idea.last_touched_at])


def list_ideas(search: str = "", smart: bool = True) -> List[Idea]:
    return search_ideas_detailed(search, smart).ideas


def search_ideas_detailed(search: str = "", smart: bool = True) -> SearchResult:
    """Поиск с поправкой раскладки и опечаток. Возвращает SearchResult(ideas, note)."""
    ideas = list(Idea.select().where(Idea.deleted_at.is_null(True)).order_by(Idea.created_at.desc()))
    if not (search or "").strip():
        return SearchResult(ideas)
    return search_ideas(search, ideas, smart)


# ---------- Цели ----------

def create_goal(name: str) -> Goal:
    name = (name or "").strip()
    if not name:
        raise ValueError("Название цели не может быть пустым")
    return Goal.create(name=name)


def delete_goal(goal: Goal) -> None:
    with Goal._meta.database.atomic():
        IdeaGoal.delete().where(IdeaGoal.goal == goal).execute()
        goal.delete_instance()


def list_goals() -> List[Goal]:
    return list(Goal.select().order_by(Goal.name))


def get_goals_for_idea(idea: Idea) -> List[Goal]:
    return [link.goal for link in IdeaGoal.select().where(IdeaGoal.idea == idea)]


def set_goals_for_idea(idea: Idea, goals: List[Goal]) -> None:
    with IdeaGoal._meta.database.atomic():
        IdeaGoal.delete().where(IdeaGoal.idea == idea).execute()
        for goal in goals:
            IdeaGoal.create(idea=idea, goal=goal)


def list_ideas_for_goal(goal: Goal) -> List[Idea]:
    return [link.idea for link in IdeaGoal.select().where(IdeaGoal.goal == goal)]


# ---------- Категории ----------

def create_category(name: str) -> Category:
    name = (name or "").strip()
    if not name:
        raise ValueError("Название категории не может быть пустым")
    return Category.create(name=name)


def delete_category(category: Category) -> None:
    with Category._meta.database.atomic():
        IdeaCategory.delete().where(IdeaCategory.category == category).execute()
        category.delete_instance()


def list_categories() -> List[Category]:
    return list(Category.select().order_by(Category.name))


def get_categories_for_idea(idea: Idea) -> List[Category]:
    return [
        link.category
        for link in IdeaCategory.select().where(IdeaCategory.idea == idea)
    ]


def set_categories_for_idea(idea: Idea, categories: List[Category]) -> None:
    with IdeaCategory._meta.database.atomic():
        IdeaCategory.delete().where(IdeaCategory.idea == idea).execute()
        for category in categories:
            IdeaCategory.create(idea=idea, category=category)




# ---------- Кластеры (связь многие-ко-многим) ----------

def create_cluster(name: str, color: str = "#8b5cf6") -> Cluster:
    name = (name or "").strip()
    if not name:
        raise ValueError("Название кластера не может быть пустым")
    validate_cluster_color(color)
    return Cluster.create(name=name, color=color.lower())


def validate_cluster_color(color: str) -> str:
    color = (color or "").strip()
    if len(color) != 7 or not color.startswith("#"):
        raise ValueError("Некорректный цвет кластера")
    int(color[1:], 16)
    return color.lower()


def list_clusters() -> List[Cluster]:
    return list(Cluster.select().order_by(Cluster.name))


def get_clusters_for_idea(idea: Idea) -> List[Cluster]:
    return [link.cluster for link in IdeaCluster.select().where(IdeaCluster.idea == idea)]


def set_clusters_for_idea(idea: Idea, clusters: List[Cluster]) -> None:
    with IdeaCluster._meta.database.atomic():
        IdeaCluster.delete().where(IdeaCluster.idea == idea).execute()
        for cluster in clusters:
            IdeaCluster.create(idea=idea, cluster=cluster)


def delete_cluster(cluster: Cluster) -> None:
    with Cluster._meta.database.atomic():
        IdeaCluster.delete().where(IdeaCluster.cluster == cluster).execute()
        cluster.delete_instance()


# ---------- Связи ----------

def create_connection(idea_a: Idea, idea_b: Idea, description: str, relation_type: str = "Связь") -> Connection:
    if idea_a.id == idea_b.id:
        raise ValueError("Нельзя связать идею саму с собой")
    description = (description or "").strip()
    if len(description) > 200:
        raise ValueError("Описание связи не должно превышать 200 символов")
    return Connection.create(
        idea_a=idea_a, idea_b=idea_b, description=description,
        relation_type=(relation_type or "Связь")[:40],
    )


def connections_for_idea(idea: Idea) -> List[Connection]:
    return list(
        Connection.select().where(
            (Connection.idea_a == idea) | (Connection.idea_b == idea)
        )
    )


def other_idea(conn: Connection, idea: Idea) -> Idea:
    return conn.idea_b if conn.idea_a.id == idea.id else conn.idea_a


def total_connections() -> int:
    return Connection.select().count()


# ---------- Рандомайзер ----------

def _pool(include_trash: bool = False) -> List[Idea]:
    query = Idea.select()
    if not include_trash:
        query = query.where(Idea.deleted_at.is_null(True))
    return list(query)


def random_idea(include_trash: bool = False) -> Optional[Idea]:
    ideas = _pool(include_trash)
    if not ideas:
        return None
    return random.choice(ideas)


def random_pair(include_trash: bool = False) -> Optional[Tuple[Idea, Idea]]:
    ideas = _pool(include_trash)
    if len(ideas) < 2:
        return None
    a, b = random.sample(ideas, 2)
    return a, b


# ---------- Техники генерации ----------

@dataclass
class Step:
    title: str
    prompt: str


@dataclass
class Technique:
    key: str
    name: str
    description: str
    steps: List[Step]


TECHNIQUES = {
    "first_principles": Technique(
        key="first_principles",
        name="Первые принципы",
        description="Разбираем идею до базовых принципов и собираем заново.",
        steps=[
            Step("Что мы знаем наверняка?",
                 "Перечислите факты и ограничения, которые точно верны."),
            Step("Что из этого — допущение?",
                 "Отделите реальные ограничения от предположений."),
            Step("Убираем допущения",
                 "Что останется, если убрать все предположения?"),
            Step("Собираем заново",
                 "Какое решение можно построить с нуля?"),
        ],
    ),
    "inversion": Technique(
        key="inversion",
        name="Инверсия",
        description="Переворачиваем задачу: как сделать наоборот?",
        steps=[
            Step("Как добиться противоположного?",
                 "Что нужно сделать, чтобы получить худший результат?"),
            Step("Что общего у этих действий?",
                 "Найдите закономерность."),
            Step("Инвертируем",
                 "Какие действия нужно предпринять, чтобы избежать плохого?"),
            Step("Формулируем идею",
                 "Как это превращается в конкретное решение?"),
        ],
    ),
    "random_pair": Technique(
        key="random_pair",
        name="Случайная пара",
        description="Столкнуть две идеи и найти связь.",
        steps=[
            Step("Первая идея", "Опишите или выберите первую идею."),
            Step("Вторая идея", "Опишите или выберите вторую идею."),
            Step("Ищем связь", "Что общего между ними? Какая ассоциация?"),
            Step("Новая идея", "Сформулируйте новую идею на стыке."),
        ],
    ),
    "scamper": Technique(
        key="scamper",
        name="SCAMPER",
        description="Проверяем идею через семь направлений преобразования.",
        steps=[
            Step("Замена (Substitute)", "Что можно заменить: материал, элемент, процесс или участника?"),
            Step("Комбинирование (Combine)", "С чем можно объединить идею, чтобы получить новый эффект?"),
            Step("Адаптация (Adapt)", "Как приспособить идею под другую задачу или условия?"),
            Step("Изменение (Modify)", "Что можно увеличить, уменьшить, усилить или изменить?"),
            Step("Другое применение (Put to another use)", "Где ещё можно применить эту идею?"),
            Step("Исключение (Eliminate)", "Что можно убрать или упростить без потери сути?"),
            Step("Перестановка (Reverse / Rearrange)", "Что изменится, если поменять порядок или перевернуть подход?"),
        ],
    ),
}


def update_idea_position(idea: Idea, x: float, y: float) -> None:
    idea.pos_x = float(x)
    idea.pos_y = float(y)
    idea.has_position = True
    idea.save(only=[Idea.pos_x, Idea.pos_y, Idea.has_position])


def update_idea_color(idea: Idea, color: str) -> None:
    color = (color or "").strip()
    if len(color) != 7 or not color.startswith("#"):
        raise ValueError("Некорректный цвет")
    int(color[1:], 16)
    idea.accent_color = color.lower()
    idea.save(only=[Idea.accent_color])
