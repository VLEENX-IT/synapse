from pathlib import Path
from PySide6.QtCore import QSettings
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QComboBox, QSpinBox, QLineEdit,
    QCheckBox, QPushButton, QHBoxLayout, QFileDialog, QDialogButtonBox,
    QLabel
)

def app_settings():
    return QSettings("SYNAPSE", "SYNAPSE")

def apply_theme(app, theme="light", font_size=10):
    app.setFont(QFont(app.font().family(), int(font_size)))
    if theme == "dark":
        app.setStyleSheet("""
            QWidget { background: #20242b; color: #e5e7eb; }
            QMainWindow, QDialog, QTabWidget::pane { background: #20242b; }
            QLineEdit, QTextEdit, QPlainTextEdit, QListWidget, QComboBox,
            QSpinBox, QDoubleSpinBox { background: #292f38; color: #e5e7eb;
                border: 1px solid #454d59; border-radius: 5px; padding: 5px; }
            QPushButton { background: #343b46; color: #f3f4f6;
                border: 1px solid #4b5563; border-radius: 5px; padding: 6px 10px; }
            QPushButton:hover { background: #414a57; }
            QToolBar, QMenuBar { background: #252a32; }
            QToolButton { background: transparent; color: #e5e7eb; padding: 5px; }
            QMenu { background: #292f38; color: #e5e7eb; }
            QMenu::item:selected { background: #3b82f6; }
            QHeaderView::section { background: #343b46; }
            QTabWidget::pane { border: 1px solid #454d59; background: #20242b; }
            QTabBar::tab { color: #e5e7eb; background: #343b46; padding: 8px 14px;
                border: 1px solid #454d59; }
            QTabBar::tab:selected { color: #ffffff; background: #4b5563; }
            QTabBar::tab:hover { background: #414a57; }
            QScrollBar:vertical, QScrollBar:horizontal { background: #252a32; }
        """)
    else:
        app.setStyleSheet("")

class SettingsDialog(QDialog):
    def __init__(self, settings, current_db_path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Настройки SYNAPSE")
        self.resize(540, 390)
        self.settings = settings
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.theme = QComboBox()
        self.theme.addItem("Светлая", "light")
        self.theme.addItem("Тёмная", "dark")
        self.theme.setCurrentIndex(1 if settings.value("theme", "light") == "dark" else 0)
        form.addRow("Тема:", self.theme)

        self.font_size = QSpinBox()
        self.font_size.setRange(8, 24)
        self.font_size.setValue(int(settings.value("font_size", 10)))
        form.addRow("Размер шрифта:", self.font_size)

        db_row = QHBoxLayout()
        self.db_path = QLineEdit(str(current_db_path))
        db_browse = QPushButton("Обзор…")
        db_browse.clicked.connect(self._browse_db)
        db_row.addWidget(self.db_path, 1)
        db_row.addWidget(db_browse)
        form.addRow("Файл базы данных:", db_row)

        self.hotkey = QLineEdit(settings.value("hotkey", "Ctrl+Shift+I"))
        self.hotkey.setPlaceholderText("Например Ctrl+Shift+I")
        form.addRow("Глобальный хоткей:", self.hotkey)

        self.reminders = QCheckBox("Напоминать о давно не открывавшихся идеях")
        self.reminders.setChecked(settings.value("reminders_enabled", True, type=bool))
        form.addRow("Напоминания:", self.reminders)

        self.reminder_days = QSpinBox()
        self.reminder_days.setRange(1, 365)
        self.reminder_days.setValue(int(settings.value("reminder_days", 7)))
        form.addRow("Через сколько дней:", self.reminder_days)

        self.idea_of_day = QCheckBox("Показывать случайную идею при запуске")
        self.idea_of_day.setChecked(settings.value("idea_of_day", True, type=bool))
        form.addRow("Идея дня:", self.idea_of_day)

        layout.addLayout(form)
        layout.addWidget(QLabel("Путь к базе можно изменить, выбрав существующую базу или новый файл."))
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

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
            "db_path": self.db_path.text().strip(),
            "hotkey": self.hotkey.text().strip(),
            "reminders_enabled": self.reminders.isChecked(),
            "reminder_days": self.reminder_days.value(),
            "idea_of_day": self.idea_of_day.isChecked(),
        }
