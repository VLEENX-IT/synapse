"""Небольшие переиспользуемые виджеты интерфейса.

- HoverDropdownButton — кнопка со списком действий: открывается при наведении,
  по клику «закрепляется» и закрывается только по выбору пункта, клику мимо
  или повторному клику по кнопке.
- AdaptiveToolBar — панель, у которой не поместившиеся кнопки уходят в видимое
  меню «Ещё ▾» (вместо еле заметной стрелки Qt).
- ResizableSection — блок с заголовком, сворачиванием и ручкой изменения высоты.
"""
from PySide6.QtCore import Qt, QEvent, QPoint, QPointF, QRect, QSettings, QSize, QTimer, Signal
from PySide6.QtGui import QAction, QCursor, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLineEdit, QPushButton, QSizePolicy,
    QToolButton, QToolTip, QVBoxLayout, QWidget,
)


# ---------------------------------------------------------------------------
# Выпадающий список по наведению / клику
# ---------------------------------------------------------------------------

class _DropdownPopup(QFrame):
    """Окно со списком пунктов. Не забирает фокус и не «захватывает» мышь,
    поэтому закрытием полностью управляет кнопка."""

    def __init__(self):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint)
        self.setObjectName("dropdown")
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(5, 5, 5, 5)
        self._layout.setSpacing(1)

    def fill(self, actions, on_triggered) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        for action in actions:
            if action.isSeparator():
                line = QFrame()
                line.setObjectName("dropSep")
                line.setFixedHeight(1)
                self._layout.addWidget(line)
                continue
            if not action.isVisible():
                continue
            mark = ""
            if action.isCheckable():
                mark = "✓  " if action.isChecked() else "      "
            button = QPushButton(mark + action.text().replace("&", ""))
            button.setObjectName("dropItem")
            button.setFlat(True)
            button.setFocusPolicy(Qt.NoFocus)
            button.setCursor(Qt.PointingHandCursor)
            button.setEnabled(action.isEnabled())
            if action.toolTip():
                button.setToolTip(action.toolTip())
            button.clicked.connect(lambda checked=False, a=action: on_triggered(a))
            self._layout.addWidget(button)


class HoverDropdownButton(QToolButton):
    def __init__(self, text: str, provider, parent=None, icon=None):
        super().__init__(parent)
        self.setObjectName("dropdownButton")
        if icon is not None:
            # компактная кнопка-иконка; название — в подсказке
            self.setIcon(icon)
            self.setIconSize(QSize(20, 20))
            self.setToolButtonStyle(Qt.ToolButtonIconOnly)
            self.setToolTip(text)
        else:
            self.setText(f"{text}  ▾")
            self.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.setCursor(Qt.PointingHandCursor)
        self._provider = provider
        self._popup = _DropdownPopup()
        self._pinned = False
        self._watch = QTimer(self)
        self._watch.setInterval(100)
        self._outside_ticks = 0
        self._watch.timeout.connect(self._check_hover)
        self.clicked.connect(self._on_clicked)

    # --- состояние ---

    def is_open(self) -> bool:
        return self._popup.isVisible()

    def _set_open_property(self, value: bool) -> None:
        self.setProperty("open", value)
        self.style().unpolish(self)
        self.style().polish(self)

    def _global_rect(self) -> QRect:
        return QRect(self.mapToGlobal(QPoint(0, 0)), self.size())

    def _cursor_inside(self) -> bool:
        pos = QCursor.pos()
        margin = 6
        return (self._global_rect().adjusted(-margin, -margin, margin, margin).contains(pos)
                or self._popup.geometry().adjusted(-margin, -margin, margin, margin).contains(pos))

    # --- открытие / закрытие ---

    def _open(self, pinned: bool) -> None:
        actions = list(self._provider() or [])
        if not actions:
            return
        self._popup.fill(actions, self._on_action)
        self._popup.setMinimumWidth(self.width())
        self._popup.adjustSize()
        size = self._popup.sizeHint()
        screen = self.screen().availableGeometry() if self.screen() else QRect(0, 0, 4000, 3000)
        below = self.mapToGlobal(QPoint(0, self.height() - 1))
        x = max(screen.left(), min(below.x(), screen.right() - size.width()))
        y = below.y()
        if y + size.height() > screen.bottom():
            y = max(screen.top(), self.mapToGlobal(QPoint(0, 0)).y() - size.height())
        self._popup.move(x, y)
        self._popup.show()
        self._popup.raise_()
        self._pinned = pinned
        self._outside_ticks = 0
        self._watch.start()
        QApplication.instance().installEventFilter(self)
        self._set_open_property(True)

    def _close(self) -> None:
        if self._popup.isVisible():
            self._popup.hide()
        self._watch.stop()
        self._pinned = False
        QApplication.instance().removeEventFilter(self)
        self._set_open_property(False)

    def _on_clicked(self) -> None:
        if self.is_open():
            if self._pinned:
                self._close()          # повторный клик по кнопке — закрыть
            else:
                self._pinned = True    # клик при открытии по наведению — закрепить
        else:
            self._open(pinned=True)

    def _on_action(self, action: QAction) -> None:
        self._close()
        QTimer.singleShot(0, action.trigger)

    def _check_hover(self) -> None:
        if not self.is_open():
            self._watch.stop()
            return
        if self._pinned or self._cursor_inside():
            self._outside_ticks = 0
            return
        self._outside_ticks += 1
        if self._outside_ticks >= 3:        # ~0,3 с вне кнопки и списка — закрыть
            self._close()

    # --- события ---

    def enterEvent(self, event):
        super().enterEvent(event)
        if not self.is_open() and self.isEnabled():
            self._open(pinned=False)

    def hideEvent(self, event):
        self._close()
        super().hideEvent(event)

    def eventFilter(self, obj, event):
        if self.is_open():
            kind = event.type()
            if kind == QEvent.MouseButtonPress and hasattr(event, "globalPosition"):
                point = event.globalPosition().toPoint()
                inside = self._global_rect().contains(point) or self._popup.geometry().contains(point)
                if not inside:
                    self._close()      # клик мимо
            elif kind in (QEvent.ApplicationDeactivate, QEvent.WindowDeactivate):
                self._close()
        return False


# ---------------------------------------------------------------------------
# Панель с собственным меню «Ещё ▾»
# ---------------------------------------------------------------------------

class AdaptiveBar(QFrame):
    """Верхняя панель. Это обычный виджет (а не QToolBar), поэтому у неё нет
    встроенной стрелки «»» и правые значки никогда не пропадают.

    Слева — команды; не поместившиеся уходят в «Ещё ▾», которая стоит сразу
    за последней видимой командой. Справа — значки (всегда на месте).
    """
    GAP = 6

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("topbar")
        self._entries = []        # {"sep", "widget", "action"}
        self._right = []
        self._overflow = None
        self._extra_provider = None
        self._hidden_actions = []
        self._pending = False
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(10, 6, 10, 6)
        self._layout.setSpacing(self.GAP)
        self._stretch_index = None

    # --- наполнение ---

    def add_command(self, action: QAction) -> None:
        button = QToolButton()
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self._layout.addWidget(button)
        self._entries.append({"sep": False, "widget": button, "action": action})

    def add_separator_entry(self) -> None:
        line = QFrame()
        line.setObjectName("barSep")
        line.setFixedSize(1, 22)
        self._layout.addWidget(line)
        self._entries.append({"sep": True, "widget": line, "action": None})

    def commands(self):
        return [e["action"] for e in self._entries if e["action"] is not None]

    def finish_left(self, extra_provider=None) -> None:
        """«Ещё ▾»: не поместившиеся команды + дополнительные пункты."""
        self._extra_provider = extra_provider
        self._overflow = HoverDropdownButton("Ещё", self._overflow_actions)
        self._overflow.setToolTip("Остальные команды и «Вид»")
        self._layout.addWidget(self._overflow)
        self._layout.addStretch(1)

    def add_right(self, widget: QWidget) -> None:
        self._right.append(widget)
        self._layout.addWidget(widget)

    def _overflow_actions(self):
        actions = list(self._hidden_actions)
        extra = list(self._extra_provider() or []) if self._extra_provider else []
        if actions and extra:
            sep = QAction(self)
            sep.setSeparator(True)
            actions.append(sep)
        return actions + extra

    # --- раскладка ---

    def minimumSizeHint(self):
        # панель можно сжимать: лишнее уйдёт в «Ещё»
        return QSize(260, super().minimumSizeHint().height())

    def schedule_reflow(self) -> None:
        if self._pending:
            return
        self._pending = True
        QTimer.singleShot(0, self._run_reflow)

    def _run_reflow(self) -> None:
        self._pending = False
        self.reflow()

    @staticmethod
    def _width(widget) -> int:
        widget.ensurePolished()
        return widget.sizeHint().width()

    def reflow(self) -> None:
        if not self._entries or self._overflow is None:
            return
        gap = self.GAP
        margins = self._layout.contentsMargins()
        right_width = sum(self._width(w) + gap for w in self._right)
        overflow_width = self._width(self._overflow) + gap
        available = self.width() - margins.left() - margins.right() - right_width - overflow_width - 12

        def width_of(entry):
            return (1 if entry["sep"] else self._width(entry["widget"])) + gap

        visible = [True] * len(self._entries)
        if sum(width_of(e) for e in self._entries) > available:
            used, cut = 0, False
            for index, entry in enumerate(self._entries):
                if entry["sep"]:
                    used += width_of(entry)
                    continue
                w = width_of(entry)
                if not cut and used + w <= available:
                    used += w
                else:
                    cut = True
                    visible[index] = False

        for index, entry in enumerate(self._entries):
            if entry["sep"]:
                before = any(visible[i] and not self._entries[i]["sep"] for i in range(index))
                after = any(visible[i] and not self._entries[i]["sep"] for i in range(index + 1, len(self._entries)))
                visible[index] = before and after

        hidden = []
        for index, entry in enumerate(self._entries):
            if entry["sep"]:
                if hidden and not hidden[-1].isSeparator():
                    sep = QAction(self)
                    sep.setSeparator(True)
                    hidden.append(sep)
            elif not visible[index]:
                hidden.append(entry["action"])
        while hidden and hidden[-1].isSeparator():
            hidden.pop()

        for index, entry in enumerate(self._entries):
            entry["widget"].setVisible(visible[index])
        self._hidden_actions = hidden

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.schedule_reflow()

    def showEvent(self, event):
        super().showEvent(event)
        self.schedule_reflow()
        QTimer.singleShot(200, self.reflow)   # после применения стилей и шрифтов

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange, QEvent.PaletteChange, QEvent.ApplicationFontChange):
            self.schedule_reflow()


# ---------------------------------------------------------------------------
# Блок с изменяемой высотой
# ---------------------------------------------------------------------------

class _Grip(QFrame):
    def __init__(self, section):
        super().__init__(section)
        self._section = section
        self._start_y = 0
        self._start_h = 0
        self.setObjectName("grip")
        self.setFixedHeight(14)
        self.setCursor(Qt.SizeVerCursor)
        self.setToolTip("Потяните вверх или вниз, чтобы изменить высоту блока")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self.palette().mid())
        cx, cy = self.width() / 2, self.height() / 2
        for dx in (-12, 0, 12):
            painter.drawEllipse(QPointF(cx + dx, cy), 2.2, 2.2)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._start_y = event.globalPosition().y()
            self._start_h = self._section.height_value()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            delta = int(event.globalPosition().y() - self._start_y)
            self._section.set_content_height(self._start_h + delta)
            event.accept()


class ResizableSection(QFrame):
    heightChanged = Signal(int)
    collapsedChanged = Signal(bool)

    def __init__(self, title: str, content: QWidget, height: int = 120,
                 min_height: int = 48, header_widget: QWidget | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("section")
        self.content = content
        self._title = title
        self._min_height = min_height
        self._collapsed = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 2)
        layout.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(8)
        self.toggle = QToolButton()
        self.toggle.setObjectName("sectionToggle")
        self.toggle.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.toggle.setCursor(Qt.PointingHandCursor)
        self.toggle.setToolTip("Свернуть или развернуть блок")
        self.toggle.clicked.connect(lambda: self.set_collapsed(not self._collapsed))
        head.addWidget(self.toggle)
        head.addStretch(1)
        if header_widget is not None:
            head.addWidget(header_widget)
        layout.addLayout(head)

        layout.addWidget(content)
        self.grip = _Grip(self)
        layout.addWidget(self.grip)

        self.set_content_height(height)
        self._refresh_toggle()

    def _refresh_toggle(self) -> None:
        arrow = "▸" if self._collapsed else "▾"
        self.toggle.setText(f"{arrow}  {self._title}")

    def content_height(self) -> int:
        return self.content.height() if self.content.height() > 0 else self._height

    def set_content_height(self, height: int) -> None:
        self._height = max(self._min_height, min(3000, int(height)))
        self.content.setFixedHeight(self._height)
        self.heightChanged.emit(self._height)

    def height_value(self) -> int:
        return self._height

    def is_collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        self.content.setVisible(not self._collapsed)
        self.grip.setVisible(not self._collapsed)
        self._refresh_toggle()
        self.collapsedChanged.emit(self._collapsed)


# ---------------------------------------------------------------------------
# Поле записи горячей клавиши
# ---------------------------------------------------------------------------

class HotkeyEdit(QLineEdit):
    """Нажмите на поле и затем само сочетание — текст вписывать не нужно.

    Раскладка не важна: буква берётся по физической клавише (Windows VK).
    local=False — глобальная клавиша (нужен Ctrl/Alt/Shift + буква, цифра или F1–F12).
    local=True  — клавиша внутри приложения (можно без модификаторов, любые клавиши).
    Backspace/Delete без модификаторов очищают поле, Esc отменяет запись.
    """

    changed = Signal(str)

    _OEM = {0xBC: ",", 0xBE: ".", 0xBA: ";", 0xDE: "'", 0xDB: "[", 0xDD: "]",
            0xBD: "-", 0xBB: "=", 0xC0: "`", 0xDC: "\\", 0xBF: "/"}

    def __init__(self, text: str = "", parent=None, local: bool = False):
        super().__init__(text, parent)
        self._local = local
        self.setReadOnly(True)
        self.setAlignment(Qt.AlignCenter)
        self.setCursor(Qt.PointingHandCursor)
        self.setPlaceholderText("Нажмите сочетание клавиш…" if not local else "Не назначено — нажмите клавиши")
        self.setToolTip("Щёлкните по полю и нажмите нужное сочетание.\n"
                        "Backspace или Delete — очистить, Esc — отмена.")

    def _key_name(self, event):
        key = event.key()
        if Qt.Key_F1.value <= key <= Qt.Key_F12.value:
            return f"F{key - Qt.Key_F1.value + 1}"
        vk = event.nativeVirtualKey()
        if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
            return chr(vk)
        if Qt.Key_0.value <= key <= Qt.Key_9.value or Qt.Key_A.value <= key <= Qt.Key_Z.value:
            return chr(key)
        if not self._local:
            return None
        if vk in self._OEM:
            return self._OEM[vk]
        if key >= 0x01000000 or key < 0x80:      # служебные клавиши и ASCII-знаки
            name = QKeySequence(key).toString(QKeySequence.PortableText)
            return name or None
        return None

    def _warn(self, message: str) -> None:
        QToolTip.showText(self.mapToGlobal(QPoint(0, self.height())), message, self)

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_AltGr):
            event.accept()
            return
        if key == Qt.Key_Escape:
            self.clearFocus()
            event.accept()
            return
        modifiers = event.modifiers()
        has_modifier = bool(modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier | Qt.MetaModifier))
        if key in (Qt.Key_Backspace, Qt.Key_Delete) and not has_modifier:
            self.setText("")
            self.changed.emit("")
            event.accept()
            return
        names = []
        if modifiers & Qt.ControlModifier:
            names.append("Ctrl")
        if modifiers & Qt.AltModifier:
            names.append("Alt")
        if modifiers & Qt.ShiftModifier:
            names.append("Shift")
        if modifiers & Qt.MetaModifier:
            names.append("Meta" if self._local else "Win")
        name = self._key_name(event)
        if name is None:
            self._warn("Эту клавишу нельзя использовать." if self._local
                       else "Эту клавишу нельзя использовать: подойдут буквы, цифры и F1–F12.")
        elif not names and not self._local:
            self._warn("Добавьте Ctrl, Alt или Shift — иначе клавиша перестанет работать в других программах.")
        else:
            text = "+".join(names + [name])
            self.setText(text)
            self.changed.emit(text)
        event.accept()

    def focusNextPrevChild(self, next_):
        return False


# ---------------------------------------------------------------------------
# Размер окна запоминается
# ---------------------------------------------------------------------------

def remember_size(dialog, key: str, width: int, height: int, min_width: int = 360, min_height: int = 240) -> None:
    """Делает окно свободно изменяемым по размеру (с «уголком») и запоминает размер."""
    settings = QSettings("SYNAPSE", "SYNAPSE")
    try:
        w = int(settings.value(f"size_{key}_w", width))
        h = int(settings.value(f"size_{key}_h", height))
    except (TypeError, ValueError):
        w, h = width, height
    dialog.setMinimumSize(min_width, min_height)
    dialog.setSizeGripEnabled(True)
    dialog.resize(max(w, min_width), max(h, min_height))

    def _save(_result=0):
        settings.setValue(f"size_{key}_w", dialog.width())
        settings.setValue(f"size_{key}_h", dialog.height())

    dialog.finished.connect(_save)
