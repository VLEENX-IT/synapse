from PySide6.QtCore import Qt, QTimer, QEvent
from datetime import datetime, timedelta
from pathlib import Path
from PySide6.QtGui import QAction, QKeySequence, QColor, QKeyEvent
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QListWidget,
    QListWidgetItem, QLabel, QLineEdit, QPushButton, QTextEdit, QToolBar,
    QMessageBox, QDialog, QSystemTrayIcon, QStyle, QMenu, QApplication,
    QTabWidget, QInputDialog, QFileDialog, QColorDialog, QDockWidget,
    QAbstractItemView
)

from core.models import Idea, Connection
import core.db as db_module
from core.backup import export_database, import_database
from core.models import init_db
from core.services import (
    create_idea, delete_idea, list_ideas, total_connections,
    get_goals_for_idea, get_categories_for_idea,
    create_connection, connections_for_idea, other_idea,
    random_idea, random_pair, update_idea_color, mark_idea_touched,
)
from hotkeys import HotkeyManager
from ui.dialogs import IdeaEditDialog, ConnectionDialog, GoalsDialog
from ui.techniques import TechniquesDialog
from ui.workspace import WorkspaceView, MiniMapView, set_workspace_theme
from ui.settings import SettingsDialog, app_settings, apply_theme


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



class GlobalSearchDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Глобальный поиск")
        self.resize(620, 420)
        layout = QVBoxLayout(self)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Искать по названию и описанию идеи…")
        layout.addWidget(self.query)
        self.results = QListWidget()
        layout.addWidget(self.results, 1)
        self.query.textChanged.connect(self._search)
        self.results.itemDoubleClicked.connect(self.accept)
        self._ideas = {}
        self.query.setFocus()

    def _search(self, text):
        self.results.clear()
        self._ideas.clear()
        for idea in list_ideas(text.strip())[:200]:
            item = QListWidgetItem(idea.title)
            snippet = (idea.description or "").replace("\n", " ")
            if snippet:
                item.setToolTip(snippet)
            item.setData(Qt.UserRole, idea.id)
            self.results.addItem(item)
            self._ideas[idea.id] = idea

    def selected_id(self):
        item = self.results.currentItem()
        return item.data(Qt.UserRole) if item else None


class MainWindow(QMainWindow):
    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.settings = app_settings()
        self.setWindowTitle("SYNAPSE")
        self.resize(1200, 760)

        self._build_toolbar()
        self._build_central()
        self._build_tray()
        self._setup_hotkey()
        self._setup_minimap()
        self._apply_saved_settings()
        self.refresh_all()
        QTimer.singleShot(150, self._restore_workspace_view)
        QTimer.singleShot(1200, self._show_idea_of_day)
        self._reminder_timer = QTimer(self)
        self._reminder_timer.timeout.connect(self._check_idea_reminders)
        self._reminder_timer.start(6 * 60 * 60 * 1000)
        QTimer.singleShot(2500, self._check_idea_reminders)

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

        a_search = QAction("Глобальный поиск", self)
        a_search.setShortcut(QKeySequence("Ctrl+K"))
        a_search.triggered.connect(self.action_global_search)
        tb.addAction(a_search)

        a_settings = QAction("Настройки", self)
        a_settings.triggered.connect(self.action_settings)
        tb.addAction(a_settings)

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
        self.hotkeys.triggered.connect(self._show_from_tray)
        self._register_configured_hotkey()

    def _register_configured_hotkey(self):
        text = str(self.settings.value("hotkey", "Ctrl+Shift+I")).replace(" ", "")
        parts = text.lower().split("+")
        modifiers = 0x4000  # MOD_NOREPEAT
        vk = None
        modifier_map = {"ctrl": 0x0002, "control": 0x0002,
                        "shift": 0x0004, "alt": 0x0001, "win": 0x0008}
        for part in parts:
            if part in modifier_map:
                modifiers |= modifier_map[part]
            elif len(part) == 1 and part.isalnum():
                vk = ord(part.upper())
            else:
                vk_map = {"f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73,
                          "f5": 0x74, "f6": 0x75, "f7": 0x76, "f8": 0x77,
                          "f9": 0x78, "f10": 0x79, "f11": 0x7a, "f12": 0x7b}
                vk = vk_map.get(part)
        if vk is None:
            vk, modifiers = ord("I"), 0x0002 | 0x0004 | 0x4000
        self.hotkeys.unregister()
        if not self.hotkeys.register(vk=vk, modifiers=modifiers):
            self.tray.showMessage("SYNAPSE", f"Не удалось зарегистрировать хоткей {text}. Проверьте сочетание в настройках.")


    def _setup_minimap(self):
        self.minimap_dock = QDockWidget("Обзор пространства", self)
        self.minimap = MiniMapView(self.workspace_view, self.minimap_dock)
        self.minimap_dock.setWidget(self.minimap)
        self.minimap_dock.setAllowedAreas(Qt.RightDockWidgetArea | Qt.BottomDockWidgetArea)
        self.addDockWidget(Qt.RightDockWidgetArea, self.minimap_dock)
        self.minimap_dock.setMinimumWidth(190)
        self.workspace_view.horizontalScrollBar().valueChanged.connect(self._update_minimap)
        self.workspace_view.verticalScrollBar().valueChanged.connect(self._update_minimap)
        self.workspace_view.viewport().installEventFilter(self)

    def _update_minimap(self, *args):
        if hasattr(self, "minimap"):
            self.minimap.viewport().update()

    def eventFilter(self, obj, event):
        if hasattr(self, "workspace_view") and obj is self.workspace_view.viewport():
            if event.type() in (QEvent.Resize, QEvent.Paint):
                self._update_minimap()
        return super().eventFilter(obj, event)

    def _apply_saved_settings(self):
        theme = self.settings.value("theme", "light")
        font_size = int(self.settings.value("font_size", 10))
        apply_theme(self.app, theme, font_size)
        set_workspace_theme(theme == "dark", font_size / 10.0)

    def _restore_workspace_view(self):
        try:
            scale = float(self.settings.value("workspace_scale", 1.0))
            cx = float(self.settings.value("workspace_center_x", 450))
            cy = float(self.settings.value("workspace_center_y", 300))
            self.workspace_view.resetTransform()
            self.workspace_view.scale(scale, scale)
            self.workspace_view.centerOn(cx, cy)
            self.minimap.fit_overview()
        except (TypeError, ValueError):
            pass

    def _save_workspace_view(self):
        center = self.workspace_view.mapToScene(self.workspace_view.viewport().rect().center())
        scale = self.workspace_view.transform().m11()
        self.settings.setValue("workspace_scale", scale)
        self.settings.setValue("workspace_center_x", center.x())
        self.settings.setValue("workspace_center_y", center.y())

    def action_global_search(self):
        dlg = GlobalSearchDialog(self)
        if dlg.exec() == QDialog.Accepted:
            idea_id = dlg.selected_id()
            if idea_id:
                self.tabs.setCurrentIndex(0)
                self.search_edit.clear()
                self.refresh_ideas()
                self._select_idea_by_id(idea_id)

    def action_settings(self):
        dlg = SettingsDialog(self.settings, db_module.DB_PATH, self)
        if dlg.exec() != QDialog.Accepted:
            return
        values = dlg.values()
        hotkey = values["hotkey"]
        if not hotkey:
            QMessageBox.warning(self, "Настройки", "Глобальный хоткей не может быть пустым.")
            return
        new_path = values["db_path"]
        if not new_path:
            QMessageBox.warning(self, "Настройки", "Укажите путь к базе данных.")
            return
        if Path(new_path).expanduser().resolve() != db_module.DB_PATH.resolve():
            answer = QMessageBox.question(
                self, "Смена базы данных",
                "Переключиться на другой файл базы данных?\n"
                "Данные в прежней базе останутся на месте. Новая база может быть пустой.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return
            old_path = db_module.DB_PATH
            try:
                db_module.set_database_path(new_path)
                init_db()
            except Exception as exc:
                try:
                    db_module.set_database_path(old_path)
                    init_db()
                except Exception:
                    pass
                QMessageBox.critical(self, "Ошибка базы данных", str(exc))
                return
        for key, value in values.items():
            self.settings.setValue(key, value)
        self._apply_saved_settings()
        self._register_configured_hotkey()
        self.refresh_all()

    def _show_idea_of_day(self):
        if not self.settings.value("idea_of_day", True, type=bool):
            return
        idea = random_idea()
        if idea and self.tray.isVisible():
            self.tray.showMessage("Идея дня", idea.title, QSystemTrayIcon.Information, 9000)

    def _check_idea_reminders(self):
        if not self.settings.value("reminders_enabled", True, type=bool):
            return
        days = int(self.settings.value("reminder_days", 7))
        cutoff = datetime.now() - timedelta(days=days)
        ideas = list(Idea.select().where(
            (Idea.last_touched_at <= cutoff) &
            ((Idea.last_reminded_at.is_null(True)) | (Idea.last_reminded_at <= cutoff))
        ).order_by(Idea.last_touched_at.asc()).limit(3))
        if not ideas or not self.tray.isVisible():
            return
        titles = "\n".join("• " + idea.title for idea in ideas)
        self.tray.showMessage("Пора вернуться к идеям", titles,
                              QSystemTrayIcon.Information, 10000)
        now = datetime.now()
        for idea in ideas:
            idea.last_reminded_at = now
            idea.save(only=[Idea.last_reminded_at])


    # ---------- трей ----------

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self._show_from_tray()

    def _show_from_tray(self):
        self.showNormal()
        self.activateWindow()

    def _quit(self):
        self._save_workspace_view()
        self.hotkeys.unregister()
        self.tray.hide()
        self.app.quit()

    def closeEvent(self, e):
        self._save_workspace_view()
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
                create_connection(dlg.idea_a, dlg.idea_b, dlg.description, dlg.relation_type)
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
        mark_idea_touched(idea)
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
                create_connection(dlg.idea_a, dlg.idea_b, dlg.description, dlg.relation_type)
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
        default_path = str(db_module.DB_PATH.with_name("synapse_backup.db"))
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
            self, "Импорт данных SYNAPSE", str(db_module.DB_PATH.parent),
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
        if hasattr(self, "minimap"):
            self.minimap.fit_overview()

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
            lines.append(f"↔ {other.title}: {c.relation_type} — {c.description}")
        self.detail_conns.setPlainText("\n".join(lines) or "Связей нет")

    def _clear_detail(self):
        self.detail_title.setText("")
        self.detail_date.setText("")
        self.detail_desc.setPlainText("")
        self.detail_meta.setText("")
        self.detail_conns.setPlainText("")