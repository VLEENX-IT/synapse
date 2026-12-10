from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QSplitter, QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit, QTextEdit,
    QListWidget, QListWidgetItem, QPushButton, QDialogButtonBox, QLabel,
    QComboBox, QMessageBox, QInputDialog, QTabWidget, QWidget,
    QScrollArea, QFrame, QColorDialog
)

from core.models import Idea, Goal, Category, Cluster
from ui.settings import app_settings
from ui.widgets import ResizableSection, remember_size
from core.services import (
    update_idea,
    get_goals_for_idea, get_categories_for_idea,
    set_goals_for_idea, set_categories_for_idea,
    list_goals, list_categories,
    create_goal, create_category,
    list_ideas_for_goal,
    list_clusters, get_clusters_for_idea, set_clusters_for_idea,
    create_cluster, delete_goal, delete_category, delete_cluster,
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
    """Редактирование идеи.

    Заголовок, статус и кнопки OK/Отмена закреплены. Блоки между ними лежат
    в прокручиваемой области, у каждого блока можно тянуть нижнюю «ручку» и
    менять высоту, а также сворачивать блок целиком. Размеры запоминаются.
    """

    DEFAULT_HEIGHTS = {"desc": 150, "goals": 120, "cats": 120, "clusters": 120}

    def __init__(self, idea: Idea, parent=None):
        super().__init__(parent)
        self.idea = idea
        self.settings = app_settings()
        self.setWindowTitle("Редактирование идеи")
        self.setMinimumSize(480, 380)
        self.setSizeGripEnabled(True)
        self.resize(
            int(self.settings.value("edit_dialog_w", 720)),
            int(self.settings.value("edit_dialog_h", 780)),
        )

        root = QVBoxLayout(self)

        # --- закреплённая шапка ---
        header = QFrame()
        header.setObjectName("panel")
        form = QFormLayout(header)
        self.title_edit = QLineEdit(idea.title)
        form.addRow("Заголовок:", self.title_edit)
        self.status_combo = QComboBox()
        self.status_combo.addItems(["В работе", "Прототип", "Готово", "Отложено", "Архив"])
        self.status_combo.setCurrentText(getattr(idea, "status", "В работе"))
        form.addRow("Статус:", self.status_combo)
        root.addWidget(header)

        # --- прокручиваемые блоки ---
        self.desc_edit = QTextEdit(idea.description)
        self.goals_list = CheckList()
        self.cats_list = CheckList()
        self.clusters_list = CheckList()

        g_add = QPushButton("+ Цель")
        g_add.clicked.connect(self._add_goal)
        c_add = QPushButton("+ Категория")
        c_add.clicked.connect(self._add_category)
        k_add = QPushButton("+ Кластер")
        k_add.clicked.connect(self._add_cluster)

        self.sections = {
            "desc": ResizableSection("Описание", self.desc_edit),
            "goals": ResizableSection("Цели", self.goals_list, header_widget=g_add),
            "cats": ResizableSection("Категории", self.cats_list, header_widget=c_add),
            "clusters": ResizableSection("Кластеры", self.clusters_list, header_widget=k_add),
        }

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 8, 0)
        body_layout.setSpacing(10)
        for key, section in self.sections.items():
            section.set_content_height(
                int(self.settings.value(f"edit_h_{key}", self.DEFAULT_HEIGHTS[key])))
            section.set_collapsed(
                str(self.settings.value(f"edit_collapsed_{key}", "false")).lower() == "true")
            body_layout.addWidget(section)
        body_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        # --- закреплённые кнопки ---
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

        self._reload_goals()
        self._reload_categories()
        self._reload_clusters()

    # --- запоминание размеров ---

    def done(self, result):
        self.settings.setValue("edit_dialog_w", self.width())
        self.settings.setValue("edit_dialog_h", self.height())
        for key, section in self.sections.items():
            self.settings.setValue(f"edit_h_{key}", section.height_value())
            self.settings.setValue(f"edit_collapsed_{key}", section.is_collapsed())
        super().done(result)

    # --- списки (отмеченное пользователем сохраняется при добавлении новых) ---

    def _reload_goals(self, extra_id=None, keep_current=False):
        checked = set(self.goals_list.checked_ids()) if keep_current else {
            g.id for g in get_goals_for_idea(self.idea)}
        if extra_id is not None:
            checked.add(extra_id)
        self.goals_list.set_items(list_goals(), checked)

    def _reload_categories(self, extra_id=None, keep_current=False):
        checked = set(self.cats_list.checked_ids()) if keep_current else {
            c.id for c in get_categories_for_idea(self.idea)}
        if extra_id is not None:
            checked.add(extra_id)
        self.cats_list.set_items(list_categories(), checked)

    def _reload_clusters(self, extra_id=None, keep_current=False):
        checked = set(self.clusters_list.checked_ids()) if keep_current else {
            c.id for c in get_clusters_for_idea(self.idea)}
        if extra_id is not None:
            checked.add(extra_id)
        self.clusters_list.set_items(list_clusters(), checked)

    def _add_goal(self):
        name, ok = QInputDialog.getText(self, "Новая цель", "Название:")
        if ok and name.strip():
            try:
                goal = create_goal(name.strip())
            except Exception as e:
                QMessageBox.warning(self, "Ошибка", str(e))
                return
            self._reload_goals(goal.id, keep_current=True)

    def _add_category(self):
        name, ok = QInputDialog.getText(self, "Новая категория", "Название:")
        if ok and name.strip():
            try:
                category = create_category(name.strip())
            except Exception as e:
                QMessageBox.warning(self, "Ошибка", str(e))
                return
            self._reload_categories(category.id, keep_current=True)

    def _add_cluster(self):
        name, ok = QInputDialog.getText(self, "Новый кластер", "Название:")
        if not (ok and name.strip()):
            return
        color = QColorDialog.getColor(QColor("#8b5cf6"), self, "Цвет кластера")
        if not color.isValid():
            return
        try:
            cluster = create_cluster(name.strip(), color.name())
        except Exception as e:
            QMessageBox.warning(self, "Ошибка", str(e))
            return
        self._reload_clusters(cluster.id, keep_current=True)

    def _save(self):
        title = self.title_edit.text().strip()
        if not title:
            QMessageBox.warning(self, "Ошибка", "Заголовок не может быть пустым")
            return
        update_idea(self.idea, title, self.desc_edit.toPlainText())
        self.idea.status = self.status_combo.currentText()
        self.idea.save(only=[Idea.status])

        goals_map = {g.id: g for g in list_goals()}
        cats_map = {c.id: c for c in list_categories()}
        set_goals_for_idea(
            self.idea, [goals_map[i] for i in self.goals_list.checked_ids()]
        )
        set_categories_for_idea(
            self.idea, [cats_map[i] for i in self.cats_list.checked_ids()]
        )
        clusters_map = {c.id: c for c in list_clusters()}
        set_clusters_for_idea(
            self.idea, [clusters_map[i] for i in self.clusters_list.checked_ids()]
        )
        self.accept()


class ConnectionDialog(QDialog):
    def __init__(self, ideas, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Связать идеи")
        remember_size(self, "connection", 520, 280, 400, 240)
        self._ideas = {i.id: i for i in ideas}
        self.idea_a: Idea | None = None
        self.idea_b: Idea | None = None
        self.description: str = ""
        self.relation_type: str = "Связь"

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
        self.relation_combo = QComboBox()
        for relation in ("вдохновляет", "противоречит", "объединяется с", "развитие", "Связь"):
            self.relation_combo.addItem(relation)
        form.addRow("Тип связи:", self.relation_combo)
        layout.addLayout(form)

        layout.addWidget(QLabel("Комментарий к связи (необязательно, до 200 символов):"))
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
        self.idea_a = self._ideas[a_id]
        self.idea_b = self._ideas[b_id]
        self.description = desc
        self.relation_type = self.relation_combo.currentText()
        self.accept()


class GoalsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Цели и категории")
        remember_size(self, "goals", 820, 560, 560, 360)

        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        # Цели
        g_tab = QWidget()
        g_l = QHBoxLayout(g_tab)
        self.goals_list = QListWidget()
        self.goals_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.goals_list.itemSelectionChanged.connect(self._on_goal_selected)
        self.goal_ideas = QListWidget()
        # ширину «цели | её идеи» можно менять, потянув разделитель
        g_split = QSplitter(Qt.Horizontal)
        g_split.setChildrenCollapsible(False)
        g_split.addWidget(self._titled("Цели", self.goals_list))
        g_split.addWidget(self._titled("Идеи выбранных целей", self.goal_ideas))
        g_split.setStretchFactor(0, 1)
        g_split.setStretchFactor(1, 2)
        g_l.addWidget(g_split, 1)
        g_btns = QVBoxLayout()
        g_add = QPushButton("+ Цель")
        g_add.clicked.connect(self._add_goal)
        g_btns.addWidget(g_add)
        g_del = QPushButton("Удалить выбранные")
        g_del.clicked.connect(self._delete_goal)
        g_btns.addWidget(g_del)
        g_btns_all = QPushButton("Выбрать все")
        g_btns_all.clicked.connect(self.goals_list.selectAll)
        g_btns.addWidget(g_btns_all)
        g_btns.addStretch()
        g_l.addLayout(g_btns)
        tabs.addTab(g_tab, "Цели")

        # Категории
        c_tab = QWidget()
        c_l = QHBoxLayout(c_tab)
        self.cats_list = QListWidget()
        self.cats_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        c_l.addWidget(self.cats_list, 1)
        c_btns = QVBoxLayout()
        c_add = QPushButton("+ Категория")
        c_add.clicked.connect(self._add_category)
        c_btns.addWidget(c_add)
        c_del = QPushButton("Удалить выбранные")
        c_del.clicked.connect(self._delete_category)
        c_btns.addWidget(c_del)
        c_btns_all = QPushButton("Выбрать все")
        c_btns_all.clicked.connect(self.cats_list.selectAll)
        c_btns.addWidget(c_btns_all)
        c_btns.addStretch()
        c_l.addLayout(c_btns)
        tabs.addTab(c_tab, "Категории")

        # Кластеры
        cl_tab = QWidget()
        cl_l = QHBoxLayout(cl_tab)
        self.clusters_list = QListWidget()
        self.clusters_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        cl_l.addWidget(self.clusters_list, 1)
        cl_btns = QVBoxLayout()
        cl_add = QPushButton("+ Кластер")
        cl_add.clicked.connect(self._add_cluster)
        cl_btns.addWidget(cl_add)
        cl_del = QPushButton("Удалить выбранные")
        cl_del.clicked.connect(self._delete_cluster)
        cl_btns.addWidget(cl_del)
        cl_btns_all = QPushButton("Выбрать все")
        cl_btns_all.clicked.connect(self.clusters_list.selectAll)
        cl_btns.addWidget(cl_btns_all)
        cl_btns.addStretch()
        cl_l.addLayout(cl_btns)
        tabs.addTab(cl_tab, "Кластеры")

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
        self.clusters_list.clear()
        for c in list_clusters():
            it = QListWidgetItem(c.name)
            it.setData(Qt.UserRole, c.id)
            it.setForeground(__import__('PySide6.QtGui', fromlist=['QColor']).QColor(c.color))
            self.clusters_list.addItem(it)

    def _on_goal_selected(self, *_args):
        self.goal_ideas.clear()
        seen = set()
        for item in self.goals_list.selectedItems():
            goal = Goal.get_or_none(Goal.id == item.data(Qt.UserRole))
            if not goal:
                continue
            for idea in list_ideas_for_goal(goal):
                if idea.id not in seen:
                    seen.add(idea.id)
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
    @staticmethod
    def _titled(title, widget):
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        label = QLabel(title)
        label.setObjectName("sectionTitle")
        lay.addWidget(label)
        lay.addWidget(widget, 1)
        return box

    def _bulk_delete(self, widget, model, remover, what, note):
        items = widget.selectedItems()
        if not items:
            QMessageBox.information(self, "Удаление", f"Выберите {what} (Ctrl/Shift+клик).")
            return
        if len(items) == 1:
            text = f"Удалить «{items[0].text()}»? {note}"
        else:
            text = f"Удалить выбранные ({len(items)})? {note}"
        if QMessageBox.question(self, "Удаление", text) != QMessageBox.Yes:
            return
        for item in items:
            obj = model.get_or_none(model.id == item.data(Qt.UserRole))
            if obj:
                remover(obj)
        self._reload()

    def _delete_goal(self):
        self._bulk_delete(self.goals_list, Goal, delete_goal, "цели", "Они будут отвязаны от идей.")

    def _delete_category(self):
        self._bulk_delete(self.cats_list, Category, delete_category, "категории", "Они будут отвязаны от идей.")

    def _add_cluster(self):
        name, ok = QInputDialog.getText(self, "Новый кластер", "Название:")
        if ok and name.strip():
            try:
                create_cluster(name.strip())
            except Exception as exc:
                QMessageBox.warning(self, "Ошибка", str(exc))
            self._reload()

    def _delete_cluster(self):
        self._bulk_delete(self.clusters_list, Cluster, delete_cluster, "кластеры",
                          "Идеи останутся, но потеряют эту принадлежность.")


class TrashDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        from core.services import list_deleted_ideas, restore_idea
        self.setWindowTitle("Корзина")
        remember_size(self, "trash", 560, 420, 380, 260)
        self._ideas = {idea.id: idea for idea in list_deleted_ideas()}
        layout = QVBoxLayout(self)
        self.items = QListWidget()
        for idea in self._ideas.values():
            deleted = idea.deleted_at.strftime("%d.%m.%Y") if idea.deleted_at else ""
            item = QListWidgetItem(f"{idea.title}  ·  удалено {deleted}")
            item.setData(Qt.UserRole, idea.id)
            self.items.addItem(item)
        layout.addWidget(self.items, 1)
        row = QHBoxLayout()
        restore = QPushButton("Восстановить")
        restore.clicked.connect(self._restore)
        row.addWidget(restore)
        purge = QPushButton("Удалить навсегда")
        purge.clicked.connect(self._purge)
        row.addWidget(purge)
        row.addStretch()
        close = QPushButton("Закрыть")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        layout.addLayout(row)

    def _selected_id(self):
        item = self.items.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _restore(self):
        from core.services import restore_idea
        idea_id = self._selected_id()
        if idea_id is None:
            return
        idea = self._ideas[idea_id]
        restore_idea(idea)
        self.items.takeItem(self.items.currentRow())
        self._ideas.pop(idea_id, None)

    def _purge(self):
        from core.models import Idea
        idea_id = self._selected_id()
        if idea_id is None:
            return
        if QMessageBox.question(self, "Удалить навсегда", "Это действие нельзя отменить. Продолжить?") != QMessageBox.Yes:
            return
        idea = Idea.get_or_none(Idea.id == idea_id)
        if idea:
            idea.delete_instance(recursive=True)
        self.items.takeItem(self.items.currentRow())
        self._ideas.pop(idea_id, None)
