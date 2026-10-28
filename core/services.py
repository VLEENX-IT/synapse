from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional, Tuple
import random
from .models import Idea, Goal, Category, IdeaGoal, IdeaCategory, Connection


# ---------- Идеи ----------

def create_idea(title: str, description: str = "") -> Idea:
    title = (title or "").strip()
    if not title:
        raise ValueError("Заголовок не может быть пустым")
    return Idea.create(
        title=title,
        description=(description or "").strip(),
        created_at=datetime.now(),
    )


def update_idea(idea: Idea, title: str, description: str) -> Idea:
    title = (title or "").strip()
    if title:
        idea.title = title
    idea.description = (description or "").strip()
    idea.save()
    return idea


def delete_idea(idea: Idea) -> None:
    idea.delete_instance(recursive=True)


def list_ideas(search: str = "") -> List[Idea]:
    q = Idea.select()
    if search:
        q = q.where(
            (Idea.title.contains(search)) | (Idea.description.contains(search))
        )
    return list(q.order_by(Idea.created_at.desc()))


# ---------- Цели ----------

def create_goal(name: str) -> Goal:
    name = (name or "").strip()
    if not name:
        raise ValueError("Название цели не может быть пустым")
    return Goal.create(name=name)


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


# ---------- Связи ----------

def create_connection(idea_a: Idea, idea_b: Idea, description: str) -> Connection:
    if idea_a.id == idea_b.id:
        raise ValueError("Нельзя связать идею саму с собой")
    description = (description or "").strip()
    if not description:
        raise ValueError("Описание связи не может быть пустым")
    if len(description) > 200:
        raise ValueError("Описание связи не должно превышать 200 символов")
    return Connection.create(
        idea_a=idea_a, idea_b=idea_b, description=description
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

def random_idea() -> Optional[Idea]:
    ideas = list(Idea.select())
    if not ideas:
        return None
    return random.choice(ideas)


def random_pair() -> Optional[Tuple[Idea, Idea]]:
    ideas = list(Idea.select())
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
