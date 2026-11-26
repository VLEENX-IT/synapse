from PySide6.QtCore import Qt, QRectF, QPointF, Signal
from PySide6.QtGui import (
    QPainter, QPen, QBrush, QColor, QFont, QPainterPath, QPainterPathStroker,
    QFontMetrics
)
from PySide6.QtWidgets import (
    QGraphicsView, QGraphicsScene, QGraphicsObject, QGraphicsPathItem,
    QGraphicsItem, QGraphicsSimpleTextItem, QMenu, QColorDialog
)

from core.models import Idea
from core.services import (
    list_ideas, connections_for_idea, update_idea_position,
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


def set_workspace_theme(dark: bool, font_scale: float = 1.0) -> None:
    global DARK_MODE, FONT_SCALE
    DARK_MODE = bool(dark)
    FONT_SCALE = max(0.75, min(2.0, float(font_scale)))


PALETTE = [
    "#3b82f6", "#10b981", "#f59e0b", "#ef4444",
    "#8b5cf6", "#ec4899", "#06b6d4", "#84cc16",
]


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

    def __init__(self, idea: Idea, connections_count: int = 0,
                 accent: QColor | None = None):
        super().__init__()
        self.idea_id = idea.id
        self.title = idea.title
        self.description = idea.description or ""
        self.connections_count = connections_count
        self.accent = accent or QColor("#3b82f6")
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

        painter.setBrush(QBrush(QColor("#2b313b") if DARK_MODE else QColor("#ffffff")))
        border = QColor("#60a5fa") if selected else (
            QColor("#64748b") if self._hover else QColor("#454d59" if DARK_MODE else "#d7dbe0")
        )
        painter.setPen(QPen(border, 2 if (selected or self._hover) else 1))
        painter.drawRoundedRect(rect, 12, 12)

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
        painter.setPen(QPen(QColor("#f3f4f6" if DARK_MODE else "#111827")))
        fm = QFontMetrics(font)
        title = fm.elidedText(self.title, Qt.ElideRight, int(title_rect.width()))
        painter.drawText(
            QRectF(title_rect.x(), title_rect.y(), title_rect.width(), 22),
            Qt.AlignVCenter | Qt.AlignLeft, title,
        )

        if self.description:
            font2 = QFont()
            font2.setPointSize(max(6, round(8 * FONT_SCALE)))
            painter.setFont(font2)
            painter.setPen(QPen(QColor("#b4bdc9" if DARK_MODE else "#6b7280")))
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

        if self.connections_count:
            font3 = QFont()
            font3.setPointSize(max(6, round(8 * FONT_SCALE)))
            painter.setFont(font3)
            painter.setPen(QPen(QColor("#9ca3af")))
            painter.drawText(
                QRectF(rect.right() - 70, rect.bottom() - 22, 60, 16),
                Qt.AlignRight | Qt.AlignVCenter,
                f"↔ {self.connections_count}",
            )

    def hoverEnterEvent(self, e):
        self._hover = True
        self.update()
        super().hoverEnterEvent(e)

    def hoverLeaveEvent(self, e):
        self._hover = False
        self.update()
        super().hoverLeaveEvent(e)

    def itemChange(self, change, value):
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
        menu = QMenu()
        a_edit = menu.addAction("Редактировать")
        a_connect = menu.addAction("Связать с…")
        a_color = menu.addAction("Цвет…")
        menu.addSeparator()
        a_delete = menu.addAction("Удалить")
        chosen = menu.exec(e.screenPos())
        if chosen == a_edit:
            self.edit_requested.emit(self.idea_id)
        elif chosen == a_connect:
            self.connect_requested.emit(self.idea_id)
        elif chosen == a_color:
            self.color_requested.emit(self.idea_id)
        elif chosen == a_delete:
            self.delete_requested.emit(self.idea_id)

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
        painter.setBrush(QBrush(QColor("#303743" if DARK_MODE else "#ffffff")))
        painter.setPen(QPen(QColor("#596273" if DARK_MODE else "#c7cdd6"), 1))
        painter.drawRoundedRect(rect, self.RADIUS, self.RADIUS)

        # текст
        painter.setFont(self._font)
        painter.setPen(QPen(QColor("#e5e7eb" if DARK_MODE else "#1f2937")))
        painter.drawText(rect, Qt.AlignCenter, self._text)


class ConnectionItem(QGraphicsPathItem):
    """QGraphicsPathItem не QObject, сигналов тут нет.
    Клик прокидывается через callback on_click(conn_id)."""

    def __init__(self, conn_id: int, card_a: IdeaCardItem,
                 card_b: IdeaCardItem, description: str, bend_index: int = 0):
        super().__init__()
        self.conn_id = conn_id
        self.card_a = card_a
        self.card_b = card_b
        self.description = description
        self.bend_index = bend_index
        self._hover = False
        self.on_click = None

        self.setZValue(0)
        self.setAcceptHoverEvents(True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)

        self.pen_normal = QPen(QColor("#a8b0bb"))
        self.pen_normal.setWidth(2)
        self.pen_normal.setCosmetic(True)
        self.pen_hover = QPen(QColor("#3b82f6"))
        self.pen_hover.setWidth(3)
        self.pen_hover.setCosmetic(True)
        self.setPen(self.pen_normal)

        self.label = ConnectionLabel(description, self)
        self.setToolTip(description)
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

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cards: dict[int, IdeaCardItem] = {}
        self.connections: list[ConnectionItem] = []
        self.setBackgroundBrush(QBrush(QColor("#1b2027" if DARK_MODE else "#f7f7f9")))
        self.setItemIndexMethod(QGraphicsScene.NoIndex)

    def rebuild(self) -> None:
        self.setBackgroundBrush(QBrush(QColor("#1b2027" if DARK_MODE else "#f7f7f9")))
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

        for idea in ideas:
            try:
                accent = QColor(idea.accent_color or "#3b82f6")
                if not accent.isValid():
                    accent = QColor("#3b82f6")
            except AttributeError:
                accent = QColor("#3b82f6")
            card = IdeaCardItem(
                idea,
                connections_count=conn_count.get(idea.id, 0),
                accent=accent,
            )
            card.edit_requested.connect(self.idea_edit_requested)
            card.delete_requested.connect(self.idea_delete_requested)
            card.connect_requested.connect(self.idea_connect_requested)
            card.color_requested.connect(self.idea_color_requested)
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
                    conn.id, a, b, conn.description, bend_index=bend_index,
                )
                line.on_click = self.connection_edit_requested.emit
                self.addItem(line)
                self.connections.append(line)

        self.update_scene_rect()

    def update_scene_rect(self) -> None:
        rect = self.itemsBoundingRect().adjusted(-160, -160, 160, 160)
        if rect.width() < 900:
            rect.setWidth(900)
        if rect.height() < 600:
            rect.setHeight(600)
        self.setSceneRect(rect)

    def _on_card_moved(self, idea_id: int) -> None:
        for conn in self.connections:
            if conn.card_a.idea_id == idea_id or conn.card_b.idea_id == idea_id:
                conn.update_path()

    def _on_position_released(self, idea_id: int, x: float, y: float) -> None:
        idea = Idea.get_or_none(Idea.id == idea_id)
        if idea:
            update_idea_position(idea, x, y)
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

    def fit_overview(self):
        rect = self.scene().sceneRect()
        if not rect.isEmpty():
            self.fitInView(rect, Qt.KeepAspectRatio)
        self.viewport().update()

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        view = self.main_view
        poly = view.mapToScene(view.viewport().rect())
        viewport_rect = poly.boundingRect()
        painter.setPen(QPen(QColor("#f59e0b"), 2))
        painter.setBrush(QBrush(QColor(245, 158, 11, 35)))
        painter.drawRect(viewport_rect)

    def mousePressEvent(self, event):
        point = self.mapToScene(event.position().toPoint())
        self.main_view.centerOn(point)
        self.viewport().update()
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
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            factor = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.scale(factor, factor)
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
