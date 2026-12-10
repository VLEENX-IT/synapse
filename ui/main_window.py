from PySide6.QtCore import Qt, QTimer, QEvent, QItemSelectionModel, QSize
from datetime import datetime, timedelta
from pathlib import Path
from PySide6.QtGui import QAction, QKeySequence, QColor, QKeyEvent, QPalette
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QListWidget,
    QListWidgetItem, QLabel, QLineEdit, QPushButton, QTextEdit, QToolBar,
    QMessageBox, QDialog, QSystemTrayIcon, QStyle, QMenu, QApplication,
    QTabWidget, QInputDialog, QFileDialog, QColorDialog, QDockWidget,
    QAbstractItemView, QToolButton, QFrame
)

from core.models import Idea, Connection
import core.db as db_module
from core.backup import export_database, import_database
from core.models import init_db
from core.history import HistoryManager, snapshot
from core.services import (
    create_idea, delete_idea, list_ideas, search_ideas_detailed, total_connections,
    get_goals_for_idea, get_categories_for_idea, get_clusters_for_idea,
    create_connection, connections_for_idea, other_idea,
    random_idea, random_pair, update_idea_color, mark_idea_touched,
    list_deleted_ideas, purge_expired_ideas,
    set_categories_for_idea, set_goals_for_idea, list_categories, list_goals,
    create_cluster, set_clusters_for_idea, list_clusters,
)
from hotkeys import HotkeyManager
from ui.dialogs import IdeaEditDialog, ConnectionDialog, GoalsDialog, TrashDialog
from ui.techniques import TechniquesDialog
from ui.workspace import WorkspaceView, MiniMapView, set_workspace_theme, set_workspace_options, set_workspace_controls
from ui.widgets import AdaptiveBar, HoverDropdownButton, remember_size
from ui.icons import gear_icon, save_icon
from ui.settings import SettingsDialog, app_settings, apply_theme, resolved_theme, theme_colors


# Горячие клавиши внутри приложения: (id, название, по умолчанию). Меняются в настройках.
SHORTCUT_DEFS = [
    ("new", "Новая идея", "Ctrl+N"),
    ("random", "Случайная идея", "Ctrl+R"),
    ("pair", "Случайная пара", "Ctrl+P"),
    ("undo", "Отменить действие", "Ctrl+Z"),
    ("redo", "Вернуть отменённое", "Ctrl+Y"),
    ("history", "История действий", ""),
    ("connect", "Связать идеи", ""),
    ("techniques", "Техники", ""),
    ("goals", "Цели и категории", ""),
    ("refresh", "Обновить", "F5"),
    ("search", "Глобальный поиск", "Ctrl+K"),
    ("trash", "Корзина", ""),
    ("minimap", "Показать / скрыть миникарту", ""),
    ("settings", "Настройки", "Ctrl+,"),
]


class QuickInputDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Новая идея")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setModal(True)
        remember_size(self, "quick", 520, 280, 380, 220)

        self._created_id = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Заголовок:"))
        self.title_edit = QLineEdit()
        layout.addWidget(self.title_edit)

        layout.addWidget(QLabel("Описание (необязательно):"))
        self.desc_edit = QTextEdit()
        self.desc_edit.setMinimumHeight(70)
        layout.addWidget(self.desc_edit, 1)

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
        remember_size(self, "search", 620, 440, 380, 260)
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
        smart = app_settings().value("smart_search", True, type=bool)
        for idea in list_ideas(text.strip(), smart)[:200]:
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


class MiniMapTitleBar(QWidget):
    """Compact dock title bar with an explicit restore-to-docked action."""
    def __init__(self, dock, parent=None):
        super().__init__(parent)
        self.dock = dock
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 4, 6, 4)
        row.setSpacing(6)
        self.label = QLabel("Обзор пространства")
        self.label.setStyleSheet("font-weight: 600; background: transparent; border: 0;")
        row.addWidget(self.label, 1)
        self.restore_button = QToolButton()
        self.restore_button.setText("Вернуть")
        self.restore_button.setToolTip("Вернуть миникарту в исходное место")
        self.restore_button.clicked.connect(self.restore_docked)
        row.addWidget(self.restore_button)
        self.close_button = QToolButton()
        self.close_button.setText("×")
        self.close_button.setToolTip("Скрыть миникарту")
        self.close_button.clicked.connect(self.dock.hide)
        row.addWidget(self.close_button)
        self.dock.topLevelChanged.connect(self._update_state)
        self._update_state(self.dock.isFloating())

    def _update_state(self, floating):
        self.restore_button.setVisible(bool(floating))
        self.label.setText("Обзор пространства" + (" · отдельное окно" if floating else ""))

    def mouseDoubleClickEvent(self, event):
        if self.dock.isFloating():
            self.restore_docked()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def restore_docked(self):
        self.dock.setFloating(False)
        self.dock.main_window.addDockWidget(Qt.RightDockWidgetArea, self.dock)
        self.dock.show()


class MainWindow(QMainWindow):
    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.settings = app_settings()
        self.history = HistoryManager()
        purge_expired_ideas(int(self.settings.value("trash_days", 30)))
        self.setWindowTitle("SYNAPSE")
        self.resize(1200, 760)

        self._build_toolbar()
        self._build_central()
        self.selection_label = QLabel("Выбрано: 0")
        self.statusBar().addPermanentWidget(self.selection_label)
        self._build_tray()
        self._setup_hotkey()
        self._setup_minimap()
        self._build_toolbar_right()
        self._apply_saved_settings()
        try:
            self.app.styleHints().colorSchemeChanged.connect(self._on_system_theme_changed)
        except AttributeError:
            pass
        self.refresh_all()
        self._update_history_actions()
        self.tabs.setCurrentIndex(int(self.settings.value("start_tab", 0)))
        QTimer.singleShot(150, self._restore_workspace_view)
        QTimer.singleShot(1200, self._show_idea_of_day)
        self._reminder_timer = QTimer(self)
        self._reminder_timer.timeout.connect(self._check_idea_reminders)
        self._reminder_timer.start(6 * 60 * 60 * 1000)
        QTimer.singleShot(2500, self._check_idea_reminders)

    # ---------- UI ----------

    def _build_toolbar(self):
        tb = AdaptiveBar()
        self.setMenuWidget(tb)
        self.shortcut_actions = {}

        self.undo_action = QAction("← Отменить", self)
        self.undo_action.triggered.connect(self.action_undo)
        tb.add_command(self.undo_action)
        self.redo_action = QAction("Вернуть →", self)
        self.redo_action.triggered.connect(self.action_redo)
        tb.add_command(self.redo_action)
        a_history = QAction("История", self)
        a_history.triggered.connect(self.action_history)
        tb.add_command(a_history)
        tb.add_separator_entry()

        a_new = QAction("Новая идея", self)
        a_new.triggered.connect(self.action_new_idea)
        tb.add_command(a_new)

        a_rnd = QAction("Случайная идея", self)
        a_rnd.triggered.connect(self.action_random_idea)
        tb.add_command(a_rnd)

        a_pair = QAction("Случайная пара", self)
        a_pair.triggered.connect(self.action_random_pair)
        tb.add_command(a_pair)

        tb.add_separator_entry()

        a_conn = QAction("Связать идеи", self)
        a_conn.triggered.connect(self.action_new_connection)
        tb.add_command(a_conn)

        a_tech = QAction("Техники", self)
        a_tech.triggered.connect(self.action_techniques)
        tb.add_command(a_tech)

        a_goals = QAction("Цели и категории", self)
        a_goals.triggered.connect(self.action_goals)
        tb.add_command(a_goals)

        tb.add_separator_entry()

        a_refresh = QAction("Обновить", self)
        a_refresh.triggered.connect(self.refresh_all)
        tb.add_command(a_refresh)

        a_search = QAction("Глобальный поиск", self)
        a_search.triggered.connect(self.action_global_search)
        tb.add_command(a_search)

        a_trash = QAction("Корзина", self)
        a_trash.triggered.connect(self.action_trash)
        tb.add_command(a_trash)

        self.main_toolbar = tb
        self.shortcut_actions.update({
            "undo": self.undo_action, "redo": self.redo_action, "history": a_history,
            "new": a_new, "random": a_rnd, "pair": a_pair, "connect": a_conn,
            "techniques": a_tech, "goals": a_goals, "refresh": a_refresh,
            "search": a_search, "trash": a_trash,
        })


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
        sc.position_history_requested.connect(self._record_workspace_history)
        sc.selectionChanged.connect(self._update_selection_count)
        sc.context_menu_requested.connect(self._request_context_menu)
        self.tabs.addTab(self.workspace_view, "Пространство")

        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.setCentralWidget(self.tabs)

    def _build_list_tab(self) -> QWidget:
        splitter = QSplitter(Qt.Horizontal)

        left = QFrame()
        left.setObjectName("panel")
        l_lay = QVBoxLayout(left)
        l_lay.setContentsMargins(14, 14, 10, 14)
        l_lay.setSpacing(12)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Поиск...")
        self.search_edit.textChanged.connect(self.refresh_ideas)
        l_lay.addWidget(self.search_edit)

        self.idea_list = QListWidget()
        self.idea_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.idea_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.idea_list.customContextMenuRequested.connect(self._on_list_context_menu)
        self.idea_list.currentItemChanged.connect(self._on_idea_selected)
        self.idea_list.itemSelectionChanged.connect(self._update_selection_count)
        l_lay.addWidget(self.idea_list, 1)

        self.counter_label = QLabel()
        l_lay.addWidget(self.counter_label)

        splitter.addWidget(left)

        right = QFrame()
        right.setObjectName("panel")
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(10, 14, 14, 14)
        r_lay.setSpacing(11)

        self.detail_title = QLabel()
        self.detail_title.setObjectName("detailTitle")
        self.detail_title.setWordWrap(True)
        r_lay.addWidget(self.detail_title)

        self.detail_date = QLabel()
        self.detail_date.setStyleSheet("color: palette(mid); background: transparent;")
        r_lay.addWidget(self.detail_date)

        self.detail_status = QLabel()
        self.detail_status.setStyleSheet("color: palette(highlight); background: transparent; padding: 0;")
        r_lay.addWidget(self.detail_status)

        self.detail_desc = QTextEdit()
        self.detail_desc.setReadOnly(True)

        # описание и «связи» разделены ползунком: высоту можно менять мышью
        lower = QWidget()
        lower_lay = QVBoxLayout(lower)
        lower_lay.setContentsMargins(0, 6, 0, 0)
        lower_lay.setSpacing(8)
        self.detail_meta = QLabel()
        self.detail_meta.setWordWrap(True)
        self.detail_meta.setStyleSheet("color: palette(text); padding: 2px 0; background: transparent; border: 0;")
        lower_lay.addWidget(self.detail_meta)
        lower_lay.addWidget(QLabel("Связи:"))
        self.detail_conns = QTextEdit()
        self.detail_conns.setReadOnly(True)
        self.detail_conns.setMinimumHeight(50)
        lower_lay.addWidget(self.detail_conns, 1)

        self.detail_splitter = QSplitter(Qt.Vertical)
        self.detail_splitter.setChildrenCollapsible(False)
        self.detail_splitter.addWidget(self.detail_desc)
        self.detail_splitter.addWidget(lower)
        self.detail_splitter.setStretchFactor(0, 3)
        self.detail_splitter.setStretchFactor(1, 2)
        r_lay.addWidget(self.detail_splitter, 1)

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
        splitter.setChildrenCollapsible(False)
        self.main_splitter = splitter
        for name, widget in (("splitter_main", splitter), ("splitter_detail", self.detail_splitter)):
            state = self.settings.value(name)
            if state:
                widget.restoreState(state)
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
        a_settings = menu.addAction("Настройки")
        a_settings.triggered.connect(self._open_settings_from_tray)
        menu.addSeparator()
        a_quit = menu.addAction("Выход")
        a_quit.triggered.connect(self._quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _setup_hotkey(self):
        self.hotkeys = HotkeyManager(self.app)
        self.hotkeys.triggered.connect(self._show_quick_input_from_hotkey)
        self.hotkeys.search_triggered.connect(self._show_global_search_from_hotkey)
        self._register_configured_hotkey()

    @staticmethod
    def _parse_global_hotkey(text, default):
        text = str(text or default).replace(" ", "")
        parts = text.lower().split("+")
        modifiers = 0x4000  # MOD_NOREPEAT
        modifier_map = {"ctrl": 0x0002, "control": 0x0002,
                        "shift": 0x0004, "alt": 0x0001, "win": 0x0008}
        vk_map = {f"f{i}": 0x6F + i for i in range(1, 13)}
        vk = None
        for part in parts:
            if part in modifier_map:
                modifiers |= modifier_map[part]
            elif len(part) == 1 and part.isalnum():
                vk = ord(part.upper())
            elif part in vk_map:
                vk = vk_map[part]
            else:
                return None, None
        if vk is None or modifiers == 0x4000:
            return None, None
        return vk, modifiers

    def _register_configured_hotkey(self):
        quick_text = self.settings.value("hotkey", "Ctrl+Shift+I")
        search_text = self.settings.value("search_hotkey", "Ctrl+K")
        self.hotkeys.unregister()
        for text, default, hotkey_id, label in (
            (quick_text, "Ctrl+Shift+I", HotkeyManager.QUICK_INPUT_ID, "быстрого ввода"),
            (search_text, "Ctrl+K", HotkeyManager.SEARCH_ID, "глобального поиска"),
        ):
            if text is None or not str(text).strip():
                continue   # сочетание отключено
            vk, modifiers = self._parse_global_hotkey(text, default)
            if vk is None:
                self.tray.showMessage("SYNAPSE", f"Некорректное сочетание для {label}: {text}")
                continue
            if not self.hotkeys.register(vk=vk, modifiers=modifiers, hotkey_id=hotkey_id):
                self.tray.showMessage("SYNAPSE", f"Не удалось зарегистрировать хоткей {text}. Возможно, он занят другим приложением.")

    def _show_quick_input_from_hotkey(self):
        self._show_from_tray()
        QTimer.singleShot(0, self.action_new_idea)

    def _show_global_search_from_hotkey(self):
        self._show_from_tray()
        QTimer.singleShot(0, self.action_global_search)


    def _setup_minimap(self):
        self.minimap_dock = QDockWidget("Обзор пространства", self)
        self.minimap_dock.main_window = self
        self.minimap_dock.setFeatures(
            QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable
        )
        self.minimap = MiniMapView(self.workspace_view, self.minimap_dock)
        self.minimap_dock.setWidget(self.minimap)
        self.minimap_dock.setTitleBarWidget(MiniMapTitleBar(self.minimap_dock, self.minimap_dock))
        self.minimap_dock.setAllowedAreas(Qt.RightDockWidgetArea | Qt.BottomDockWidgetArea)
        self.addDockWidget(Qt.RightDockWidgetArea, self.minimap_dock)
        self.minimap_dock.setMinimumWidth(190)
        self.minimap_dock.setMinimumHeight(150)
        self.minimap_toggle_action = self.minimap_dock.toggleViewAction()
        self.minimap_toggle_action.setText("Показывать миникарту")
        self.workspace_view.horizontalScrollBar().valueChanged.connect(self._update_minimap)
        self.workspace_view.verticalScrollBar().valueChanged.connect(self._update_minimap)
        self.workspace_view.viewport().installEventFilter(self)


    def _theme_fg(self) -> str:
        """Цвет текста текущей темы (для значков); не зависит от того, применена ли палитра окну."""
        theme = self.settings.value("theme", "system")
        palette = self.settings.value("palette", "lavender")
        dark = resolved_theme(self.app, theme) == "dark"
        return theme_colors(palette, dark)["fg"]

    def _build_toolbar_right(self):
        """«Ещё ▾» стоит сразу после команд (в нём же «Вид»). Справа — значки
        «Сохранение» (экспорт/импорт) и «Настройки»."""
        tb = self.main_toolbar
        tb.finish_left(lambda: [self.minimap_toggle_action])

        self.export_action = QAction("Экспорт данных…", self)
        self.export_action.triggered.connect(self.action_export_data)
        self.import_action = QAction("Импорт данных…", self)
        self.import_action.triggered.connect(self.action_import_data)
        self.settings_action = QAction("Настройки", self)
        self.settings_action.triggered.connect(self.action_settings)
        self.shortcut_actions["settings"] = self.settings_action
        self.shortcut_actions["minimap"] = self.minimap_toggle_action
        for action in tb.commands() + [self.export_action, self.import_action,
                                       self.settings_action, self.minimap_toggle_action]:
            self.addAction(action)   # горячие клавиши работают, даже если кнопка скрыта

        color = self._theme_fg()
        # значок задаём самому QAction: у кнопки с defaultAction собственный значок затирается
        self.settings_action.setIcon(gear_icon(color))
        self.save_button = HoverDropdownButton(
            "Сохранение: экспорт и импорт", lambda: [self.export_action, self.import_action],
            icon=save_icon(color))
        self.settings_button = QToolButton()
        self.settings_button.setObjectName("dropdownButton")
        self.settings_button.setDefaultAction(self.settings_action)
        self.settings_button.setIconSize(QSize(20, 20))
        self.settings_button.setToolButtonStyle(Qt.ToolButtonIconOnly)
        tb.add_right(self.save_button)
        tb.add_right(self.settings_button)
        self._apply_shortcuts()
        tb.schedule_reflow()

    def _apply_shortcuts(self):
        for key, _label, default in SHORTCUT_DEFS:
            action = self.shortcut_actions.get(key)
            if action is None:
                continue
            text = self.settings.value(f"shortcut_{key}", default)
            action.setShortcut(QKeySequence(text or ""))
        self._update_history_actions()
        if hasattr(self, "settings_action"):
            sc = self.settings_action.shortcut().toString()
            self.settings_action.setToolTip(f"Настройки ({sc})" if sc else "Настройки")

    def _refresh_toolbar_icons(self):
        if not hasattr(self, "save_button"):
            return
        color = self._theme_fg()
        self.save_button.setIcon(save_icon(color))
        self.settings_action.setIcon(gear_icon(color))

    def _update_minimap(self, *args):
        if hasattr(self, "minimap"):
            self.minimap.fit_overview()

    def eventFilter(self, obj, event):
        if hasattr(self, "workspace_view") and obj is self.workspace_view.viewport():
            if event.type() == QEvent.Resize:
                self._update_minimap()
            elif event.type() == QEvent.Paint and hasattr(self, "minimap"):
                self.minimap.viewport().update()
        return super().eventFilter(obj, event)

    def _apply_saved_settings(self):
        theme = self.settings.value("theme", "system")
        font_size = int(self.settings.value("font_size", 10))
        palette = self.settings.value("palette", "lavender")
        actual_dark = resolved_theme(self.app, theme) == "dark"
        apply_theme(self.app, theme, font_size, palette,
                    self.settings.value("list_density", "normal"))
        set_workspace_controls(
            wheel_zoom=self.settings.value("wheel_zoom", False, type=bool),
            empty_drag_pan=self.settings.value("empty_drag_pan", False, type=bool),
            zoom_step=int(self.settings.value("zoom_step", 15)),
            invert_zoom=self.settings.value("invert_zoom", False, type=bool),
            autoscroll=int(self.settings.value("autoscroll", 26)),
        )
        set_workspace_options(
            show_grid=self.settings.value("show_grid", True, type=bool),
            snap=self.settings.value("snap_grid", False, type=bool),
            show_description=self.settings.value("card_description", True, type=bool),
            show_conn_count=self.settings.value("card_connections", True, type=bool),
            tooltip=self.settings.value("hover_tooltip", True, type=bool),
        )
        c = theme_colors(palette, actual_dark)
        colors = {"canvas": c["canvas"], "card": c["surface"], "border": c["border"],
                  "text": c["fg"], "muted": c["muted"]}
        accent = c["accent"]
        set_workspace_theme(actual_dark, font_size / 10.0, accent, colors)
        if hasattr(self, "workspace_view"):
            self.workspace_view.workspace_scene.rebuild()
        self._repolish_toolbar()
        self._refresh_toolbar_icons()

    def _repolish_toolbar(self):
        """После смены темы заставляем панель заново применить стиль и пересчитать, что помещается."""
        tb = getattr(self, "main_toolbar", None)
        if tb is None:
            return
        for widget in [tb] + tb.findChildren(QToolButton):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()
        tb.updateGeometry()
        QTimer.singleShot(0, tb.reflow)
        QTimer.singleShot(150, tb.reflow)

    def _on_system_theme_changed(self, *_args):
        if self.settings.value("theme", "system") == "system":
            self._apply_saved_settings()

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
        if hasattr(self, "main_splitter"):
            self.settings.setValue("splitter_main", self.main_splitter.saveState())
            self.settings.setValue("splitter_detail", self.detail_splitter.saveState())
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
        dlg = SettingsDialog(self.settings, db_module.DB_PATH, self, shortcuts=SHORTCUT_DEFS)
        if dlg.exec() != QDialog.Accepted:
            return
        values = dlg.values()
        hotkey = values["hotkey"]
        search_hotkey = values["search_hotkey"]
        if hotkey and search_hotkey and hotkey.replace(" ", "").lower() == search_hotkey.replace(" ", "").lower():
            QMessageBox.warning(self, "Настройки", "Хоткеи быстрого ввода и поиска должны различаться.")
            return
        for text in (hotkey, search_hotkey):
            if text and self._parse_global_hotkey(text, text)[0] is None:
                QMessageBox.warning(self, "Настройки", f"Сочетание «{text}» не подходит. Нужны Ctrl, Alt или Shift и буква, цифра или F1–F12.")
                return
        duplicates = dlg.duplicate_shortcuts()
        if duplicates:
            QMessageBox.warning(self, "Настройки",
                                "Одно сочетание назначено на несколько действий:\n\n" + "\n".join(duplicates))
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
        for key, text in dlg.shortcut_values().items():
            self.settings.setValue(f"shortcut_{key}", text)
        self._apply_saved_settings()
        self._apply_shortcuts()
        self._register_configured_hotkey()
        self.refresh_all()

    def _show_idea_of_day(self):
        if not self.settings.value("idea_of_day", True, type=bool):
            return
        idea = random_idea(self._trash_in_random())
        if idea and self.tray.isVisible():
            self.tray.showMessage("Идея дня", idea.title, QSystemTrayIcon.Information, 9000)

    def _check_idea_reminders(self):
        if not self.settings.value("reminders_enabled", True, type=bool):
            return
        days = int(self.settings.value("reminder_days", 7))
        cutoff = datetime.now() - timedelta(days=days)
        ideas = list(Idea.select().where(
            Idea.deleted_at.is_null(True) &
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

    def _open_settings_from_tray(self):
        self._show_from_tray()
        QTimer.singleShot(0, self.action_settings)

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
        if not self.settings.value("close_to_tray", True, type=bool):
            e.accept()
            self._quit()
            return
        e.ignore()
        self.hide()
        self.tray.showMessage(
            "SYNAPSE",
            "Приложение свёрнуто в трей.\nCtrl+Shift+I — быстрый ввод идеи; Ctrl+K — глобальный поиск."
        )

    # ---------- вкладки ----------

    def _on_tab_changed(self, index):
        if self.tabs.widget(index) is self.workspace_view:
            self.refresh_workspace()
        self._update_selection_count()

    # ---------- действия ----------

    def action_new_idea(self):
        before = snapshot()
        dlg = QuickInputDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self.history.push("Создание идеи", before)
            self.refresh_all()
            self._update_history_actions()
            if dlg.created_id():
                self._select_idea_by_id(dlg.created_id())

    def _confirm_delete(self) -> bool:
        return self.settings.value("confirm_delete", True, type=bool)

    def _trash_in_random(self) -> bool:
        return self.settings.value("trash_in_random", False, type=bool)

    def action_random_idea(self):
        idea = random_idea(self._trash_in_random())
        if not idea:
            QMessageBox.information(self, "Пусто", "Нет идей для выбора")
            return
        self.tabs.setCurrentIndex(0)
        self._select_idea_by_id(idea.id)

    def action_random_pair(self):
        pair = random_pair(self._trash_in_random())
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
            before = snapshot()
            try:
                create_connection(dlg.idea_a, dlg.idea_b, dlg.description, dlg.relation_type)
            except ValueError as e:
                QMessageBox.warning(self, "Ошибка", str(e))
                return
            self.history.push("Создание связи", before)
            self._update_history_actions()
            self.refresh_all()

    def action_techniques(self):
        dlg = TechniquesDialog(self)
        dlg.exec()
        self.refresh_all()

    def action_goals(self):
        before = snapshot()
        dlg = GoalsDialog(self)
        dlg.exec()
        self.history.push("Изменение целей и категорий", before)
        self._update_history_actions()
        self.refresh_all()

    def action_edit_idea(self):
        idea = self._current_idea()
        if not idea:
            return
        self._open_idea_by_id(idea.id)

    def action_delete_idea(self):
        if len(self._selected_ideas()) > 1:
            self.bulk_delete_selected()
            return
        idea = self._current_idea()
        if not idea:
            return
        self._delete_idea_by_id(idea.id)

    def _open_idea_by_id(self, idea_id: int):
        idea = Idea.get_or_none(Idea.id == idea_id)
        if not idea:
            return
        mark_idea_touched(idea)
        before = snapshot()
        dlg = IdeaEditDialog(idea, self)
        if dlg.exec() == QDialog.Accepted:
            self.history.push("Изменение идеи", before)
            self._update_history_actions()
            self.refresh_all()
            self._select_idea_by_id(idea.id)

    def _delete_idea_by_id(self, idea_id: int):
        idea = Idea.get_or_none(Idea.id == idea_id)
        if not idea:
            return
        if not self._confirm_delete() or QMessageBox.question(
            self, "Удалить", f"Переместить идею «{idea.title}» в корзину?"
        ) == QMessageBox.Yes:
            before = snapshot()
            delete_idea(idea)
            self.history.push("Перемещение идеи в корзину", before)
            self._update_history_actions()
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
            before = snapshot()
            try:
                create_connection(dlg.idea_a, dlg.idea_b, dlg.description, dlg.relation_type)
            except ValueError as e:
                QMessageBox.warning(self, "Ошибка", str(e))
                return
            self.history.push("Создание связи", before)
            self._update_history_actions()
            self.refresh_all()

    def _edit_connection_by_id(self, conn_id: int):
        conn = Connection.get_or_none(Connection.id == conn_id)
        if not conn:
            return
        types = ["вдохновляет", "противоречит", "объединяется с", "развитие", "Связь"]
        relation_type, ok = QInputDialog.getItem(self, "Тип связи", "Выберите тип:", types, max(0, types.index(conn.relation_type) if conn.relation_type in types else 0), False)
        if not ok:
            return
        text, ok = QInputDialog.getText(self, "Связь", "Комментарий (пусто — удалить связь):", text=conn.description)
        if not ok:
            return
        text = (text or "").strip()
        before = snapshot()
        if not text:
            if QMessageBox.question(self, "Удалить связь?", "Удалить эту связь?") == QMessageBox.Yes:
                conn.delete_instance()
                self.history.push("Удаление связи", before)
                self._update_history_actions()
                self.refresh_all()
            return
        if len(text) > 200:
            QMessageBox.warning(self, "Ошибка", "Максимум 200 символов")
            return
        conn.description = text
        conn.relation_type = relation_type
        conn.save()
        self.history.push("Изменение связи", before)
        self._update_history_actions()
        self.refresh_all()

    def _change_idea_color(self, idea_id: int):
        idea = Idea.get_or_none(Idea.id == idea_id)
        if not idea:
            return
        initial = QColor(idea.accent_color or "#8b7bb8")
        color = QColorDialog.getColor(initial, self, "Цвет карточки")
        if not color.isValid():
            return
        before = snapshot()
        try:
            update_idea_color(idea, color.name())
            self.history.push("Изменение цвета идеи", before)
            self._update_history_actions()
            self.refresh_workspace()
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось изменить цвет: {exc}")

    def _record_workspace_history(self, before, after):
        self.history.push("Перемещение карточки", before, after)
        self._update_history_actions()

    def _update_history_actions(self):
        if hasattr(self, "undo_action"):
            can_undo, can_redo = self.history.can_undo(), self.history.can_redo()
            self.undo_action.setEnabled(can_undo)
            self.redo_action.setEnabled(can_redo)
            undo_label = self.history.entries[self.history.cursor - 1][0] if can_undo else None
            redo_label = self.history.entries[self.history.cursor][0] if can_redo else None
            def keys(action):
                text = action.shortcut().toString()
                return f" ({text})" if text else ""
            self.undo_action.setToolTip(f"Отменить последнее действие: {undo_label}{keys(self.undo_action)}"
                                        if undo_label else "Нечего отменять")
            self.redo_action.setToolTip(f"Вернуть отменённое действие: {redo_label}{keys(self.redo_action)}"
                                        if redo_label else "Нечего возвращать")

    def action_undo(self):
        label = self.history.undo()
        if label:
            self.refresh_all()
            self._update_history_actions()
            self.statusBar().showMessage(f"Отменено: {label}", 3000)

    def action_redo(self):
        label = self.history.redo()
        if label:
            self.refresh_all()
            self._update_history_actions()
            self.statusBar().showMessage(f"Возвращено: {label}", 3000)

    def action_history(self):
        if not self.history.entries:
            QMessageBox.information(self, "История", "В этой сессии пока нет изменений.")
            return
        lines = []
        for index, (label, _before, _after) in enumerate(reversed(self.history.entries)):
            marker = "✓" if len(self.history.entries) - index <= self.history.cursor else "·"
            lines.append(f"{marker}  {label}")
        QMessageBox.information(self, "История действий", "Последние действия (✓ — применено):\n\n" + "\n".join(lines))

    @staticmethod
    def _plural_ideas(n: int) -> str:
        if n % 10 == 1 and n % 100 != 11:
            return f"{n} идею"
        if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
            return f"{n} идеи"
        return f"{n} идей"

    def _selected_ideas(self):
        """Выделенные идеи в активной вкладке: в пространстве — карточки, в списке — строки."""
        if self.tabs.currentWidget() is self.workspace_view:
            ids = self.workspace_view.workspace_scene.selected_idea_ids()
        else:
            ids = {item.data(Qt.UserRole) for item in self.idea_list.selectedItems()}
        return [idea for idea_id in sorted(ids)
                if (idea := Idea.get_or_none((Idea.id == idea_id) & Idea.deleted_at.is_null(True)))]

    def _update_selection_count(self, *_args):
        if not hasattr(self, "selection_label") or not hasattr(self, "idea_list"):
            return
        count = len(self._selected_ideas())
        self.selection_label.setText(f"Выбрано: {count}")

    # ---------- контекстное меню (ПКМ) ----------

    def _on_list_context_menu(self, pos):
        item = self.idea_list.itemAt(pos)
        if item is not None and not item.isSelected():
            # ПКМ по невыделенной строке — работаем только с ней
            self.idea_list.clearSelection()
            self.idea_list.setCurrentItem(item)
        elif item is None and not self.idea_list.selectedItems():
            return
        self._exec_context_menu(self.idea_list.viewport().mapToGlobal(pos))

    def _request_context_menu(self, global_pos):
        # Откладываем: действия меню перестраивают сцену, нельзя делать это
        # внутри обработчика события самой карточки.
        QTimer.singleShot(0, lambda: self._exec_context_menu(global_pos))

    def _exec_context_menu(self, global_pos):
        ideas = self._selected_ideas()
        if not ideas:
            return
        menu = QMenu(self)
        if len(ideas) == 1:
            idea_id = ideas[0].id
            menu.addAction("Редактировать", lambda checked=False, i=idea_id: self._open_idea_by_id(i))
            menu.addAction("Связать с…", lambda checked=False, i=idea_id: self._connect_from_idea(i))
            menu.addAction("Цвет…", lambda checked=False, i=idea_id: self._change_idea_color(i))
            menu.addSeparator()
            menu.addAction("Изменить категорию…", self.bulk_set_category)
            menu.addAction("Привязать к цели…", self.bulk_add_goal)
            menu.addSeparator()
            menu.addAction("Удалить", lambda checked=False, i=idea_id: self._delete_idea_by_id(i))
        else:
            header = menu.addAction(f"Выбрано идей: {len(ideas)}")
            header.setEnabled(False)
            menu.addSeparator()
            menu.addAction("Изменить категорию…", self.bulk_set_category)
            menu.addAction("Привязать к цели…", self.bulk_add_goal)
            menu.addAction("Создать кластер из выбранных…", self.bulk_create_cluster)
            menu.addAction("Изменить цвет…", self.bulk_set_color)
            menu.addSeparator()
            menu.addAction(f"Удалить выбранные ({len(ideas)})", self.bulk_delete_selected)
        menu.exec(global_pos)

    def _bulk_history_start(self):
        ideas = self._selected_ideas()
        if not ideas:
            QMessageBox.information(
                self, "Массовые действия",
                "Сначала выделите идеи: в списке — Ctrl/Shift+клик, в пространстве — рамкой или Ctrl+клик.")
            return None
        return ideas, snapshot()

    def bulk_delete_selected(self):
        prepared = self._bulk_history_start()
        if not prepared:
            return
        ideas, before = prepared
        if self._confirm_delete():
            answer = QMessageBox.question(self, "Удалить идеи", f"Переместить в корзину {self._plural_ideas(len(ideas))}?", QMessageBox.Yes | QMessageBox.No)
        else:
            answer = QMessageBox.Yes
        if answer != QMessageBox.Yes:
            return
        for idea in ideas:
            delete_idea(idea)
        self.history.push(f"Удаление {len(ideas)} идей", before, snapshot())
        self._update_history_actions()
        self.refresh_all()

    def bulk_set_category(self):
        prepared = self._bulk_history_start()
        if not prepared:
            return
        ideas, before = prepared
        categories = list_categories()
        if not categories:
            QMessageBox.information(self, "Категории", "Сначала создайте категорию в разделе «Цели и категории».")
            return
        labels = [c.name for c in categories]
        choice, ok = QInputDialog.getItem(self, "Массовая категория", "Назначить категорию всем выделенным идеям:", labels, 0, False)
        if not ok:
            return
        category = next(c for c in categories if c.name == choice)
        for idea in ideas:
            set_categories_for_idea(idea, [category])
        self.history.push(f"Категория для {len(ideas)} идей", before, snapshot())
        self._update_history_actions()
        self.refresh_all()

    def bulk_add_goal(self):
        prepared = self._bulk_history_start()
        if not prepared:
            return
        ideas, before = prepared
        goals = list_goals()
        if not goals:
            QMessageBox.information(self, "Цели", "Сначала создайте цель в разделе «Цели и категории».")
            return
        choice, ok = QInputDialog.getItem(self, "Массовая привязка", "Добавить цель выделенным идеям:", [g.name for g in goals], 0, False)
        if not ok:
            return
        goal = next(g for g in goals if g.name == choice)
        for idea in ideas:
            existing = get_goals_for_idea(idea)
            if all(g.id != goal.id for g in existing):
                set_goals_for_idea(idea, existing + [goal])
        self.history.push(f"Цель для {len(ideas)} идей", before, snapshot())
        self._update_history_actions()
        self.refresh_all()

    def bulk_set_color(self):
        prepared = self._bulk_history_start()
        if not prepared:
            return
        ideas, before = prepared
        color = QColorDialog.getColor(QColor(ideas[0].accent_color or "#8b7bb8"), self, "Цвет выбранных карточек")
        if not color.isValid():
            return
        for idea in ideas:
            update_idea_color(idea, color.name())
        self.history.push(f"Цвет для {len(ideas)} идей", before, snapshot())
        self._update_history_actions()
        self.refresh_all()

    def bulk_create_cluster(self):
        prepared = self._bulk_history_start()
        if not prepared:
            return
        ideas, before = prepared
        name, ok = QInputDialog.getText(self, "Новый кластер", f"Название группы из {len(ideas)} идей:")
        if not ok or not name.strip():
            return
        color = QColorDialog.getColor(QColor("#8b78b7"), self, "Цвет рамки кластера")
        if not color.isValid():
            return
        try:
            cluster = create_cluster(name.strip(), color.name())
        except Exception as exc:
            QMessageBox.warning(self, "Не удалось создать кластер", str(exc))
            return
        for idea in ideas:
            set_clusters_for_idea(idea, get_clusters_for_idea(idea) + [cluster])
        self.history.push(f"Кластер «{cluster.name}» из {len(ideas)} идей", before, snapshot())
        self._update_history_actions()
        self.refresh_all()

    def action_trash(self):
        dlg = TrashDialog(self)
        dlg.exec()
        self.refresh_all()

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
        result = search_ideas_detailed(search, self.settings.value("smart_search", True, type=bool))
        ideas = result.ideas

        current = self._current_idea()
        current_id = current.id if current else None
        selected_ids = {it.data(Qt.UserRole) for it in self.idea_list.selectedItems()}

        self.idea_list.blockSignals(True)
        self.idea_list.clear()
        for idea in ideas:
            it = QListWidgetItem(f"{idea.title}   ·   {getattr(idea, 'status', 'В работе')}")
            it.setData(Qt.UserRole, idea.id)
            self.idea_list.addItem(it)
            if idea.id in selected_ids:
                it.setSelected(True)
        if current_id is not None:
            for i in range(self.idea_list.count()):
                it = self.idea_list.item(i)
                if it.data(Qt.UserRole) == current_id:
                    self.idea_list.selectionModel().setCurrentIndex(
                        self.idea_list.indexFromItem(it), QItemSelectionModel.NoUpdate)
                    break
        self.idea_list.blockSignals(False)

        counter = f"Идей: {len(ideas)}  |  Связей: {total_connections()}"
        if result.note:
            counter += f"  |  {result.note}"
        self.counter_label.setText(counter)

        if not self.idea_list.selectedItems() and self.idea_list.count():
            self.idea_list.setCurrentRow(0)
        elif self.idea_list.count() == 0:
            self._clear_detail()
        self._on_idea_selected(None, None)
        self._update_selection_count()

    def refresh_workspace(self):
        self.workspace_view.workspace_scene.rebuild()
        if hasattr(self, "minimap"):
            self.minimap.fit_overview()
        self._update_selection_count()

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
        clusters = get_clusters_for_idea(idea)
        parts = []
        if goals:
            parts.append("Цели: " + ", ".join(g.name for g in goals))
        if cats:
            parts.append("Категории: " + ", ".join(c.name for c in cats))
        if clusters:
            parts.append("Кластеры: " + ", ".join(c.name for c in clusters))
        self.detail_status.setText("Статус: " + getattr(idea, "status", "В работе"))
        self.detail_meta.setText("\n".join(parts) or "Без привязок")

        conns = connections_for_idea(idea)
        lines = []
        for c in conns:
            other = other_idea(c, idea)
            suffix = f" — {c.description}" if c.description else ""
            lines.append(f"↔ {other.title}: {c.relation_type}{suffix}")
        self.detail_conns.setPlainText("\n".join(lines) or "Связей нет")

    def _clear_detail(self):
        self.detail_title.setText("")
        self.detail_date.setText("")
        self.detail_status.setText("")
        self.detail_desc.setPlainText("")
        self.detail_meta.setText("")
        self.detail_conns.setPlainText("")