import math
from html import escape

from PySide6.QtCore import Qt, QRectF, QPointF, QTimer, Signal
from PySide6.QtGui import (
    QPainter, QPen, QBrush, QColor, QFont, QPainterPath, QPainterPathStroker,
    QFontMetrics, QCursor, QPolygonF
)
from PySide6.QtWidgets import (
    QGraphicsView, QGraphicsScene, QGraphicsObject, QGraphicsPathItem,
    QGraphicsItem, QGraphicsSimpleTextItem, QGraphicsRectItem, QMenu, QColorDialog,
    QApplication, QToolTip
)

from core.models import Idea
from core.history import snapshot as history_snapshot
from core.services import (
    list_ideas, connections_for_idea, update_idea_position,
    get_clusters_for_idea,
)


CARD_WIDTH = 240
CARD_HEIGHT = 110
GRID_COLS = 4
GRID_PAD_X = 80
GRID_PAD_Y = 90
GRID_ORIGIN_X = 40
GRID_ORIGIN_Y = 40

DARK_MODE = False
FONT_SCALE = 1.0
ACCENT_COLOR = "#8b7bb8"
SURFACES = {"canvas": "#f5f2f8", "card": "#ffffff", "border": "#e4deeb", "text": "#292532", "muted": "#777181", "shadow": "#000000"}


# Поля вокруг содержимого: сцена всегда намного больше карточек, чтобы идею
# можно было унести далеко от остальных.
SCENE_MARGIN = 3000
MIN_ZOOM = 0.05
MAX_ZOOM = 4.0
_DEFAULT_ACCENTS = {"#8b7bb8", "#8b78b7", "#3b82f6"}


# Настройки вида пространства (меняются в «Настройки → Вид»)
VIEW = {
    "show_description": True,
    "show_conn_count": True,
    "show_grid": True,
    "snap": False,
    "tooltip": True,
}
# Управление мышью (меняется в «Настройки → Управление»)
CONTROLS = {
    "wheel_zoom": False,      # колесо = масштаб (иначе Ctrl+колесо = масштаб, колесо = прокрутка)
    "empty_drag_pan": False,  # ЛКМ по пустому месту двигает поле (иначе — рамка выделения)
    "zoom_step": 15,          # шаг масштаба, %
    "invert_zoom": False,
    "autoscroll": 26,         # скорость автопрокрутки у края при перетаскивании
}


def set_workspace_controls(**options) -> None:
    for key, value in options.items():
        if key in CONTROLS:
            CONTROLS[key] = value


GRID_STEP = 40
SNAP_STEP = 20


def set_workspace_options(**options) -> None:
    for key, value in options.items():
        if key in VIEW:
            VIEW[key] = bool(value)


def is_theme_accent(color: str) -> bool:
    """Цвет полоски не выбран вручную — значит, он должен следовать теме."""
    from ui.settings import PALETTES
    known = _DEFAULT_ACCENTS | {p["accent"].lower() for p in PALETTES.values()}
    return (color or "").lower() in known


def set_workspace_theme(dark: bool, font_scale: float = 1.0, accent: str = "#8b7bb8", colors=None) -> None:
    global DARK_MODE, FONT_SCALE, ACCENT_COLOR, SURFACES
    DARK_MODE = bool(dark)
    FONT_SCALE = max(0.75, min(2.0, float(font_scale)))
    ACCENT_COLOR = accent
    if colors:
        SURFACES = dict(colors)



def _slot_to_xy(col: int, row: int):
    x = GRID_ORIGIN_X + col * (CARD_WIDTH + GRID_PAD_X)
    y = GRID_ORIGIN_Y + row * (CARD_HEIGHT + GRID_PAD_Y)
    return float(x), float(y)


def _color_for_name(name: str) -> QColor:
    h = 0
    for ch in name:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return QColor(PALETTE[h % len(PALETTE)])


def _edge_point(card: "IdeaCardItem", toward: QPointF) -> QPointF:
    rect = card.sceneBoundingRect()
    center = rect.center()
    dx = toward.x() - center.x()
    dy = toward.y() - center.y()
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return center
    half_w = rect.width() / 2
    half_h = rect.height() / 2
    tx = half_w / abs(dx) if abs(dx) > 1e-9 else float("inf")
    ty = half_h / abs(dy) if abs(dy) > 1e-9 else float("inf")
    t = min(tx, ty)
    return QPointF(center.x() + dx * t, center.y() + dy * t)


class IdeaCardItem(QGraphicsObject):
    edit_requested = Signal(int)
    delete_requested = Signal(int)
    connect_requested = Signal(int)
    position_released = Signal(int, float, float)
    moved = Signal(int)
    color_requested = Signal(int)
    context_requested = Signal(object)  # экранная позиция QPoint

    def __init__(self, idea: Idea, connections_count: int = 0,
                 accent: QColor | None = None):
        super().__init__()
        self.idea_id = idea.id
        self.title = idea.title
        self.description = idea.description or ""
        self.status = getattr(idea, "status", "В работе")
        self.connections_count = connections_count
        self.accent = accent or QColor("#8b7bb8")
        self._hover = False

        self.setFlags(
            QGraphicsItem.ItemIsMovable
            | QGraphicsItem.ItemIsSelectable
            | QGraphicsItem.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)
        self.setZValue(10)
        self.setPos(idea.pos_x, idea.pos_y)

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, CARD_WIDTH, CARD_HEIGHT)

    def paint(self, painter: QPainter, option, widget=None):
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = self.boundingRect()
        selected = self.isSelected()

        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(0, 0, 0, 25)))
        painter.drawRoundedRect(rect.adjusted(2, 2, 2, 2), 12, 12)

        painter.setBrush(QBrush(QColor(SURFACES["card"])))
        painter.drawRoundedRect(rect, 12, 12)
        if selected:
            tint = QColor(ACCENT_COLOR)
            tint.setAlpha(40)
            painter.setBrush(QBrush(tint))
            painter.drawRoundedRect(rect, 12, 12)

        border = QColor(ACCENT_COLOR) if (selected or self._hover) else QColor(SURFACES["border"])
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(border, 3 if selected else (2 if self._hover else 1.5)))
        painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 12, 12)

        clip = QPainterPath()
        clip.addRoundedRect(rect, 12, 12)
        painter.save()
        painter.setClipPath(clip)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(self.accent))
        painter.drawRect(QRectF(0, 0, 6, CARD_HEIGHT))
        painter.restore()

        title_rect = rect.adjusted(18, 12, -14, -14)
        font = QFont()
        font.setBold(True)
        font.setPointSize(max(7, round(10 * FONT_SCALE)))
        painter.setFont(font)
        painter.setPen(QPen(QColor(SURFACES["text"])))
        fm = QFontMetrics(font)
        title = fm.elidedText(self.title, Qt.ElideRight, int(title_rect.width()))
        painter.drawText(
            QRectF(title_rect.x(), title_rect.y(), title_rect.width(), 22),
            Qt.AlignVCenter | Qt.AlignLeft, title,
        )

        if self.description and VIEW["show_description"]:
            font2 = QFont()
            font2.setPointSize(max(6, round(8 * FONT_SCALE)))
            painter.setFont(font2)
            painter.setPen(QPen(QColor(SURFACES["muted"])))
            fm2 = QFontMetrics(font2)
            desc_rect = QRectF(
                title_rect.x(), title_rect.y() + 26,
                title_rect.width(), CARD_HEIGHT - 56,
            )
            lines = []
            current = ""
            for w in self.description.split():
                candidate = (current + " " + w).strip()
                if fm2.horizontalAdvance(candidate) <= desc_rect.width():
                    current = candidate
                else:
                    if current:
                        lines.append(current)
                    current = w
                    if len(lines) == 2:
                        break
            if current and len(lines) < 2:
                lines.append(current)
            y = desc_rect.y()
            for line in lines[:2]:
                painter.drawText(
                    QRectF(desc_rect.x(), y, desc_rect.width(), 16),
                    Qt.AlignLeft | Qt.AlignTop, line,
                )
                y += 16

        if self.connections_count and VIEW["show_conn_count"]:
            font3 = QFont()
            font3.setPointSize(max(6, round(8 * FONT_SCALE)))
            painter.setFont(font3)
            painter.setPen(QPen(QColor(SURFACES["muted"])))
            painter.drawText(
                QRectF(rect.right() - 70, rect.bottom() - 22, 60, 16),
                Qt.AlignRight | Qt.AlignVCenter, f"↔ {self.connections_count}",
            )
        status_font = QFont()
        status_font.setPointSize(max(6, round(7 * FONT_SCALE)))
        painter.setFont(status_font)
        status_color = QColor(ACCENT_COLOR if self.status not in ("Готово", "Архив") else "#6b9a83")
        painter.setPen(QPen(status_color))
        painter.drawText(QRectF(title_rect.x(), rect.bottom() - 22, 150, 16), Qt.AlignLeft | Qt.AlignVCenter, self.status)

    def _tooltip_html(self) -> str:
        """Полный текст идеи: заголовок и описание без обрезки."""
        parts = [f"<b>{escape(self.title)}</b>"]
        if self.status:
            parts.append(f"<i>{escape(self.status)}</i>")
        if self.description:
            parts.append(escape(self.description).replace("\n", "<br>"))
        return "<br>".join(parts)

    def hoverEnterEvent(self, e):
        self._hover = True
        self.update()
        if VIEW["tooltip"]:
            QToolTip.showText(e.screenPos(), self._tooltip_html(), e.widget())
        super().hoverEnterEvent(e)

    def hoverLeaveEvent(self, e):
        self._hover = False
        self.update()
        QToolTip.hideText()
        super().hoverLeaveEvent(e)

    def mousePressEvent(self, e):
        QToolTip.hideText()
        super().mousePressEvent(e)

    def itemChange(self, change, value):
        if (change == QGraphicsItem.ItemPositionChange and VIEW["snap"]
                and self.isSelected() and (QApplication.mouseButtons() & Qt.LeftButton)):
            # привязка к сетке только при ручном перетаскивании
            return QPointF(round(value.x() / SNAP_STEP) * SNAP_STEP,
                           round(value.y() / SNAP_STEP) * SNAP_STEP)
        if change == QGraphicsItem.ItemPositionHasChanged:
            self.moved.emit(self.idea_id)
        return super().itemChange(change, value)

    def mouseDoubleClickEvent(self, e):
        self.edit_requested.emit(self.idea_id)
        e.accept()

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        self.position_released.emit(
            self.idea_id, self.pos().x(), self.pos().y()
        )

    def contextMenuEvent(self, e):
        # ПКМ по невыделенной карточке выделяет только её; ПКМ по выделенной
        # сохраняет всё текущее выделение (меню строит главное окно).
        if not self.isSelected():
            if self.scene() is not None:
                self.scene().clearSelection()
            self.setSelected(True)
        self.context_requested.emit(e.screenPos())
        e.accept()

    def center_scene(self) -> QPointF:
        return self.sceneBoundingRect().center()


class ConnectionLabel(QGraphicsItem):
    """Плашка с текстом связи: белый фон, рамка, тень."""

    PAD_X = 8
    PAD_Y = 4
    RADIUS = 8

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self._text = text
        self._hover = False
        self.setZValue(5)
        self.setAcceptHoverEvents(False)

        self._font = QFont()
        self._font.setPointSize(max(7, round(9 * FONT_SCALE)))
        self._font.setBold(True)

    def setText(self, text: str) -> None:
        self.prepareGeometryChange()
        self._text = text
        self.update()

    def _text_rect(self) -> QRectF:
        fm = QFontMetrics(self._font)
        w = fm.horizontalAdvance(self._text)
        h = fm.height()
        return QRectF(
            -w / 2 - self.PAD_X,
            -h / 2 - self.PAD_Y,
            w + self.PAD_X * 2,
            h + self.PAD_Y * 2,
        )

    def boundingRect(self) -> QRectF:
        return self._text_rect().adjusted(-2, -2, 2, 2)

    def paint(self, painter: QPainter, option, widget=None):
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = self._text_rect()

        # тень
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(0, 0, 0, 45)))
        painter.drawRoundedRect(rect.adjusted(1, 2, 1, 2), self.RADIUS, self.RADIUS)

        # фон
        painter.setBrush(QBrush(QColor(SURFACES["card"])))
        painter.setPen(QPen(QColor(SURFACES["border"]), 1))
        painter.drawRoundedRect(rect, self.RADIUS, self.RADIUS)

        # текст
        painter.setFont(self._font)
        painter.setPen(QPen(QColor(SURFACES["text"])))
        painter.drawText(rect, Qt.AlignCenter, self._text)


class ConnectionItem(QGraphicsPathItem):
    """QGraphicsPathItem не QObject, сигналов тут нет.
    Клик прокидывается через callback on_click(conn_id)."""

    def __init__(self, conn_id: int, card_a: IdeaCardItem,
                 card_b: IdeaCardItem, description: str, relation_type: str = "Связь", bend_index: int = 0):
        super().__init__()
        self.conn_id = conn_id
        self.card_a = card_a
        self.card_b = card_b
        self.description = description
        self.relation_type = relation_type
        relation_colors = {"вдохновляет": "#d69b45", "противоречит": "#d66b75", "объединяется с": "#55a58a", "развитие": "#8b7bb8", "Связь": "#8993a2"}
        self.relation_color = QColor(relation_colors.get(relation_type, "#8993a2"))
        self.bend_index = bend_index
        self._hover = False
        self.on_click = None

        self.setZValue(0)
        self.setAcceptHoverEvents(True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)

        self.pen_normal = QPen(self.relation_color)
        self.pen_normal.setWidth(2)
        self.pen_normal.setCosmetic(True)
        self.pen_hover = QPen(QColor(ACCENT_COLOR))
        self.pen_hover.setWidth(3)
        self.pen_hover.setCosmetic(True)
        self.setPen(self.pen_normal)

        label_text = f"{relation_type} · {description}" if description else relation_type
        self.label = ConnectionLabel(label_text, self)
        self.setToolTip(label_text)
        self.update_path()

    def shape(self) -> QPainterPath:
        stroker = QPainterPathStroker()
        stroker.setWidth(14)
        return stroker.createStroke(self.path())

    def update_path(self) -> None:
        center_a = self.card_a.center_scene()
        center_b = self.card_b.center_scene()
        p1 = _edge_point(self.card_a, center_b)
        p2 = _edge_point(self.card_b, center_a)

        dx = p2.x() - p1.x()
        dy = p2.y() - p1.y()
        length = (dx * dx + dy * dy) ** 0.5 or 1.0
        nx, ny = -dy / length, dx / length

        bend = 0.0
        if self.bend_index != 0:
            sign = 1 if self.bend_index > 0 else -1
            step = (abs(self.bend_index) + 1) // 2
            bend = sign * step * 28.0

        mid = QPointF(
            (p1.x() + p2.x()) / 2 + nx * bend,
            (p1.y() + p2.y()) / 2 + ny * bend,
        )

        path = QPainterPath(p1)
        path.quadTo(mid, p2)
        self.setPath(path)

        qx = 0.25 * p1.x() + 0.5 * mid.x() + 0.25 * p2.x()
        qy = 0.25 * p1.y() + 0.5 * mid.y() + 0.25 * p2.y()
        self.label.setPos(qx, qy)

    def hoverEnterEvent(self, e):
        self._hover = True
        self.setPen(self.pen_hover)
        super().hoverEnterEvent(e)

    def hoverLeaveEvent(self, e):
        self._hover = False
        self.setPen(self.pen_normal)
        super().hoverLeaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and callable(self.on_click):
            self.on_click(self.conn_id)
        super().mousePressEvent(e)


class WorkspaceScene(QGraphicsScene):
    idea_edit_requested = Signal(int)
    idea_delete_requested = Signal(int)
    idea_connect_requested = Signal(int)
    idea_color_requested = Signal(int)
    connection_edit_requested = Signal(int)
    position_history_requested = Signal(object, object)
    context_menu_requested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cards: dict[int, IdeaCardItem] = {}
        self.connections: list[ConnectionItem] = []
        self.setBackgroundBrush(QBrush(QColor(SURFACES["canvas"])))
        self.setItemIndexMethod(QGraphicsScene.NoIndex)

    def drawBackground(self, painter, rect):
        super().drawBackground(painter, rect)
        if not VIEW["show_grid"] or painter.worldTransform().m11() < 0.4:
            return
        color = QColor(SURFACES["border"])
        color.setAlpha(120)
        pen = QPen(color, 2.0)
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        left = math.floor(rect.left() / GRID_STEP) * GRID_STEP
        top = math.floor(rect.top() / GRID_STEP) * GRID_STEP
        points = QPolygonF()
        x = left
        while x <= rect.right():
            y = top
            while y <= rect.bottom():
                points.append(QPointF(x, y))
                y += GRID_STEP
            x += GRID_STEP
        painter.drawPoints(points)

    def selected_idea_ids(self) -> set:
        return {item.idea_id for item in self.selectedItems() if isinstance(item, IdeaCardItem)}

    def contextMenuEvent(self, event):
        over_card = any(isinstance(i, IdeaCardItem) for i in self.items(event.scenePos()))
        if not over_card and self.selected_idea_ids():
            # ПКМ по пустому месту при выделенных карточках — меню для выделения
            self.context_menu_requested.emit(event.screenPos())
            event.accept()
            return
        super().contextMenuEvent(event)

    def rebuild(self) -> None:
        keep_selected = self.selected_idea_ids()
        self.setBackgroundBrush(QBrush(QColor(SURFACES["canvas"])))
        self.clear()
        self.cards.clear()
        self.connections.clear()

        ideas = list_ideas()

        occupied: set[tuple[int, int]] = set()
        for idea in ideas:
            if idea.has_position:
                col = int(round(
                    (idea.pos_x - GRID_ORIGIN_X) / (CARD_WIDTH + GRID_PAD_X)
                ))
                row = int(round(
                    (idea.pos_y - GRID_ORIGIN_Y) / (CARD_HEIGHT + GRID_PAD_Y)
                ))
                occupied.add((col, row))

        next_free = 0
        for idea in ideas:
            if idea.has_position:
                continue
            while True:
                col = next_free % GRID_COLS
                row = next_free // GRID_COLS
                if (col, row) not in occupied:
                    break
                next_free += 1
            idea.pos_x, idea.pos_y = _slot_to_xy(col, row)
            occupied.add((col, row))
            next_free += 1

        conn_count: dict[int, int] = {}
        conn_pairs: dict[tuple[int, int], list] = {}
        for idea in ideas:
            for conn in connections_for_idea(idea):
                conn_count[conn.idea_a.id] = conn_count.get(conn.idea_a.id, 0) + 1
                conn_count[conn.idea_b.id] = conn_count.get(conn.idea_b.id, 0) + 1
                key = tuple(sorted((conn.idea_a.id, conn.idea_b.id)))
                conn_pairs.setdefault(key, []).append(conn)

        # Cluster frames are drawn behind cards. A cluster with at least two
        # visible ideas becomes a softly tinted visual group on the canvas.
        cluster_members = {}
        cluster_objects = {}
        for idea in ideas:
            for cluster in get_clusters_for_idea(idea):
                cluster_members.setdefault(cluster.id, []).append(idea)
                cluster_objects[cluster.id] = cluster
        for cluster_id, members in cluster_members.items():
            if len(members) < 2:
                continue
            cluster = cluster_objects[cluster_id]
            rect = QRectF(
                min(i.pos_x for i in members) - 24,
                min(i.pos_y for i in members) - 42,
                max(i.pos_x + CARD_WIDTH for i in members) - min(i.pos_x for i in members) + 48,
                max(i.pos_y + CARD_HEIGHT for i in members) - min(i.pos_y for i in members) + 66,
            )
            try:
                group_color = QColor(cluster.color)
                if not group_color.isValid():
                    group_color = QColor(ACCENT_COLOR)
            except (AttributeError, TypeError):
                group_color = QColor(ACCENT_COLOR)
            frame = QGraphicsRectItem(rect)
            frame.setPen(QPen(group_color, 2, Qt.DashLine))
            fill = QColor(group_color)
            fill.setAlpha(22 if not DARK_MODE else 30)
            frame.setBrush(QBrush(fill))
            frame.setZValue(-20)
            frame.setFlag(QGraphicsItem.ItemIsSelectable, False)
            self.addItem(frame)
            tag = QGraphicsSimpleTextItem(cluster.name)
            tag.setBrush(QBrush(group_color))
            tag_font = QFont("Segoe UI", max(8, round(9 * FONT_SCALE)))
            tag_font.setWeight(QFont.Weight.DemiBold)
            tag.setFont(tag_font)
            tag.setPos(rect.left() + 8, rect.top() + 8)
            tag.setZValue(-19)
            self.addItem(tag)

        for idea in ideas:
            try:
                if is_theme_accent(idea.accent_color):
                    accent = QColor(ACCENT_COLOR)
                else:
                    accent = QColor(idea.accent_color)
                if not accent.isValid():
                    accent = QColor(ACCENT_COLOR)
            except AttributeError:
                accent = QColor(ACCENT_COLOR)
            card = IdeaCardItem(
                idea,
                connections_count=conn_count.get(idea.id, 0),
                accent=accent,
            )
            card.edit_requested.connect(self.idea_edit_requested)
            card.delete_requested.connect(self.idea_delete_requested)
            card.connect_requested.connect(self.idea_connect_requested)
            card.color_requested.connect(self.idea_color_requested)
            card.context_requested.connect(self.context_menu_requested)
            card.moved.connect(self._on_card_moved)
            card.position_released.connect(self._on_position_released)
            self.addItem(card)
            self.cards[idea.id] = card

        seen_ids: set[int] = set()
        for key, conns in conn_pairs.items():
            n = len(conns)
            mid = (n - 1) / 2
            for idx, conn in enumerate(conns):
                if conn.id in seen_ids:
                    continue
                seen_ids.add(conn.id)
                a = self.cards.get(conn.idea_a.id)
                b = self.cards.get(conn.idea_b.id)
                if not a or not b:
                    continue
                bend_index = 0 if n == 1 else int(round(idx - mid)) or 1
                line = ConnectionItem(
                    conn.id, a, b, conn.description, relation_type=conn.relation_type, bend_index=bend_index,
                )
                line.on_click = self.connection_edit_requested.emit
                self.addItem(line)
                self.connections.append(line)

        if keep_selected:
            self.blockSignals(True)
            for idea_id in keep_selected:
                card = self.cards.get(idea_id)
                if card:
                    card.setSelected(True)
            self.blockSignals(False)

        self.update_scene_rect()

    def update_scene_rect(self) -> None:
        rect = self.itemsBoundingRect().adjusted(-SCENE_MARGIN, -SCENE_MARGIN, SCENE_MARGIN, SCENE_MARGIN)
        self.setSceneRect(rect)

    def _on_card_moved(self, idea_id: int) -> None:
        card = self.cards.get(idea_id)
        if card is not None:
            # Сцена растёт вместе с картой, когда её тащат к краю
            safe = self.sceneRect().adjusted(SCENE_MARGIN / 2, SCENE_MARGIN / 2, -SCENE_MARGIN / 2, -SCENE_MARGIN / 2)
            if not safe.contains(card.sceneBoundingRect()):
                self.update_scene_rect()
        for conn in self.connections:
            if conn.card_a.idea_id == idea_id or conn.card_b.idea_id == idea_id:
                conn.update_path()

    def _on_position_released(self, idea_id: int, x: float, y: float) -> None:
        # Тащили несколько выделенных карточек — сохраняем позиции всех.
        moved = {idea_id: (x, y)}
        for item in self.selectedItems():
            if isinstance(item, IdeaCardItem):
                moved[item.idea_id] = (item.pos().x(), item.pos().y())
        before = history_snapshot()
        for card_id, (cx, cy) in moved.items():
            idea = Idea.get_or_none(Idea.id == card_id)
            if idea:
                update_idea_position(idea, cx, cy)
        after = history_snapshot()
        self.position_history_requested.emit(before, after)
        self.update_scene_rect()


class MiniMapView(QGraphicsView):
    """Small overview of the scene with a viewport rectangle."""
    def __init__(self, main_view, parent=None):
        super().__init__(main_view.workspace_scene, parent)
        self.main_view = main_view
        self.setMinimumSize(180, 130)
        self.setMaximumSize(280, 210)
        self.setInteractive(False)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.fit_overview()

    def overview_rect(self) -> QRectF:
        """Область миникарты: все карточки + то, что сейчас видно в основном окне."""
        content = self.scene().itemsBoundingRect()
        # itemsBoundingRect не должен включать огромные поля сцены
        view = self.main_view
        visible = view.mapToScene(view.viewport().rect()).boundingRect()
        rect = content.united(visible) if not content.isEmpty() else visible
        return rect.adjusted(-60, -60, 60, 60)

    def fit_overview(self):
        rect = self.overview_rect()
        if not rect.isEmpty():
            self.fitInView(rect, Qt.KeepAspectRatio)
        self.viewport().update()

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        view = self.main_view
        poly = view.mapToScene(view.viewport().rect())
        viewport_rect = poly.boundingRect()
        painter.setPen(QPen(QColor(ACCENT_COLOR), 2))
        viewport_fill = QColor(ACCENT_COLOR)
        viewport_fill.setAlpha(38)
        painter.setBrush(QBrush(viewport_fill))
        painter.drawRect(viewport_rect)

    def _jump(self, event):
        point = self.mapToScene(event.position().toPoint())
        self.main_view.centerOn(point)
        self.viewport().update()

    def mousePressEvent(self, event):
        self._jump(event)
        event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            self._jump(event)
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_overview()


class WorkspaceView(QGraphicsView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.workspace_scene = WorkspaceScene(self)
        self.setScene(self.workspace_scene)
        self.setRenderHints(
            QPainter.Antialiasing
            | QPainter.TextAntialiasing
            | QPainter.SmoothPixmapTransform
        )
        # ЛКМ по пустому месту — рамка выделения; СКМ (нажатие колёсика) — перемещение по полю.
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)
        self._panning = False
        self._pan_last = None
        self._autoscroll_timer = QTimer(self)
        self._autoscroll_timer.setInterval(16)
        self._autoscroll_timer.timeout.connect(self._autoscroll_tick)

    # --- мышь ---

    def mousePressEvent(self, e):
        if e.button() == Qt.MiddleButton:
            self._panning = True
            self._pan_last = e.position().toPoint()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            e.accept()
            return
        if e.button() == Qt.RightButton:
            # Не трогаем выделение: его обработает contextMenuEvent.
            e.accept()
            return
        if e.button() == Qt.LeftButton:
            if CONTROLS["empty_drag_pan"] and not (e.modifiers() & Qt.ShiftModifier) \
                    and not self._card_at(e.position().toPoint()):
                # ЛКМ по пустому месту двигает поле (рамка выделения — с Shift)
                if not (e.modifiers() & Qt.ControlModifier):
                    self.workspace_scene.clearSelection()
                self._panning = True
                self._pan_last = e.position().toPoint()
                self.viewport().setCursor(Qt.ClosedHandCursor)
                e.accept()
                return
            self._autoscroll_timer.start()
        super().mousePressEvent(e)

    def _card_at(self, view_pos) -> bool:
        return any(isinstance(item, IdeaCardItem) for item in self.items(view_pos))

    def mouseMoveEvent(self, e):
        if self._panning:
            pos = e.position().toPoint()
            delta = pos - self._pan_last
            self._pan_last = pos
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() in (Qt.MiddleButton, Qt.LeftButton) and self._panning:
            self._panning = False
            self.viewport().unsetCursor()
            e.accept()
            return
        if e.button() == Qt.RightButton:
            e.accept()
            return
        if e.button() == Qt.LeftButton:
            self._autoscroll_timer.stop()
        super().mouseReleaseEvent(e)

    def _autoscroll_tick(self):
        """Если карточку тащат к краю окна — поле прокручивается, карточка идёт следом."""
        if not (QApplication.mouseButtons() & Qt.LeftButton):
            self._autoscroll_timer.stop()
            return
        if not isinstance(self.workspace_scene.mouseGrabberItem(), IdeaCardItem):
            return
        pos = self.viewport().mapFromGlobal(QCursor.pos())
        area = self.viewport().rect()
        edge, max_speed = 48, int(CONTROLS["autoscroll"])

        def speed(distance_to_edge):
            if distance_to_edge >= edge:
                return 0
            return int(max_speed * (edge - max(distance_to_edge, 0)) / edge) + 1

        dx = speed(area.right() - pos.x()) - speed(pos.x() - area.left())
        dy = speed(area.bottom() - pos.y()) - speed(pos.y() - area.top())
        if not dx and not dy:
            return
        hbar, vbar = self.horizontalScrollBar(), self.verticalScrollBar()
        before_x, before_y = hbar.value(), vbar.value()
        hbar.setValue(before_x + dx)
        vbar.setValue(before_y + dy)
        shift_x, shift_y = hbar.value() - before_x, vbar.value() - before_y
        if not shift_x and not shift_y:
            return
        scale = self.transform().m11() or 1.0
        for item in self.workspace_scene.selectedItems():
            if isinstance(item, IdeaCardItem):
                item.moveBy(shift_x / scale, shift_y / scale)

    # --- масштаб ---

    def _zoom(self, factor: float) -> None:
        current = self.transform().m11()
        target = max(MIN_ZOOM, min(MAX_ZOOM, current * factor))
        if abs(target - current) < 1e-9:
            return
        factor = target / current
        self.scale(factor, factor)

    def wheelEvent(self, e):
        ctrl = bool(e.modifiers() & Qt.ControlModifier)
        zoom = ctrl != bool(CONTROLS["wheel_zoom"])   # колесо = масштаб меняет роль Ctrl
        if zoom:
            step = 1.0 + max(5, min(60, int(CONTROLS["zoom_step"]))) / 100.0
            up = e.angleDelta().y() > 0
            if CONTROLS["invert_zoom"]:
                up = not up
            self._zoom(step if up else 1 / step)
            e.accept()
            return
        if ctrl:
            # режим «колесо = масштаб»: Ctrl+колесо листает, как обычное колесо
            bar = self.verticalScrollBar()
            bar.setValue(bar.value() - e.angleDelta().y())
            e.accept()
            return
        super().wheelEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_0 and (e.modifiers() & Qt.ControlModifier):
            self.reset_zoom()
            e.accept()
            return
        if e.key() == Qt.Key_F and (e.modifiers() & Qt.ControlModifier):
            self.zoom_to_fit()
            e.accept()
            return
        super().keyPressEvent(e)

    def reset_zoom(self) -> None:
        self.resetTransform()

    def zoom_to_fit(self) -> None:
        rect = self.workspace_scene.itemsBoundingRect()
        if rect.isEmpty():
            return
        rect.adjust(-60, -60, 60, 60)
        self.fitInView(rect, Qt.KeepAspectRatio)
        scale = self.transform().m11()
        if scale > MAX_ZOOM:
            self.scale(MAX_ZOOM / scale, MAX_ZOOM / scale)
