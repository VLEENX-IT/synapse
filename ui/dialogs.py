from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit, QTextEdit,
    QListWidget, QListWidgetItem, QPushButton, QDialogButtonBox, QLabel,
    QComboBox, QMessageBox, QInputDialog, QTabWidget, QWidget
)

from core.models import Idea, Goal, Category
from core.services import (
    update_idea,
    get_goals_for_idea, get_categories_for_idea,
    set_goals_for_idea, set_categories_for_idea,
    list_goals, list_categories,
    create_goal, create_category,
    list_ideas_for_goal,
)


class CheckList(QListWidget):
    """Список с чекбоксами вместо выделения."""

    def __init__(self):
        super().__init__()
        self.setSelectionMode(QListWidget.NoSelection)

    def set_items(self, items, checked_ids=None):
        checked_ids = set(checked_ids or [])
        self.clear()
        for obj in items:
            it = QListWidgetItem(obj.name)
            it.setData(Qt.UserRole, obj.id)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(
                Qt.Checked if obj.id in checked_ids else Qt.Unchecked
            )
            self.addItem(it)

    def checked_ids(self):
        result = []
        for i in range(self.count()):
            it = self.item(i)
            if it.checkState() == Qt.Checked:
                result.append(it.data(Qt.UserRole))
        return result


class IdeaEditDialog(QDialog):
    def __init__(self, idea: Idea, parent=None):
        super().__init__(parent)
        self.idea = idea
        self.setWindowTitle("Редактирование идеи")
        self.resize(600, 640)

        layout = QVBoxLayout(self)

        form = QFormLayout()
        self.title_edit = QLineEdit(idea.title)
        form.addRow("Заголовок:", self.title_edit)
        layout.addLayout(form)

        layout.addWidget(QLabel("Описание:"))
        self.desc_edit = QTextEdit(idea.description)
        layout.addWidget(self.desc_edit, 2)

        layout.addWidget(QLabel("Цели:"))
        self.goals_list = CheckList()
        layout.addWidget(self.goals_list, 1)
        g_row = QHBoxLayout()
        g_add = QPushButton("+ Цель")
        g_add.clicked.connect(self._add_goal)
        g_row.addWidget(g_add)
        g_row.addStretch()
        layout.addLayout(g_row)

        layout.addWidget(QLabel("Категории:"))
        self.cats_list = CheckList()
        layout.addWidget(self.cats_list, 1)
        c_row = QHBoxLayout()
        c_add = QPushButton("+ Категория")
        c_add.clicked.connect(self._add_category)
        c_row.addWidget(c_add)
        c_row.addStretch()
        layout.addLayout(c_row)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        layout.addWidget(bb)

        self._reload_goals()
        self._reload_categories()

    def _reload_goals(self):
        goals = list_goals()
        checked = [g.id for g in get_goals_for_idea(self.idea)]
        self.goals_list.set_items(goals, checked)

    def _reload_categories(self):
        cats = list_categories()
        checked = [c.id for c in get_categories_for_idea(self.idea)]
        self.cats_list.set_items(cats, checked)

    def _add_goal(self):
        name, ok = QInputDialog.getText(self, "Новая цель", "Название:")
        if ok and name.strip():
            try:
                create_goal(name.strip())
            except Exception as e:
                QMessageBox.warning(self, "Ошибка", str(e))
                return
            self._reload_goals()

    def _add_category(self):
        name, ok = QInputDialog.getText(self, "Новая категория", "Название:")
        if ok and name.strip():
            try:
                create_category(name.strip())
            except Exception as e:
                QMessageBox.warning(self, "Ошибка", str(e))
                return
            self._reload_categories()

    def _save(self):
        title = self.title_edit.text().strip()
        if not title:
            QMessageBox.warning(self, "Ошибка", "Заголовок не может быть пустым")
            return
        update_idea(self.idea, title, self.desc_edit.toPlainText())

        goals_map = {g.id: g for g in list_goals()}
        cats_map = {c.id: c for c in list_categories()}
        set_goals_for_idea(
            self.idea, [goals_map[i] for i in self.goals_list.checked_ids()]
        )
        set_categories_for_idea(
            self.idea, [cats_map[i] for i in self.cats_list.checked_ids()]
        )
        self.accept()


class ConnectionDialog(QDialog):
    def __init__(self, ideas, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Связать идеи")
        self.resize(500, 260)
        self._ideas = {i.id: i for i in ideas}
        self.idea_a: Idea | None = None
        self.idea_b: Idea | None = None
        self.description: str = ""

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.combo_a = QComboBox()
        self.combo_b = QComboBox()
        for i in ideas:
            self.combo_a.addItem(i.title, i.id)
            self.combo_b.addItem(i.title, i.id)
        if len(ideas) >= 2:
            self.combo_b.setCurrentIndex(1)

        form.addRow("Идея A:", self.combo_a)
        form.addRow("Идея B:", self.combo_b)
        layout.addLayout(form)

        layout.addWidget(QLabel("Связь (до 200 символов):"))
        self.desc_edit = QLineEdit()
        self.desc_edit.setMaxLength(200)
        layout.addWidget(self.desc_edit)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        layout.addWidget(bb)

    def _save(self):
        a_id = self.combo_a.currentData()
        b_id = self.combo_b.currentData()
        if a_id == b_id:
            QMessageBox.warning(self, "Ошибка", "Выберите две разные идеи")
            return
        desc = self.desc_edit.text().strip()
        if not desc:
            QMessageBox.warning(self, "Ошибка", "Введите описание связи")
            return
        self.idea_a = self._ideas[a_id]
        self.idea_b = self._ideas[b_id]
        self.description = desc
        self.accept()


class GoalsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Цели и категории")
        self.resize(760, 520)

        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        # Цели
        g_tab = QWidget()
        g_l = QHBoxLayout(g_tab)
        self.goals_list = QListWidget()
        self.goals_list.currentItemChanged.connect(self._on_goal_selected)
        g_l.addWidget(self.goals_list, 1)
        self.goal_ideas = QListWidget()
        g_l.addWidget(self.goal_ideas, 2)
        g_btns = QVBoxLayout()
        g_add = QPushButton("+ Цель")
        g_add.clicked.connect(self._add_goal)
        g_btns.addWidget(g_add)
        g_btns.addStretch()
        g_l.addLayout(g_btns)
        tabs.addTab(g_tab, "Цели")

        # Категории
        c_tab = QWidget()
        c_l = QHBoxLayout(c_tab)
        self.cats_list = QListWidget()
        c_l.addWidget(self.cats_list, 1)
        c_btns = QVBoxLayout()
        c_add = QPushButton("+ Категория")
        c_add.clicked.connect(self._add_category)
        c_btns.addWidget(c_add)
        c_btns.addStretch()
        c_l.addLayout(c_btns)
        tabs.addTab(c_tab, "Категории")

        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        layout.addWidget(bb)

        self._reload()

    def _reload(self):
        self.goals_list.clear()
        for g in list_goals():
            it = QListWidgetItem(g.name)
            it.setData(Qt.UserRole, g.id)
            self.goals_list.addItem(it)
        self.cats_list.clear()
        for c in list_categories():
            it = QListWidgetItem(c.name)
            it.setData(Qt.UserRole, c.id)
            self.cats_list.addItem(it)

    def _on_goal_selected(self, current, previous):
        self.goal_ideas.clear()
        if not current:
            return
        goal = Goal.get_or_none(Goal.id == current.data(Qt.UserRole))
        if not goal:
            return
        for idea in list_ideas_for_goal(goal):
            self.goal_ideas.addItem(idea.title)

    def _add_goal(self):
        name, ok = QInputDialog.getText(self, "Новая цель", "Название:")
        if ok and name.strip():
            try:
                create_goal(name.strip())
            except Exception as e:
                QMessageBox.warning(self, "Ошибка", str(e))
                return
            self._reload()

    def _add_category(self):
        name, ok = QInputDialog.getText(self, "Новая категория", "Название:")
        if ok and name.strip():
            try:
                create_category(name.strip())
            except Exception as e:
                QMessageBox.warning(self, "Ошибка", str(e))
                return
            self._reload()