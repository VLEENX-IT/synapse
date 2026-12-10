"""Простые векторные иконки, рисуются цветом текущей темы."""
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTransform


def _canvas(size: int = 64):
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    return pixmap, painter


def gear_icon(color: str) -> QIcon:
    pixmap, painter = _canvas()
    path = QPainterPath()
    path.addEllipse(QPointF(32, 32), 16, 16)
    for i in range(8):
        tooth = QPainterPath()
        tooth.addRoundedRect(QRectF(-5, -28, 10, 13), 2, 2)
        transform = QTransform()
        transform.translate(32, 32)
        transform.rotate(i * 45)
        path = path.united(transform.map(tooth))
    hole = QPainterPath()
    hole.addEllipse(QPointF(32, 32), 7, 7)
    painter.fillPath(path.subtracted(hole), QColor(color))
    painter.end()
    return QIcon(pixmap)


def save_icon(color: str) -> QIcon:
    """Стрелка вниз в лоток — «сохранить / экспорт / импорт»."""
    pixmap, painter = _canvas()
    pen = QPen(QColor(color), 5.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    painter.setPen(pen)
    painter.drawLine(QPointF(32, 10), QPointF(32, 38))
    painter.drawPolyline(QPolygonF([QPointF(20, 27), QPointF(32, 39), QPointF(44, 27)]))
    painter.drawPolyline(QPolygonF([QPointF(11, 38), QPointF(11, 53), QPointF(53, 53), QPointF(53, 38)]))
    painter.end()
    return QIcon(pixmap)
