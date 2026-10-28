from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence, QColor
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QListWidget,
    QListWidgetItem, QLabel, QLineEdit, QPushButton, QTextEdit, QToolBar,
    QMessageBox, QDialog, QSystemTrayIcon, QStyle, QMenu, QApplication,
    QTabWidget, QInputDialog, QFileDialog, QColorDialog
)

from core.models import Idea, Connection
from core.db import DB_PATH
from core.backup import export_database, import_database
from core.services import (
    create_idea, delete_idea, list_ideas, total_connections,
    get_goals_for_idea, get_categories_for_idea,
    create_connection, connections_for_idea, other_idea,
    random_idea, random_pair, update_idea_color,
)
from hotkeys import HotkeyManager
from ui.dialogs import IdeaEditDialog, ConnectionDialog, GoalsDialog
from ui.techniques import TechniquesDialog
from ui.workspace import WorkspaceView


class QuickInputDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Новая идея")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setModal(True)
        self.resize(520, 240)

        self._created_id = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Заголовок:"))
        self.title_edit = QLineEdit()
        layout.addWidget(self.title_edit)

        layout.addWidget(QLabel("Описание (необязательно):"))
        self.desc_edit = QTextEdit()
        self.desc_edit.setFixedHeight(90)
        layout.addWidget(self.desc_edit)

        row = QHBoxLayout()
        row.addStretch()
        self.save_btn = QPushButton("Сохранить (Ctrl+Enter)")
        self.save_btn.clicked.connect(self._save)
        row.addWidget(self.save_btn)
        layout.addLayout(row)

        self.title_edit.setFocus()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.reject()
            return
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and (e.modifiers() & Qt.ControlModifier):
            self._save()
            return
        super().keyPressEvent(e)

    def _save(self):
        title = self.title_edit.text().strip()
        if not title:
            QMessageBox.warning(self, "Ошибка", "Введите заголовок")
            return
        idea = create_idea(title, self.desc_edit.toPlainText())
        self._created_id = idea.id
        self.accept()

    def created_id(self):
        return self._created_id


class MainWindow(QMainWindow):
    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.setWindowTitle("SYNAPSE")
        self.resize(1200, 760)

        self._build_toolbar()
        self._build_central()
        self._build_tray()
        self._setup_hotkey()

        self.refresh_all()

    # ---------- UI ----------

    def _build_toolbar(self):
        tb = QToolBar("main")
        tb.setMovable(False)
        self.addToolBar(tb)

        a_new = QAction("Новая идея", self)
        a_new.setShortcut(QKeySequence("Ctrl+N"))
        a_new.triggered.connect(self.action_new_idea)
        tb.addAction(a_new)

        a_rnd = QAction("Случайная идея", self)
        a_rnd.setShortcut(QKeySequence("Ctrl+R"))
        a_rnd.triggered.connect(self.action_random_idea)
        tb.addAction(a_rnd)

        a_pair = QAction("Случайная пара", self)
        a_pair.setShortcut(QKeySequence("Ctrl+P"))
        a_pair.triggered.connect(self.action_random_pair)
        tb.addAction(a_pair)

        tb.addSeparator()

        a_conn = QAction("Связать идеи", self)
        a_conn.triggered.connect(self.action_new_connection)
        tb.addAction(a_conn)

        a_tech = QAction("Техники", self)
        a_tech.triggered.connect(self.action_techniques)
        tb.addAction(a_tech)

        a_goals = QAction("Цели и категории", self)
        a_goals.triggered.connect(self.action_goals)
        tb.addAction(a_goals)

        tb.addSeparator()

        a_export = QAction("Экспорт данных", self)
        a_export.triggered.connect(self.action_export_data)
        tb.addAction(a_export)

        a_import = QAction("Импорт данных", self)
        a_import.triggered.connect(self.action_import_data)
        tb.addAction(a_import)

        tb.addSeparator()

        a_refresh = QAction("Обновить", self)
        a_refresh.setShortcut(QKeySequence("F5"))
        a_refresh.triggered.connect(self.refresh_all)
        tb.addAction(a_refresh)

    def _build_central(self):
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_list_tab(), "Список")

        self.workspace_view = WorkspaceView()
        sc = self.workspace_view.workspace_scene
        sc.idea_edit_requested.connect(self._open_idea_by_id)
        sc.idea_delete_requested.connect(self._delete_idea_by_id)
        sc.idea_connect_requested.connect(self._connect_from_idea)
        sc.idea_color_requested.connect(self._change_idea_color)
        sc.connection_edit_requested.connect(self._edit_connection_by_id)
        self.tabs.addTab(self.workspace_view, "Пространство")

        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.setCentralWidget(self.tabs)

    def _build_list_tab(self) -> QWidget:
        splitter = QSplitter(Qt.Horizontal)

        left = QWidget()
        l_lay = QVBoxLayout(left)
        l_lay.setContentsMargins(6, 6, 6, 6)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Поиск...")
        self.search_edit.textChanged.connect(self.refresh_ideas)
        l_lay.addWidget(self.search_edit)

        self.idea_list = QListWidget()
        self.idea_list.currentItemChanged.connect(self._on_idea_selected)
        l_lay.addWidget(self.idea_list, 1)

        self.counter_label = QLabel()
        l_lay.addWidget(self.counter_label)

        splitter.addWidget(left)

        right = QWidget()
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(6, 6, 6, 6)

        self.detail_title = QLabel()
        f = self.detail_title.font()
        f.setPointSize(f.pointSize() + 3)
        f.setBold(True)
        self.detail_title.setFont(f)
        self.detail_title.setWordWrap(True)
        r_lay.addWidget(self.detail_title)

        self.detail_date = QLabel()
        self.detail_date.setStyleSheet("color: gray;")
        r_lay.addWidget(self.detail_date)

        self.detail_desc = QTextEdit()
        self.detail_desc.setReadOnly(True)
        r_lay.addWidget(self.detail_desc, 1)

        self.detail_meta = QLabel()
        self.detail_meta.setWordWrap(True)
        r_lay.addWidget(self.detail_meta)

        r_lay.addWidget(QLabel("Связи:"))
        self.detail_conns = QTextEdit()
        self.detail_conns.setReadOnly(True)
        self.detail_conns.setFixedHeight(150)
        r_lay.addWidget(self.detail_conns)

        btn_row = QHBoxLayout()
        self.btn_edit = QPushButton("Редактировать")
        self.btn_edit.clicked.connect(self.action_edit_idea)
        btn_row.addWidget(self.btn_edit)
        self.btn_delete = QPushButton("Удалить")
        self.btn_delete.clicked.connect(self.action_delete_idea)
        btn_row.addWidget(self.btn_delete)
        btn_row.addStretch()
        r_lay.addLayout(btn_row)

        splitter.addWidget(right)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        return splitter

    def _build_tray(self):
        self.tray = QSystemTrayIcon(self)
        icon = self.style().standardIcon(QStyle.SP_FileDialogInfoView)
        self.tray.setIcon(icon)

        menu = QMenu()
        a_open = menu.addAction("Открыть")
        a_open.triggered.connect(self._show_from_tray)
        a_new = menu.addAction("Новая идея")
        a_new.triggered.connect(self.action_new_idea)
        menu.addSeparator()
        a_quit = menu.addAction("Выход")
        a_quit.triggered.connect(self._quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _setup_hotkey(self):
        self.hotkeys = HotkeyManager(self.app)
        self.hotkeys.triggered.connect(self.action_new_idea)
        if not self.hotkeys.register():
            print("Не удалось зарегистрировать глобальный хоткей Ctrl+Shift+I")

    # ---------- трей ----------

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self._show_from_tray()

    def _show_from_tray(self):
        self.showNormal()
        self.activateWindow()

    def _quit(self):
        self.hotkeys.unregister()
        self.tray.hide()
        self.app.quit()

    def closeEvent(self, e):
        e.ignore()
        self.hide()
        self.tray.showMessage(
            "SYNAPSE",
            "Приложение свёрнуто в трей.\nCtrl+Shift+I — быстрый ввод идеи."
        )

    # ---------- вкладки ----------

    def _on_tab_changed(self, index):
        if self.tabs.widget(index) is self.workspace_view:
            self.refresh_workspace()

    # ---------- действия ----------

    def action_new_idea(self):
        dlg = QuickInputDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self.refresh_all()
            if dlg.created_id():
                self._select_idea_by_id(dlg.created_id())

    def action_random_idea(self):
        idea = random_idea()
        if not idea:
            QMessageBox.information(self, "Пусто", "Нет идей для выбора")
            return
        self.tabs.setCurrentIndex(0)
        self._select_idea_by_id(idea.id)

    def action_random_pair(self):
        pair = random_pair()
        if not pair:
            QMessageBox.information(self, "Мало идей", "Нужно минимум две идеи")
            return
        a, b = pair
        self.tabs.setCurrentIndex(0)
        self._select_idea_by_id(a.id)
        QMessageBox.information(
            self, "Случайная пара",
            f"Идея 1: {a.title}\n\n"
            f"Идея 2: {b.title}\n\n"
            f"Попробуйте найти между ними связь."
        )

    def action_new_connection(self):
        ideas = list_ideas()
        if len(ideas) < 2:
            QMessageBox.information(self, "Мало идей", "Нужно минимум две идеи")
            return
        dlg = ConnectionDialog(ideas, self)
        if dlg.exec() == QDialog.Accepted:
            try:
                create_connection(dlg.idea_a, dlg.idea_b, dlg.description)
            except ValueError as e:
                QMessageBox.warning(self, "Ошибка", str(e))
                return
            self.refresh_all()

    def action_techniques(self):
        dlg = TechniquesDialog(self)
        dlg.exec()
        self.refresh_all()

    def action_goals(self):
        dlg = GoalsDialog(self)
        dlg.exec()
        self.refresh_all()

    def action_edit_idea(self):
        idea = self._current_idea()
        if not idea:
            return
        self._open_idea_by_id(idea.id)

    def action_delete_idea(self):
        idea = self._current_idea()
        if not idea:
            return
        self._delete_idea_by_id(idea.id)

    def _open_idea_by_id(self, idea_id: int):
        idea = Idea.get_or_none(Idea.id == idea_id)
        if not idea:
            return
        dlg = IdeaEditDialog(idea, self)
        if dlg.exec() == QDialog.Accepted:
            self.refresh_all()
            self._select_idea_by_id(idea.id)

    def _delete_idea_by_id(self, idea_id: int):
        idea = Idea.get_or_none(Idea.id == idea_id)
        if not idea:
            return
        if QMessageBox.question(
            self, "Удалить", f"Удалить идею «{idea.title}»?"
        ) == QMessageBox.Yes:
            delete_idea(idea)
            self.refresh_all()

    def _connect_from_idea(self, idea_id: int):
        ideas = list_ideas()
        if len(ideas) < 2:
            QMessageBox.information(self, "Мало идей", "Нужно минимум две идеи")
            return
        dlg = ConnectionDialog(ideas, self)
        for i in range(dlg.combo_a.count()):
            if dlg.combo_a.itemData(i) == idea_id:
                dlg.combo_a.setCurrentIndex(i)
                break
        if dlg.combo_b.currentData() == idea_id:
            for i in range(dlg.combo_b.count()):
                if dlg.combo_b.itemData(i) != idea_id:
                    dlg.combo_b.setCurrentIndex(i)
                    break
        if dlg.exec() == QDialog.Accepted:
            try:
                create_connection(dlg.idea_a, dlg.idea_b, dlg.description)
            except ValueError as e:
                QMessageBox.warning(self, "Ошибка", str(e))
                return
            self.refresh_all()

    def _edit_connection_by_id(self, conn_id: int):
        conn = Connection.get_or_none(Connection.id == conn_id)
        if not conn:
            return
        text, ok = QInputDialog.getText(
            self, "Связь", "Описание (до 200 символов, пусто — удалить):",
            text=conn.description,
        )
        if not ok:
            return
        text = (text or "").strip()
        if not text:
            if QMessageBox.question(
                self, "Удалить связь?", "Удалить эту связь?"
            ) == QMessageBox.Yes:
                conn.delete_instance()
                self.refresh_all()
            return
        if len(text) > 200:
            QMessageBox.warning(self, "Ошибка", "Максимум 200 символов")
            return
        conn.description = text
        conn.save()
        self.refresh_all()

    def _change_idea_color(self, idea_id: int):
        idea = Idea.get_or_none(Idea.id == idea_id)
        if not idea:
            return
        initial = QColor(idea.accent_color or "#3b82f6")
        color = QColorDialog.getColor(initial, self, "Цвет карточки")
        if not color.isValid():
            return
        try:
            update_idea_color(idea, color.name())
            self.refresh_workspace()
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось изменить цвет: {exc}")

    def action_export_data(self):
        default_path = str(DB_PATH.with_name("synapse_backup.db"))
        path, _ = QFileDialog.getSaveFileName(
            self, "Экспорт данных SYNAPSE", default_path,
            "База данных SQLite (*.db);;Все файлы (*)",
        )
        if not path:
            return
        try:
            saved_path = export_database(path)
            QMessageBox.information(
                self, "Экспорт завершён",
                "Все идеи, связи, цели, категории и расположение карточек сохранены в файл:\n"
                f"{saved_path}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка экспорта", str(exc))

    def action_import_data(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Импорт данных SYNAPSE", str(DB_PATH.parent),
            "База данных SQLite (*.db *.sqlite *.sqlite3);;Все файлы (*)",
        )
        if not path:
            return
        answer = QMessageBox.warning(
            self, "Заменить текущие данные?",
            "Импорт заменит текущие идеи, цели, категории и связи данными из выбранного файла.\n\n"
            "Перед заменой приложение автоматически сохранит резервную копию текущей базы.\n\n"
            "Продолжить?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            backup_path = import_database(path)
            self.refresh_all()
            QMessageBox.information(
                self, "Импорт завершён",
                "Данные импортированы успешно.\n"
                f"Резервная копия прежних данных: {backup_path}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка импорта", str(exc))

    # ---------- данные ----------

    def refresh_all(self):
        self.refresh_ideas()
        self.refresh_workspace()

    def refresh_ideas(self):
        search = self.search_edit.text().strip()
        ideas = list_ideas(search)

        current = self._current_idea()
        current_id = current.id if current else None

        self.idea_list.blockSignals(True)
        self.idea_list.clear()
        for idea in ideas:
            it = QListWidgetItem(idea.title)
            it.setData(Qt.UserRole, idea.id)
            self.idea_list.addItem(it)
        self.idea_list.blockSignals(False)

        self.counter_label.setText(
            f"Идей: {len(ideas)}  |  Связей: {total_connections()}"
        )

        if current_id and self._select_idea_by_id(current_id):
            pass
        elif self.idea_list.count():
            self.idea_list.setCurrentRow(0)
        else:
            self._clear_detail()

    def refresh_workspace(self):
        self.workspace_view.workspace_scene.rebuild()

    def _current_idea(self):
        item = self.idea_list.currentItem()
        if not item:
            return None
        return Idea.get_or_none(Idea.id == item.data(Qt.UserRole))

    def _select_idea_by_id(self, idea_id) -> bool:
        for i in range(self.idea_list.count()):
            it = self.idea_list.item(i)
            if it.data(Qt.UserRole) == idea_id:
                self.idea_list.setCurrentItem(it)
                return True
        return False

    def _on_idea_selected(self, current, previous):
        idea = self._current_idea()
        if not idea:
            self._clear_detail()
            return

        self.detail_title.setText(idea.title)
        self.detail_date.setText(idea.created_at.strftime("%Y-%m-%d %H:%M"))
        self.detail_desc.setPlainText(idea.description)

        goals = get_goals_for_idea(idea)
        cats = get_categories_for_idea(idea)
        parts = []
        if goals:
            parts.append("Цели: " + ", ".join(g.name for g in goals))
        if cats:
            parts.append("Категории: " + ", ".join(c.name for c in cats))
        self.detail_meta.setText("\n".join(parts) or "Без цели и категории")

        conns = connections_for_idea(idea)
        lines = []
        for c in conns:
            other = other_idea(c, idea)
            lines.append(f"↔ {other.title}: {c.description}")
        self.detail_conns.setPlainText("\n".join(lines) or "Связей нет")

    def _clear_detail(self):
        self.detail_title.setText("")
        self.detail_date.setText("")
        self.detail_desc.setPlainText("")
        self.detail_meta.setText("")
        self.detail_conns.setPlainText("")