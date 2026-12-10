from ui.widgets import remember_size
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit, QPushButton,
    QComboBox, QMessageBox, QDialogButtonBox, QInputDialog
)

from core.services import TECHNIQUES, create_idea


class TechniquesDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Техники генерации")
        remember_size(self, "techniques", 760, 620, 480, 380)

        self._current_technique = None
        self._step_index = 0
        self._answers: list[str] = []

        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("Техника:"))
        self.combo = QComboBox()
        for t in TECHNIQUES.values():
            self.combo.addItem(t.name, t.key)
        self.combo.currentIndexChanged.connect(self._on_technique_changed)
        top.addWidget(self.combo)
        top.addStretch()
        layout.addLayout(top)

        self.desc_label = QLabel()
        self.desc_label.setWordWrap(True)
        layout.addWidget(self.desc_label)

        self.step_label = QLabel()
        self.step_label.setObjectName("stepTitle")
        layout.addWidget(self.step_label)

        self.prompt_label = QLabel()
        self.prompt_label.setWordWrap(True)
        layout.addWidget(self.prompt_label)

        self.answer_edit = QTextEdit()
        self.answer_edit.setPlaceholderText("Запишите свои мысли…")
        layout.addWidget(self.answer_edit, 1)

        nav = QHBoxLayout()
        self.back_btn = QPushButton("Назад")
        self.back_btn.clicked.connect(self._back)
        nav.addWidget(self.back_btn)
        self.next_btn = QPushButton("Далее")
        self.next_btn.clicked.connect(self._next)
        nav.addWidget(self.next_btn)
        nav.addStretch()
        self.save_btn = QPushButton("Сохранить как идею")
        self.save_btn.clicked.connect(self._save_as_idea)
        nav.addWidget(self.save_btn)
        layout.addLayout(nav)

        close_bb = QDialogButtonBox(QDialogButtonBox.Close)
        close_bb.rejected.connect(self.reject)
        layout.addWidget(close_bb)

        self._on_technique_changed(0)

    def _on_technique_changed(self, idx):
        key = self.combo.currentData()
        if not key:
            return
        self._current_technique = TECHNIQUES[key]
        self._step_index = 0
        self._answers = []
        self.desc_label.setText(self._current_technique.description)
        self._render_step()

    def _render_step(self):
        steps = self._current_technique.steps
        step = steps[self._step_index]
        self.step_label.setText(
            f"Шаг {self._step_index + 1} из {len(steps)}: {step.title}"
        )
        self.prompt_label.setText(step.prompt)
        self.answer_edit.setPlainText(
            self._answers[self._step_index]
            if self._step_index < len(self._answers) else ""
        )
        self.back_btn.setEnabled(self._step_index > 0)
        self.next_btn.setText(
            "Далее" if self._step_index < len(steps) - 1 else "Завершить"
        )

    def _back(self):
        if self._step_index == 0:
            return
        self._store_answer()
        self._step_index -= 1
        self._render_step()

    def _next(self):
        self._store_answer()
        if self._step_index < len(self._current_technique.steps) - 1:
            self._step_index += 1
            self._render_step()
        else:
            QMessageBox.information(
                self, "Готово",
                "Все шаги пройдены. Можно сохранить результат как идею."
            )

    def _store_answer(self):
        val = self.answer_edit.toPlainText().strip()
        while len(self._answers) <= self._step_index:
            self._answers.append("")
        self._answers[self._step_index] = val

    def _save_as_idea(self):
        self._store_answer()
        non_empty = [a for a in self._answers if a]
        if not non_empty:
            QMessageBox.warning(self, "Пусто", "Заполните хотя бы один шаг")
            return
        default_title = f"{self._current_technique.name}: результат"
        title, ok = QInputDialog.getText(
            self, "Сохранить как идею", "Заголовок:", text=default_title
        )
        if not ok or not title.strip():
            return
        description = "\n\n".join(
            f"[{self._current_technique.steps[i].title}]\n{a}"
            for i, a in enumerate(self._answers) if a
        )
        try:
            idea = create_idea(title.strip(), description)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", str(exc))
            return
        QMessageBox.information(self, "Сохранено", f"Идея «{idea.title}» сохранена.")
