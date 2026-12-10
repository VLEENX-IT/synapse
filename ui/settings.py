import tempfile
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QPointF
from PySide6.QtGui import QFont, QFontDatabase, QPalette, QColor, QPixmap, QPainter, QPolygonF, QPen
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QComboBox, QSpinBox, QLineEdit,
    QCheckBox, QPushButton, QHBoxLayout, QFileDialog, QDialogButtonBox,
    QLabel, QTabWidget, QWidget, QScrollArea, QFrame,
)

from ui.widgets import HotkeyEdit, remember_size


def app_settings():
    return QSettings("SYNAPSE", "SYNAPSE")


def system_prefers_dark(app) -> bool:
    """Return the OS color preference, with a palette-based fallback."""
    try:
        scheme = app.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return True
        if scheme == Qt.ColorScheme.Light:
            return False
    except (AttributeError, TypeError):
        pass
    return app.palette().color(QPalette.ColorRole.Window).lightness() < 128


def resolved_theme(app, theme: str) -> str:
    if theme == "system":
        return "dark" if system_prefers_dark(app) else "light"
    return "dark" if theme == "dark" else "light"


PALETTES = {
    "white": {"label": "Белый", "accent": "#3f6fd8", "soft": "#e8eefb", "dark_soft": "#2f3a52", "light_bg": "#ffffff", "light_panel": "#f4f5f7", "light_surface": "#ffffff", "light_border": "#d0d5dd", "light_text": "#1c1f24", "light_muted": "#6b7280", "dark_bg": "#1c1d20", "dark_panel": "#25272b", "dark_surface": "#2c2e33", "dark_border": "#464a52", "dark_text": "#f2f3f5", "dark_muted": "#b4b8bf", "canvas_light": "#ffffff", "canvas_dark": "#17181b"},
    "lavender": {"label": "Лавандовый", "accent": "#8b78b7", "soft": "#eee9f5", "dark_soft": "#40364e", "light_bg": "#f7f5fa", "light_panel": "#f0edf5", "light_surface": "#ffffff", "light_border": "#e4deeb", "light_text": "#292532", "light_muted": "#777181", "dark_bg": "#211e27", "dark_panel": "#292531", "dark_surface": "#302b39", "dark_border": "#40394a", "dark_text": "#f0edf4", "dark_muted": "#b6afc0", "canvas_light": "#f5f2f8", "canvas_dark": "#1d1a23"},
    "graphite": {"label": "Графитовый", "accent": "#707781", "soft": "#e9ebed", "dark_soft": "#41464c", "light_bg": "#f4f5f6", "light_panel": "#eceef0", "light_surface": "#ffffff", "light_border": "#dfe2e5", "light_text": "#24272b", "light_muted": "#737980", "dark_bg": "#202225", "dark_panel": "#292c30", "dark_surface": "#303439", "dark_border": "#42474d", "dark_text": "#f0f1f2", "dark_muted": "#b5bac0", "canvas_light": "#f0f1f2", "canvas_dark": "#1b1d20"},
    "mint": {"label": "Мятный", "accent": "#4f9b88", "soft": "#e4f1ed", "dark_soft": "#294b42", "light_bg": "#f2f8f5", "light_panel": "#eaf3ef", "light_surface": "#ffffff", "light_border": "#dcebe4", "light_text": "#23312c", "light_muted": "#71817a", "dark_bg": "#1e2824", "dark_panel": "#26332e", "dark_surface": "#2d3b35", "dark_border": "#3d5148", "dark_text": "#edf4f0", "dark_muted": "#aebfb6", "canvas_light": "#edf5f1", "canvas_dark": "#1a231f"},
    "rose": {"label": "Розовый", "accent": "#c27f9a", "soft": "#f6e9ef", "dark_soft": "#4a303d", "light_bg": "#fbf4f7", "light_panel": "#f5eaf0", "light_surface": "#ffffff", "light_border": "#eedde5", "light_text": "#35262d", "light_muted": "#89747e", "dark_bg": "#2a2227", "dark_panel": "#342a31", "dark_surface": "#3d3039", "dark_border": "#51404b", "dark_text": "#f5edf1", "dark_muted": "#c3adb8", "canvas_light": "#f8eff3", "canvas_dark": "#241d22"},
    "terracotta": {"label": "Терракотовый", "accent": "#bd795e", "soft": "#f5eae4", "dark_soft": "#4b352c", "light_bg": "#faf5f1", "light_panel": "#f3ebe5", "light_surface": "#ffffff", "light_border": "#ebded5", "light_text": "#342923", "light_muted": "#89776d", "dark_bg": "#2b241f", "dark_panel": "#352b25", "dark_surface": "#40332b", "dark_border": "#57463b", "dark_text": "#f5eee9", "dark_muted": "#c4b3a8", "canvas_light": "#f7f0ea", "canvas_dark": "#241e1a"},
}


def _mix(a: str, b: str, t: float) -> str:
    ca, cb = QColor(a), QColor(b)
    return QColor(
        round(ca.red() + (cb.red() - ca.red()) * t),
        round(ca.green() + (cb.green() - ca.green()) * t),
        round(ca.blue() + (cb.blue() - ca.blue()) * t),
    ).name()


def theme_colors(palette: str, dark: bool) -> dict:
    """Единый набор цветов для QSS и рабочего пространства.

    "border" — заметная граница (смесь фона и текста), чтобы рамки
    полей, списков и карточек были видны на любой палитре.
    """
    p = PALETTES.get(palette, PALETTES["lavender"])
    side = "dark_" if dark else "light_"
    bg, fg = p[side + "bg"], p[side + "text"]
    return {
        "bg": bg,
        "panel": p[side + "panel"],
        "surface": p[side + "surface"],
        "fg": fg,
        "muted": p[side + "muted"],
        "accent": p["accent"],
        "soft": p["soft"],
        "hover": p["dark_soft"] if dark else p["soft"],
        "border": _mix(bg, fg, 0.34 if dark else 0.26),
        "border_soft": p[side + "border"],
        "canvas": p["canvas_dark" if dark else "canvas_light"],
    }


def _arrow_icons(color: str) -> dict:
    """Рисует стрелки для выпадающих списков и счётчиков (в QSS они пропадают)."""
    try:
        folder = Path(tempfile.gettempdir()) / "synapse_theme"
        folder.mkdir(parents=True, exist_ok=True)
        icons = {}
        shapes = {
            "down": [(2, 4), (10, 4), (6, 9)],
            "up": [(2, 8), (10, 8), (6, 3)],
        }
        for name, points in shapes.items():
            pixmap = QPixmap(12, 12)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(color))
            painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
            painter.end()
            path = folder / f"arrow_{name}_{color.lstrip('#')}.png"
            pixmap.save(str(path))
            icons[name] = path.as_posix()
        return icons
    except Exception:
        return {}


def _check_icon() -> str:
    """Белая галочка для отмеченных чекбоксов (рисуется поверх цвета темы)."""
    try:
        folder = Path(tempfile.gettempdir()) / "synapse_theme"
        folder.mkdir(parents=True, exist_ok=True)
        pixmap = QPixmap(16, 16)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor("#ffffff"), 2.2)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.drawPolyline(QPolygonF([QPointF(3.5, 8.5), QPointF(6.8, 11.8), QPointF(12.5, 4.8)]))
        painter.end()
        path = folder / "check_white.png"
        pixmap.save(str(path))
        return path.as_posix()
    except Exception:
        return ""


_last_qss = {"value": None}


DENSITY = {"compact": (5, 6), "normal": (9, 10), "roomy": (14, 12)}


def apply_theme(app, theme="system", font_size=10, palette="lavender", density="normal"):
    dark = resolved_theme(app, theme) == "dark"
    c = theme_colors(palette, dark)
    font_size = int(font_size)
    item_pad_v, item_pad_h = DENSITY.get(density, DENSITY["normal"])
    bg, panel, surface = c["bg"], c["panel"], c["surface"]
    border, fg, muted = c["border"], c["fg"], c["muted"]
    accent, soft, hover, canvas = c["accent"], c["soft"], c["hover"], c["canvas"]

    families = set(QFontDatabase.families())
    preferred = next((name for name in ("Inter", "Segoe UI Variable", "Segoe UI", "Aptos") if name in families), "Segoe UI")
    app.setFont(QFont(preferred, int(font_size)))
    app_palette = app.palette()
    app_palette.setColor(QPalette.ColorRole.Window, QColor(bg))
    app_palette.setColor(QPalette.ColorRole.Base, QColor(surface))
    app_palette.setColor(QPalette.ColorRole.AlternateBase, QColor(panel))
    app_palette.setColor(QPalette.ColorRole.Button, QColor(surface))
    app_palette.setColor(QPalette.ColorRole.Text, QColor(fg))
    app_palette.setColor(QPalette.ColorRole.WindowText, QColor(fg))
    app_palette.setColor(QPalette.ColorRole.ButtonText, QColor(fg))
    app_palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(surface))
    app_palette.setColor(QPalette.ColorRole.ToolTipText, QColor(fg))
    app_palette.setColor(QPalette.ColorRole.Highlight, QColor(accent))
    app_palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    app_palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(muted))
    app_palette.setColor(QPalette.ColorRole.Mid, QColor(muted))
    app.setPalette(app_palette)

    check = _check_icon()
    check_qss = f'image: url("{check}");' if check else ""
    arrows = _arrow_icons(fg)
    arrow_qss = ""
    if arrows:
        arrow_qss = f"""
        QComboBox::drop-down {{ border: 0; width: 26px; background: transparent; }}
        QComboBox::down-arrow {{ image: url("{arrows['down']}"); width: 12px; height: 12px; }}
        QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{ width: 20px; border: 0; background: transparent; }}
        QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{arrows['up']}"); width: 10px; height: 10px; }}
        QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{arrows['down']}"); width: 10px; height: 10px; }}
        """

    # Порядок правил важен: общие — выше, частные — ниже. Раньше правило
    # «QAbstractScrollArea { border: 0; background }» стояло после правил для
    # списков и полей и стирало у них рамку и фон.
    qss = f"""
        QWidget {{ background: {bg}; color: {fg}; font-family: '{preferred}', 'Segoe UI', sans-serif; font-size: {font_size}pt; }}
        QMainWindow, QDialog, QStackedWidget {{ background: {bg}; }}
        QScrollArea {{ background: {bg}; border: 0; }}
        QLabel {{ background: transparent; }}
        QLabel#detailTitle {{ font-size: {font_size + 3}pt; font-weight: 700; }}
        QLabel#stepTitle {{ font-size: {font_size + 4}pt; font-weight: 700; }}
        QLabel#hint {{ color: {muted}; }}
        QLabel#sectionTitle {{ font-weight: 700; padding-top: 6px; }}
        QFrame[frameShape="4"], QFrame[frameShape="5"] {{ color: {border}; }}
        QFrame#panel {{ background: {panel}; border: 1px solid {border}; border-radius: 12px; }}
        QToolTip {{ background: {surface}; color: {fg}; border: 1px solid {border}; padding: 4px 6px; }}

        QToolBar {{ background: {panel}; border: 0; border-bottom: 1px solid {border}; spacing: 6px; padding: 8px 10px; }}
        QToolBar::separator {{ background: {border}; width: 1px; margin: 4px 6px; }}
        QToolButton {{ background: transparent; color: {fg}; border: 1px solid transparent; border-radius: 8px; padding: 7px 10px; }}
        QToolButton:hover {{ background: {hover}; border-color: {border}; }}
        QToolButton:pressed {{ background: {soft}; }}
        QToolButton:disabled {{ color: {muted}; }}

        QLineEdit, QTextEdit, QPlainTextEdit, QListWidget, QListView, QTreeWidget, QTableWidget, QComboBox, QSpinBox, QDoubleSpinBox {{
            background: {surface}; color: {fg}; border: 1px solid {border}; border-radius: 9px; padding: 8px;
            selection-background-color: {accent}; selection-color: #ffffff;
        }}
        QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border: 1px solid {accent}; }}
        QTextEdit, QPlainTextEdit {{ padding: 10px; }}
        QListWidget, QListView, QTreeWidget, QTableWidget {{ alternate-background-color: {panel}; padding: 6px; }}
        QListWidget::item, QListView::item, QTreeWidget::item {{ padding: {item_pad_v}px {item_pad_h}px; border-radius: 7px; margin: 1px 0; }}
        QListWidget::item:hover, QListView::item:hover, QTreeWidget::item:hover {{ background: {hover}; }}
        QListWidget::item:selected, QListView::item:selected, QTreeWidget::item:selected {{ background: {accent}; color: #ffffff; }}
        QComboBox QAbstractItemView {{ background: {surface}; color: {fg}; border: 1px solid {border}; selection-background-color: {accent}; selection-color: #ffffff; padding: 4px; }}
        {arrow_qss}

        QGraphicsView {{ background: {canvas}; border: 1px solid {border}; border-radius: 0; padding: 0; }}

        QCheckBox, QRadioButton {{ background: transparent; spacing: 8px; }}
        QCheckBox::indicator, QRadioButton::indicator, QListView::indicator, QListWidget::indicator {{ width: 16px; height: 16px; border: 1px solid {border}; border-radius: 4px; background: {surface}; }}
        QRadioButton::indicator {{ border-radius: 9px; }}
        QCheckBox::indicator:checked, QRadioButton::indicator:checked, QListView::indicator:checked, QListWidget::indicator:checked {{ background: {accent}; border-color: {accent}; {check_qss} }}

        QPushButton {{ background: {surface}; color: {fg}; border: 1px solid {border}; border-radius: 9px; padding: 8px 13px; }}
        QPushButton:hover {{ background: {hover}; border-color: {accent}; }}
        QPushButton:pressed {{ background: {soft}; }}
        QPushButton:default {{ border-color: {accent}; }}
        QPushButton:disabled {{ color: {muted}; background: {bg}; }}

        QFrame#topbar {{ background: {panel}; border: 0; border-bottom: 1px solid {border}; }}
        QFrame#barSep {{ background: {border}; border: 0; }}
        QToolButton#dropdownButton {{ background: transparent; color: {fg}; border: 1px solid transparent; border-radius: 8px; padding: 7px 11px; }}
        QToolButton#dropdownButton:hover {{ background: {hover}; border-color: {border}; }}
        QToolButton#dropdownButton[open="true"] {{ background: {accent}; color: #ffffff; border-color: {accent}; }}
        QFrame#dropdown {{ background: {surface}; border: 1px solid {border}; border-radius: 8px; }}
        QPushButton#dropItem {{ background: transparent; color: {fg}; border: 0; border-radius: 5px; padding: 9px 26px 9px 14px; text-align: left; min-width: 190px; }}
        QPushButton#dropItem:hover {{ background: {accent}; color: #ffffff; }}
        QPushButton#dropItem:disabled {{ color: {muted}; background: transparent; }}
        QFrame#dropSep {{ background: {border}; border: 0; max-height: 1px; margin: 3px 6px; }}
        QFrame#section {{ background: {panel}; border: 1px solid {border}; border-radius: 10px; }}
        QToolButton#sectionToggle {{ background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 4px 8px; font-weight: 700; }}
        QToolButton#sectionToggle:hover {{ background: {hover}; border-color: {border}; }}
        QFrame#grip {{ background: transparent; border: 0; }}

        QMenuBar {{ background: {panel}; color: {fg}; border-bottom: 1px solid {border}; }}
        QMenuBar::item {{ padding: 7px 10px; background: transparent; }}
        QMenuBar::item:selected {{ background: {hover}; }}
        QMenu {{ background: {surface}; color: {fg}; border: 1px solid {border}; padding: 4px; }}
        QMenu::item {{ padding: 7px 26px; border-radius: 5px; background: transparent; }}
        QMenu::item:selected {{ background: {accent}; color: #ffffff; }}
        QMenu::item:disabled {{ color: {muted}; background: transparent; }}
        QMenu::separator {{ height: 1px; background: {border}; margin: 4px 8px; }}

        QTabWidget::pane {{ background: {bg}; border: 1px solid {border}; border-radius: 10px; top: -1px; }}
        QTabBar::tab {{ background: {panel}; color: {muted}; padding: 9px 16px; border: 1px solid {border}; border-bottom: 0; border-top-left-radius: 8px; border-top-right-radius: 8px; margin-right: 3px; }}
        QTabBar::tab:selected {{ background: {surface}; color: {accent}; border-top: 2px solid {accent}; }}
        QTabBar::tab:hover:!selected {{ background: {hover}; }}
        QHeaderView::section {{ background: {panel}; color: {fg}; border: 0; border-bottom: 1px solid {border}; padding: 7px; }}
        QGroupBox {{ background: {panel}; border: 1px solid {border}; border-radius: 10px; margin-top: 12px; padding: 12px; }}
        QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 5px; color: {muted}; }}
        QSplitter::handle {{ background: transparent; }}

        QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
        QScrollBar::handle:vertical {{ background: {border}; border-radius: 5px; min-height: 28px; }}
        QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
        QScrollBar::handle:horizontal {{ background: {border}; border-radius: 5px; min-width: 28px; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

        QDockWidget {{ color: {fg}; border: 1px solid {border}; }}
        QStatusBar {{ background: {panel}; color: {muted}; border-top: 1px solid {border}; }}
    """
    if _last_qss["value"] != qss:
        _last_qss["value"] = qss
        app.setStyleSheet(qss)


class SettingsDialog(QDialog):
    def __init__(self, settings, current_db_path, parent=None, shortcuts=None):
        super().__init__(parent)
        self.setWindowTitle("Настройки SYNAPSE")
        remember_size(self, "settings", 700, 640, 520, 420)
        self.settings = settings
        self._shortcut_defs = list(shortcuts or [])
        self.shortcut_edits = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        tabs = QTabWidget()
        layout.addWidget(tabs, 1)

        def page(title):
            widget = QWidget()
            form = QFormLayout(widget)
            form.setContentsMargins(18, 18, 18, 18)
            form.setVerticalSpacing(13)
            form.setHorizontalSpacing(18)
            form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
            tabs.addTab(widget, title)
            return form

        def flag(key, text, default):
            box = QCheckBox(text)
            box.setChecked(settings.value(key, default, type=bool))
            return box

        # ---------- Вид ----------
        view = page("Вид")
        self.theme = QComboBox()
        self.theme.addItem("Как в Windows", "system")
        self.theme.addItem("Светлая", "light")
        self.theme.addItem("Тёмная", "dark")
        self.theme.setCurrentIndex(max(0, self.theme.findData(settings.value("theme", "system"))))
        view.addRow("Тема:", self.theme)

        self.palette = QComboBox()
        for key, item in PALETTES.items():
            self.palette.addItem(item["label"], key)
        self.palette.setCurrentIndex(max(0, self.palette.findData(settings.value("palette", "lavender"))))
        view.addRow("Цветовой стиль:", self.palette)

        self.font_size = QSpinBox()
        self.font_size.setRange(8, 24)
        self.font_size.setValue(int(settings.value("font_size", 10)))
        view.addRow("Размер шрифта:", self.font_size)

        self.density = QComboBox()
        self.density.addItem("Компактный", "compact")
        self.density.addItem("Обычный", "normal")
        self.density.addItem("Просторный", "roomy")
        self.density.setCurrentIndex(max(0, self.density.findData(settings.value("list_density", "normal"))))
        view.addRow("Плотность списка:", self.density)

        self.show_grid = flag("show_grid", "Точечная сетка на поле", True)
        view.addRow("Пространство:", self.show_grid)
        self.snap_grid = flag("snap_grid", "Привязывать карточки к сетке при перетаскивании", False)
        view.addRow("", self.snap_grid)
        self.card_description = flag("card_description", "Показывать описание на карточках", True)
        view.addRow("", self.card_description)
        self.card_connections = flag("card_connections", "Показывать число связей на карточках", True)
        view.addRow("", self.card_connections)
        self.hover_tooltip = flag("hover_tooltip", "Полный текст идеи при наведении", True)
        view.addRow("", self.hover_tooltip)

        self.start_tab = QComboBox()
        self.start_tab.addItem("Список", 0)
        self.start_tab.addItem("Пространство", 1)
        self.start_tab.setCurrentIndex(max(0, self.start_tab.findData(int(settings.value("start_tab", 0)))))
        view.addRow("Открывать при запуске:", self.start_tab)

        # ---------- Общие ----------
        general = page("Общие")
        self.smart_search = flag("smart_search", "Исправлять опечатки и раскладку (ghbdtn → привет)", True)
        general.addRow("Поиск:", self.smart_search)
        self.confirm_delete = flag("confirm_delete", "Спрашивать подтверждение перед удалением идей", True)
        general.addRow("Удаление:", self.confirm_delete)

        self.trash_days = QSpinBox()
        self.trash_days.setRange(1, 365)
        self.trash_days.setValue(int(settings.value("trash_days", 30)))
        general.addRow("Хранить в корзине (дней):", self.trash_days)
        self.trash_in_random = flag(
            "trash_in_random", "Идеи из корзины участвуют в случайном выборе и «Идее дня»", False)
        general.addRow("", self.trash_in_random)

        self.close_to_tray = flag("close_to_tray", "Закрытие окна сворачивает SYNAPSE в трей", True)
        general.addRow("Окно:", self.close_to_tray)

        self.reminders = flag("reminders_enabled", "Напоминать о давно не открывавшихся идеях", True)
        general.addRow("Напоминания:", self.reminders)
        self.reminder_days = QSpinBox()
        self.reminder_days.setRange(1, 365)
        self.reminder_days.setValue(int(settings.value("reminder_days", 7)))
        general.addRow("Через сколько дней:", self.reminder_days)
        self.idea_of_day = flag("idea_of_day", "Показывать случайную идею при запуске", True)
        general.addRow("Идея дня:", self.idea_of_day)

        db_row = QHBoxLayout()
        self.db_path = QLineEdit(str(current_db_path))
        db_browse = QPushButton("Обзор…")
        db_browse.clicked.connect(self._browse_db)
        db_row.addWidget(self.db_path, 1)
        db_row.addWidget(db_browse)
        general.addRow("Файл базы данных:", db_row)

        # ---------- Управление ----------
        ctrl = page("Управление")
        self.wheel_mode = QComboBox()
        self.wheel_mode.addItem("Колесо прокручивает, Ctrl+колесо — масштаб", False)
        self.wheel_mode.addItem("Колесо — масштаб, Ctrl+колесо прокручивает", True)
        self.wheel_mode.setCurrentIndex(1 if settings.value("wheel_zoom", False, type=bool) else 0)
        ctrl.addRow("Колёсико мыши:", self.wheel_mode)

        self.empty_drag = QComboBox()
        self.empty_drag.addItem("Рамка выделения (двигать поле — зажатое колёсико)", False)
        self.empty_drag.addItem("Двигать поле (рамка выделения — с зажатым Shift)", True)
        self.empty_drag.setCurrentIndex(1 if settings.value("empty_drag_pan", False, type=bool) else 0)
        ctrl.addRow("ЛКМ по пустому месту:", self.empty_drag)

        self.zoom_step = QSpinBox()
        self.zoom_step.setRange(5, 60)
        self.zoom_step.setSuffix(" %")
        self.zoom_step.setValue(int(settings.value("zoom_step", 15)))
        ctrl.addRow("Шаг масштаба:", self.zoom_step)

        self.invert_zoom = flag("invert_zoom", "Инвертировать направление масштабирования", False)
        ctrl.addRow("", self.invert_zoom)

        self.autoscroll = QComboBox()
        self.autoscroll.addItem("Медленная", 14)
        self.autoscroll.addItem("Обычная", 26)
        self.autoscroll.addItem("Быстрая", 42)
        self.autoscroll.setCurrentIndex(max(0, self.autoscroll.findData(int(settings.value("autoscroll", 26)))))
        ctrl.addRow("Автопрокрутка у края\nпри перетаскивании:", self.autoscroll)

        note = QLabel("Правая кнопка мыши открывает меню действий для выделенных идей. "
                      "Ctrl+0 — масштаб 100%, Ctrl+F — показать всё.")
        note.setObjectName("hint")
        note.setWordWrap(True)
        ctrl.addRow(note)

        # ---------- Горячие клавиши ----------
        keys_tab = QWidget()
        keys_layout = QVBoxLayout(keys_tab)
        keys_layout.setContentsMargins(0, 0, 0, 0)
        tabs.addTab(keys_tab, "Горячие клавиши")
        keys_scroll = QScrollArea()
        keys_scroll.setWidgetResizable(True)
        keys_scroll.setFrameShape(QFrame.NoFrame)
        keys_layout.addWidget(keys_scroll)
        keys_body = QWidget()
        keys = QFormLayout(keys_body)
        keys.setContentsMargins(18, 18, 18, 18)
        keys.setVerticalSpacing(11)
        keys_scroll.setWidget(keys_body)

        title = QLabel("Глобальные (работают, даже когда SYNAPSE свёрнут в трей)")
        title.setObjectName("sectionTitle")
        keys.addRow(title)
        self.hotkey = HotkeyEdit(settings.value("hotkey", "Ctrl+Shift+I") or "")
        keys.addRow("Быстрый ввод идеи:", self._hotkey_row(self.hotkey, "Ctrl+Shift+I"))
        self.search_hotkey = HotkeyEdit(settings.value("search_hotkey", "Ctrl+K") or "")
        keys.addRow("Глобальный поиск:", self._hotkey_row(self.search_hotkey, "Ctrl+K"))

        if self._shortcut_defs:
            title2 = QLabel("Внутри приложения")
            title2.setObjectName("sectionTitle")
            keys.addRow(title2)
            for key, label, default in self._shortcut_defs:
                current = settings.value(f"shortcut_{key}", default)
                edit = HotkeyEdit(current if current is not None else "", local=True)
                self.shortcut_edits[key] = (edit, default)
                keys.addRow(label + ":", self._hotkey_row(edit, default))

        hint = QLabel("Щёлкните по полю и нажмите нужное сочетание — вписывать текст не нужно, "
                      "раскладка не важна. Backspace или Delete очищают поле (сочетание отключается), "
                      "Esc отменяет запись.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        keys.addRow(hint)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def shortcut_values(self) -> dict:
        return {key: edit.text().strip() for key, (edit, _default) in self.shortcut_edits.items()}

    def duplicate_shortcuts(self):
        """Сочетания, назначенные сразу на несколько действий."""
        seen, dup = {}, set()
        labels = {k: label for k, label, _d in self._shortcut_defs}
        for key, text in self.shortcut_values().items():
            if not text:
                continue
            norm = text.lower().replace(" ", "")
            if norm in seen:
                dup.add(f"{text}: «{labels[seen[norm]]}» и «{labels[key]}»")
            else:
                seen[norm] = key
        return sorted(dup)

    @staticmethod
    def _hotkey_row(edit, default):
        row = QHBoxLayout()
        row.addWidget(edit, 1)
        reset = QPushButton("По умолчанию")
        reset.clicked.connect(lambda: edit.setText(default))
        row.addWidget(reset)
        return row

    def _browse_db(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Выбрать файл базы SYNAPSE", self.db_path.text(),
            "SQLite (*.db *.sqlite *.sqlite3);;Все файлы (*)"
        )
        if path:
            if not Path(path).suffix:
                path += ".db"
            self.db_path.setText(path)

    def values(self):
        return {
            "theme": self.theme.currentData(),
            "font_size": self.font_size.value(),
            "palette": self.palette.currentData(),
            "list_density": self.density.currentData(),
            "show_grid": self.show_grid.isChecked(),
            "snap_grid": self.snap_grid.isChecked(),
            "card_description": self.card_description.isChecked(),
            "card_connections": self.card_connections.isChecked(),
            "hover_tooltip": self.hover_tooltip.isChecked(),
            "start_tab": self.start_tab.currentData(),
            "smart_search": self.smart_search.isChecked(),
            "confirm_delete": self.confirm_delete.isChecked(),
            "trash_days": self.trash_days.value(),
            "trash_in_random": self.trash_in_random.isChecked(),
            "close_to_tray": self.close_to_tray.isChecked(),
            "db_path": self.db_path.text().strip(),
            "hotkey": self.hotkey.text().strip(),
            "search_hotkey": self.search_hotkey.text().strip(),
            "reminders_enabled": self.reminders.isChecked(),
            "reminder_days": self.reminder_days.value(),
            "idea_of_day": self.idea_of_day.isChecked(),
            "wheel_zoom": bool(self.wheel_mode.currentData()),
            "empty_drag_pan": bool(self.empty_drag.currentData()),
            "zoom_step": self.zoom_step.value(),
            "invert_zoom": self.invert_zoom.isChecked(),
            "autoscroll": self.autoscroll.currentData(),
        }
