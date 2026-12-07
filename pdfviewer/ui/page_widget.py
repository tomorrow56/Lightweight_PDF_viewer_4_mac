"""
PDFページ表示ウィジェット
アノテーションの描画・編集インタラクションを担当
"""

import math
from PyQt6.QtWidgets import (
    QWidget, QScrollArea, QVBoxLayout, QLabel,
    QInputDialog, QColorDialog, QMenu, QApplication
)
from PyQt6.QtCore import (
    Qt, QPoint, QRect, QRectF, QPointF, pyqtSignal, QSize
)
from PyQt6.QtGui import (
    QPainter, QPen, QBrush, QColor, QPixmap, QFont,
    QPainterPath, QCursor, QPolygonF
)

from pdfviewer.core.annotations import Annotation, AnnotationType, AnnotationStore


class ToolMode(object):
    SELECT = "select"
    TEXT_NOTE = "text_note"
    HIGHLIGHT = "highlight"
    UNDERLINE = "underline"
    FREEHAND = "freehand"
    RECTANGLE = "rectangle"
    ELLIPSE = "ellipse"
    ARROW = "arrow"
    TEXT_BOX = "text_box"
    STAMP = "stamp"
    TEXT_SELECT = 'text_select'
    REGION = 'region'


class PageCanvas(QWidget):
    """PDFページとアノテーションを描画するキャンバス"""

    annotation_added = pyqtSignal(object)
    annotation_selected = pyqtSignal(object)
    annotation_deleted = pyqtSignal(str)
    request_repaint = pyqtSignal()
    interactionStarted = pyqtSignal()
    interactionFinished = pyqtSignal()
    commentRequested = pyqtSignal(object)
    regionSelected = pyqtSignal(QRectF)
    textSelected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pixmap = QPixmap()
        self.annotations = []
        self.tool_mode = ToolMode.SELECT
        self.current_color = QColor("#FFD700")
        self.current_line_width = 2
        self.current_font_size = 12
        self.zoom = 1.0
        self.page_num = 0
        self.annot_store: AnnotationStore = None

        # 描画状態
        self._drawing = False
        self._start_pos = QPointF()
        self._current_pos = QPointF()
        self._freehand_points = []
        self._selected_annot: Annotation = None
        self._drag_offset = QPointF()
        self._dragDelta = QPointF()
        self._freehandPath = QPainterPath()
        self._resize_handle = None
        self.words = []
        self.selectedWords = []
        self.selectedText = ''
        self.searchRects = []
        self.activeSearchRect = None
        self.annotationsBaked = False
        self.annotationSprites = []

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_pixmap(self, pixmap: QPixmap, page_num: int, zoom: float):
        self._selected_annot = None
        self._drawing = False
        self._resize_handle = None
        self.selectedWords = []
        self.selectedText = ''
        self.pixmap = pixmap
        self.page_num = page_num
        self.zoom = zoom
        if pixmap and not pixmap.isNull():
            self.setFixedSize(pixmap.size())
        self.update()

    def set_annotations(self, annotations):
        self.annotations = annotations
        self.update()

    def set_tool(self, mode: str):
        self.tool_mode = mode
        self._selected_annot = None
        self._resize_handle = None
        self._drawing = False
        if mode == ToolMode.SELECT:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        elif mode in (ToolMode.FREEHAND,):
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)
        self.update()

    def _scale(self, v):
        """ピクセル座標 → PDF座標"""
        return v / self.zoom

    def _unscale(self, v):
        """PDF座標 → ピクセル座標"""
        return v * self.zoom

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        # PDFページ描画
        if not self.pixmap.isNull():
            painter.drawPixmap(0, 0, self.pixmap)

        # アノテーション描画
        for identity, pixmap, rect in self.annotationSprites:
            target = QRectF(rect.x() * self.zoom, rect.y() * self.zoom,
                            rect.width() * self.zoom, rect.height() * self.zoom)
            if (self._drawing and self.tool_mode == ToolMode.SELECT
                    and self._selected_annot and identity == self._selected_annot.id):
                if self._resize_handle is not None:
                    old = self._resizeOriginal
                    preview = self._resizePreview
                    sx = preview.width() / old.width() if old.width() else 1
                    sy = preview.height() / old.height() if old.height() else 1
                    target = QRectF(
                        (preview.x() + (rect.x() - old.x()) * sx) * self.zoom,
                        (preview.y() + (rect.y() - old.y()) * sy) * self.zoom,
                        rect.width() * sx * self.zoom,
                        rect.height() * sy * self.zoom)
                else:
                    target.translate(self._dragDelta)
            painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
        if not self.annotationsBaked:
            for annot in self.annotations:
                painter.save()
                if self._drawing and annot is self._selected_annot:
                    painter.translate(self._dragDelta)
                self._draw_annotation(painter, annot)
                painter.restore()

        # 選択ハンドル
        if self._selected_annot:
            painter.save()
            if self._drawing and self.tool_mode == ToolMode.SELECT:
                painter.translate(self._dragDelta)
            self._draw_selection_handles(painter, self._selected_annot)
            painter.restore()

        # 描画中のプレビュー
        if self._drawing:
            self._draw_preview(painter)

        for rect in self.searchRects:
            painter.fillRect(QRectF(rect[0] * self.zoom,
                                    rect[1] * self.zoom,
                                    (rect[2] - rect[0]) * self.zoom,
                                    (rect[3] - rect[1]) * self.zoom),
                             QColor(255, 160, 0, 80))
        if self.activeSearchRect in self.searchRects:
            rect = self.activeSearchRect
            target = QRectF(rect[0] * self.zoom, rect[1] * self.zoom,
                            (rect[2] - rect[0]) * self.zoom,
                            (rect[3] - rect[1]) * self.zoom)
            painter.fillRect(target, QColor(255, 100, 0, 100))
            painter.setPen(QPen(QColor('#d35400'), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(target)
        for word in self.selectedWords:
            painter.fillRect(QRectF(word[0] * self.zoom,
                                    word[1] * self.zoom,
                                    (word[2] - word[0]) * self.zoom,
                                    (word[3] - word[1]) * self.zoom),
                             QColor(0, 122, 255, 70))
        painter.end()

    def _draw_annotation(self, painter: QPainter, annot: Annotation):
        color = QColor(annot.color)
        color.setAlphaF(annot.opacity)
        pen = QPen(color, annot.line_width * self.zoom)
        painter.setPen(pen)

        z = self.zoom
        x = annot.x * z
        y = annot.y * z
        w = annot.width * z
        h = annot.height * z

        atype = annot.type
        if atype in ('highlight', 'underline') and annot.quads:
            for quad in annot.quads:
                points = [QPointF(p[0] * z, p[1] * z) for p in quad]
                if atype == 'highlight':
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QBrush(color))
                    painter.drawPolygon(QPolygonF(
                        [points[i] for i in (0, 1, 3, 2)]))
                else:
                    painter.drawLine(points[2], points[3])
            return

        if atype == AnnotationType.HIGHLIGHT.value:
            fill = QColor(annot.color)
            fill.setAlphaF(0.35)
            painter.fillRect(QRectF(x, y, w, h), fill)
            painter.setPen(Qt.PenStyle.NoPen)

        elif atype == AnnotationType.UNDERLINE.value:
            pen2 = QPen(color, max(1, annot.line_width))
            painter.setPen(pen2)
            painter.drawLine(QPointF(x, y + h), QPointF(x + w, y + h))

        elif atype == AnnotationType.RECTANGLE.value:
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(x, y, w, h))

        elif atype == AnnotationType.ELLIPSE.value:
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(x, y, w, h))

        elif atype == AnnotationType.ARROW.value:
            self._draw_arrow(painter, QPointF(x, y), QPointF(x + w, y + h), color, annot.line_width)

        elif atype == AnnotationType.FREEHAND.value:
            if annot.points and len(annot.points) > 1:
                path = QPainterPath()
                pts = annot.points
                path.moveTo(pts[0]["x"] * z, pts[0]["y"] * z)
                for pt in pts[1:]:
                    path.lineTo(pt["x"] * z, pt["y"] * z)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(path)

        elif atype == AnnotationType.TEXT_NOTE.value:
            # 付箋アイコン
            icon_size = 24 * z
            fill = QColor(annot.color)
            fill.setAlphaF(0.9)
            painter.setBrush(QBrush(fill))
            painter.setPen(QPen(color.darker(130), 1))
            painter.drawRoundedRect(QRectF(x, y, icon_size, icon_size), 4, 4)
            painter.setPen(QPen(QColor(50, 50, 50), 1))
            painter.setFont(QFont("Arial", 10, QFont.Weight.Bold))
            painter.drawText(QRectF(x, y, icon_size, icon_size),
                             Qt.AlignmentFlag.AlignCenter, "✎")
            # テキストポップアップ（ホバー時は別途）

        elif atype == AnnotationType.TEXT_BOX.value:
            fill = QColor(255, 255, 255, 220)
            painter.setBrush(QBrush(fill))
            painter.setPen(QPen(color, 1))
            painter.drawRect(QRectF(x, y, w, h))
            painter.setPen(QPen(QColor(30, 30, 30), 1))
            font = QFont('Hiragino Sans')
            font.setPixelSize(max(1, round(annot.font_size * z)))
            painter.setFont(font)
            painter.drawText(QRectF(x + 4, y + 4, w - 8, h - 8),
                             Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft |
                             Qt.TextFlag.TextWordWrap, annot.text)

        elif atype == AnnotationType.STAMP.value:
            stamp_color = QColor(annot.color)
            stamp_color.setAlphaF(0.85)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(stamp_color, 3))
            painter.drawRect(QRectF(x, y, w, h))
            font = QFont("Hiragino Sans", max(12, int(h * 0.4 / z)))
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QPen(stamp_color, 2))
            painter.drawText(QRectF(x, y, w, h),
                             Qt.AlignmentFlag.AlignCenter, annot.text)

    def _draw_arrow(self, painter, start: QPointF, end: QPointF, color: QColor, lw: int):
        pen = QPen(color, lw)
        painter.setPen(pen)
        painter.drawLine(start, end)

        # 矢印の先端
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        length = math.sqrt(dx * dx + dy * dy)
        if length < 1:
            return
        ux, uy = dx / length, dy / length
        arrow_len = max(12, lw * 4)
        arrow_angle = 0.4

        p1 = QPointF(
            end.x() - arrow_len * (ux * math.cos(arrow_angle) - uy * math.sin(arrow_angle)),
            end.y() - arrow_len * (uy * math.cos(arrow_angle) + ux * math.sin(arrow_angle))
        )
        p2 = QPointF(
            end.x() - arrow_len * (ux * math.cos(arrow_angle) + uy * math.sin(arrow_angle)),
            end.y() - arrow_len * (uy * math.cos(arrow_angle) - ux * math.sin(arrow_angle))
        )
        painter.setBrush(QBrush(color))
        painter.drawPolygon(QPolygonF([end, p1, p2]))

    def _draw_selection_handles(self, painter: QPainter, annot: Annotation):
        z = self.zoom
        rect = (self._resizePreview if self._resize_handle is not None
                else QRectF(annot.x, annot.y, annot.width, annot.height))
        x, y = rect.x() * z, rect.y() * z
        w, h = rect.width() * z, rect.height() * z

        pen = QPen(QColor(0, 122, 255), 1.5, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(x - 3, y - 3, w + 6, h + 6))

        handle_size = 8
        handles = [
            (x - 3, y - 3), (x + w / 2 - 4, y - 3), (x + w + 3 - handle_size, y - 3),
            (x - 3, y + h / 2 - 4), (x + w + 3 - handle_size, y + h / 2 - 4),
            (x - 3, y + h + 3 - handle_size),
            (x + w / 2 - 4, y + h + 3 - handle_size),
            (x + w + 3 - handle_size, y + h + 3 - handle_size),
        ]
        painter.setBrush(QBrush(QColor(0, 122, 255)))
        painter.setPen(QPen(QColor(255, 255, 255), 1))
        for hx, hy in handles:
            painter.drawRect(QRectF(hx, hy, handle_size, handle_size))

    def _draw_preview(self, painter: QPainter):
        color = QColor(self.current_color)
        color.setAlphaF(0.6)
        pen = QPen(color, self.current_line_width)
        painter.setPen(pen)

        sp = self._start_pos
        cp = self._current_pos
        rect = QRectF(
            min(sp.x(), cp.x()), min(sp.y(), cp.y()),
            abs(cp.x() - sp.x()), abs(cp.y() - sp.y())
        )

        if self.tool_mode in (ToolMode.REGION, ToolMode.TEXT_SELECT):
            painter.setBrush(QColor(0, 122, 255, 40))
            painter.drawRect(rect)
        elif self.tool_mode == ToolMode.RECTANGLE:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect)
        elif self.tool_mode == ToolMode.ELLIPSE:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(rect)
        elif self.tool_mode == ToolMode.ARROW:
            self._draw_arrow(painter, sp, cp, color, self.current_line_width)
        elif self.tool_mode in (ToolMode.HIGHLIGHT, ToolMode.UNDERLINE, ToolMode.TEXT_BOX,
                                ToolMode.STAMP):
            fill = QColor(self.current_color)
            fill.setAlphaF(0.25)
            painter.fillRect(rect, fill)
            painter.drawRect(rect)
        elif self.tool_mode == ToolMode.FREEHAND:
            if len(self._freehand_points) > 1:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(self._freehandPath)

    # ─── マウスイベント ───────────────────────────────────────────────

    def mousePressEvent(self, event):
        pos = event.position()
        if event.button() == Qt.MouseButton.LeftButton:
            self.interactionStarted.emit()
            if self.tool_mode == ToolMode.SELECT:
                self._handle_select_press(pos)
            else:
                self._drawing = True
                self._start_pos = pos
                self._current_pos = pos
                self._freehand_points = [pos]
                self._freehandPath = QPainterPath(pos)
        elif event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(pos, event.globalPosition().toPoint())

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self.tool_mode == ToolMode.SELECT and self._resize_handle is not None:
            self._resizePreview = self.resizeRect(pos)
            self.update()
            return
        if self.tool_mode == ToolMode.SELECT and not self._drawing:
            handle = self.resizeHandleAt(pos)
            cursors = (Qt.CursorShape.SizeFDiagCursor,
                       Qt.CursorShape.SizeVerCursor,
                       Qt.CursorShape.SizeBDiagCursor,
                       Qt.CursorShape.SizeHorCursor,
                       Qt.CursorShape.SizeHorCursor,
                       Qt.CursorShape.SizeBDiagCursor,
                       Qt.CursorShape.SizeVerCursor,
                       Qt.CursorShape.SizeFDiagCursor)
            self.setCursor(cursors[handle] if handle is not None
                           else Qt.CursorShape.ArrowCursor)
        if self.tool_mode == ToolMode.SELECT and self._selected_annot and self._drawing:
            # ドラッグ移動
            z = self.zoom
            new_x = (pos.x() - self._drag_offset.x()) / z
            new_y = (pos.y() - self._drag_offset.y()) / z
            self._dragDelta = QPointF(
                (new_x - self._selected_annot.x) * z,
                (new_y - self._selected_annot.y) * z)

            self.update()
        elif self._drawing:
            self._current_pos = pos
            if self.tool_mode == ToolMode.FREEHAND:
                self._freehand_points.append(pos)
                self._freehandPath.lineTo(pos)
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.interactionFinished.emit()

        if self.tool_mode == ToolMode.SELECT:
            if self._resize_handle is not None:
                item = self._selected_annot
                old = self._resizeOriginal
                rect = self.resizeRect(event.position())
                sx = rect.width() / old.width() if old.width() else 1
                sy = rect.height() / old.height() if old.height() else 1
                for point in item.points:
                    point['x'] = rect.x() + (point['x'] - old.x()) * sx
                    point['y'] = rect.y() + (point['y'] - old.y()) * sy
                for quad in item.quads:
                    for point in quad:
                        point[0] = rect.x() + (point[0] - old.x()) * sx
                        point[1] = rect.y() + (point[1] - old.y()) * sy
                item.x, item.y = rect.x(), rect.y()
                item.width, item.height = rect.width(), rect.height()
                self._resize_handle = None
                self._drawing = False
                if rect != old and self.annot_store:
                    self.annot_store.update(item)
                self.update()
                return
            if self._selected_annot and self._drawing:
                # 移動確定
                item = self._selected_annot
                dx = self._dragDelta.x() / self.zoom
                dy = self._dragDelta.y() / self.zoom
                moved = bool(dx or dy)
                self._drawing = False
                self._dragDelta = QPointF()
                if moved:
                    item.x += dx
                    item.y += dy
                    for point in item.points:
                        point['x'] += dx
                        point['y'] += dy
                    for quad in item.quads:
                        for point in quad:
                            point[0] += dx
                            point[1] += dy
                if moved and self.annot_store:
                    self.annot_store.update(item)
                elif item.type == AnnotationType.TEXT_NOTE.value:
                    self.commentRequested.emit(item)
            self._drawing = False
            return

        if not self._drawing:
            return
        self._drawing = False

        pos = event.position()
        sp = self._start_pos
        z = self.zoom

        # 最小サイズチェック
        dx = abs(pos.x() - sp.x())
        dy = abs(pos.y() - sp.y())

        if self.tool_mode in (ToolMode.REGION, ToolMode.TEXT_SELECT):
            rect = QRectF(sp / z, pos / z).normalized()
            if self.tool_mode == ToolMode.REGION:
                if rect.width() > 1 and rect.height() > 1:
                    self.regionSelected.emit(rect)
            else:
                self.selectedWords = [w for w in self.words if rect.intersects(
                    QRectF(w[0], w[1], w[2] - w[0], w[3] - w[1]))]
                lines = {}
                for word in self.selectedWords:
                    lines.setdefault(tuple(word[5:7]), []).append(word[4])
                self.selectedText = '\n'.join(''.join(chars)
                                               for chars in lines.values())
                self.textSelected.emit(self.selectedText)
        elif self.tool_mode == ToolMode.TEXT_NOTE:
            self._create_text_note(sp)
        elif self.tool_mode == ToolMode.FREEHAND:
            if len(self._freehand_points) > 2:
                self._create_freehand()
        elif self.tool_mode == ToolMode.TEXT_BOX:
            if dx > 10 and dy > 10:
                self._create_text_box(sp, pos)
        elif self.tool_mode == ToolMode.STAMP:
            if dx > 10 and dy > 10:
                self._create_stamp(sp, pos)
        elif dx > 5 or dy > 5:
            self._create_shape(sp, pos)

        self._freehand_points = []
        self.update()

    def mouseDoubleClickEvent(self, event):
        pos = event.position()
        annot = self._find_annotation_at(pos)
        if annot:
            self._edit_annotation(annot)

    def resizeHandleAt(self, pos):
        item = self._selected_annot
        if not item or item.type == AnnotationType.TEXT_NOTE.value:
            return None
        rect = QRectF(item.x * self.zoom, item.y * self.zoom,
                      item.width * self.zoom, item.height * self.zoom)
        for index, point in enumerate((
                rect.topLeft(), QPointF(rect.center().x(), rect.top()),
                rect.topRight(), QPointF(rect.left(), rect.center().y()),
                QPointF(rect.right(), rect.center().y()), rect.bottomLeft(),
                QPointF(rect.center().x(), rect.bottom()), rect.bottomRight())):
            if QRectF(point.x() - 7, point.y() - 7, 14, 14).contains(pos):
                return index
        return None

    def resizeRect(self, pos):
        rect = QRectF(self._resizeOriginal)
        point = pos / self.zoom
        handle = self._resize_handle
        if handle in (0, 3, 5):
            rect.setLeft(min(point.x(), rect.right() - 4))
        if handle in (2, 4, 7):
            rect.setRight(max(point.x(), rect.left() + 4))
        if handle in (0, 1, 2):
            rect.setTop(min(point.y(), rect.bottom() - 4))
        if handle in (5, 6, 7):
            rect.setBottom(max(point.y(), rect.top() + 4))
        return rect

    def _handle_select_press(self, pos: QPointF):
        self._resize_handle = self.resizeHandleAt(pos)
        if self._resize_handle is not None:
            item = self._selected_annot
            self._resizeOriginal = QRectF(item.x, item.y, item.width, item.height)
            self._resizePreview = QRectF(self._resizeOriginal)
            self._drawing = True
            return
        annot = self._find_annotation_at(pos)
        if annot:
            self._selected_annot = annot
            self._drawing = True
            self._dragDelta = QPointF()
            z = self.zoom
            self._drag_offset = QPointF(
                pos.x() - annot.x * z,
                pos.y() - annot.y * z
            )
            self.annotation_selected.emit(annot)
        else:
            self._selected_annot = None
            self._drawing = False
            self.annotation_selected.emit(None)
        self.update()

    def _find_annotation_at(self, pos: QPointF) -> Annotation:
        z = self.zoom
        for annot in reversed(self.annotations):
            ax = annot.x * z
            ay = annot.y * z
            aw = annot.width * z
            ah = annot.height * z
            # TEXT_NOTE は小さいアイコン
            if annot.type == AnnotationType.TEXT_NOTE.value:
                aw = max(aw, 28)
                ah = max(ah, 28)
            rect = QRectF(ax, ay, aw, ah).normalized().adjusted(-4, -4, 4, 4)
            if rect.contains(pos):
                return annot
        return None

    def _create_text_note(self, pos: QPointF):
        z = self.zoom
        annot = Annotation(
            type=AnnotationType.TEXT_NOTE.value,
            page=self.page_num,
            x=pos.x() / z,
            y=pos.y() / z,
            width=24,
            height=24,
            color=self.current_color.name(),
            opacity=0.9,
            font_size=self.current_font_size,
            line_width=self.current_line_width,
        )
        self._add_annotation(annot)
        self.commentRequested.emit(annot)

    def _create_freehand(self):
        z = self.zoom
        pts = [{"x": p.x() / z, "y": p.y() / z} for p in self._freehand_points]
        xs = [p["x"] for p in pts]
        ys = [p["y"] for p in pts]
        annot = Annotation(
            type=AnnotationType.FREEHAND.value,
            page=self.page_num,
            x=min(xs), y=min(ys),
            width=max(xs) - min(xs),
            height=max(ys) - min(ys),
            color=self.current_color.name(),
            opacity=0.9,
            points=pts,
            line_width=self.current_line_width,
        )
        self._add_annotation(annot)

    def _create_shape(self, sp: QPointF, ep: QPointF):
        z = self.zoom
        x = min(sp.x(), ep.x()) / z
        y = min(sp.y(), ep.y()) / z
        w = abs(ep.x() - sp.x()) / z
        h = abs(ep.y() - sp.y()) / z

        type_map = {
            ToolMode.HIGHLIGHT: AnnotationType.HIGHLIGHT.value,
            ToolMode.UNDERLINE: AnnotationType.UNDERLINE.value,
            ToolMode.RECTANGLE: AnnotationType.RECTANGLE.value,
            ToolMode.ELLIPSE: AnnotationType.ELLIPSE.value,
            ToolMode.ARROW: AnnotationType.ARROW.value,
        }
        atype = type_map.get(self.tool_mode, AnnotationType.RECTANGLE.value)

        if self.tool_mode == ToolMode.ARROW:
            # 矢印は始点→終点
            x = sp.x() / z
            y = sp.y() / z
            w = (ep.x() - sp.x()) / z
            h = (ep.y() - sp.y()) / z

        annot = Annotation(
            type=atype,
            page=self.page_num,
            x=x, y=y, width=w, height=h,
            color=self.current_color.name(),
            opacity=0.8,
            line_width=self.current_line_width,
        )
        self._add_annotation(annot)

    def _create_text_box(self, sp: QPointF, ep: QPointF):
        text, ok = QInputDialog.getMultiLineText(
            self, "テキストボックス", "テキストを入力してください:", ""
        )
        if ok and text:
            z = self.zoom
            annot = Annotation(
                type=AnnotationType.TEXT_BOX.value,
                page=self.page_num,
                x=min(sp.x(), ep.x()) / z,
                y=min(sp.y(), ep.y()) / z,
                width=abs(ep.x() - sp.x()) / z,
                height=abs(ep.y() - sp.y()) / z,
                color=self.current_color.name(),
                opacity=0.9,
                text=text,
                font_size=self.current_font_size,
                line_width=1,
            )
            self._add_annotation(annot)

    def _create_stamp(self, sp: QPointF, ep: QPointF):
        stamps = ["承認", "却下", "確認済", "要修正", "重要", "Draft", "Approved", "Rejected"]
        stamp, ok = QInputDialog.getItem(
            self, "スタンプ", "スタンプを選択:", stamps, 0, False
        )
        if ok and stamp:
            z = self.zoom
            annot = Annotation(
                type=AnnotationType.STAMP.value,
                page=self.page_num,
                x=min(sp.x(), ep.x()) / z,
                y=min(sp.y(), ep.y()) / z,
                width=abs(ep.x() - sp.x()) / z,
                height=abs(ep.y() - sp.y()) / z,
                color=self.current_color.name(),
                opacity=0.85,
                text=stamp,
                font_size=self.current_font_size,
                line_width=3,
            )
            self._add_annotation(annot)

    def _add_annotation(self, annot: Annotation):
        self.annotations.append(annot)
        if self.annot_store:
            self.annot_store.add(annot)
        self.annotation_added.emit(annot)
        self.update()

    def _edit_annotation(self, annot: Annotation):
        if annot.type == AnnotationType.TEXT_NOTE.value:
            self.commentRequested.emit(annot)
            return
        if annot.type in (AnnotationType.TEXT_NOTE.value,
                          AnnotationType.TEXT_BOX.value,
                          AnnotationType.STAMP.value):
            text, ok = QInputDialog.getMultiLineText(
                self, "テキスト編集", "テキストを編集:", annot.text
            )
            if ok:
                annot.text = text
                if self.annot_store:
                    self.annot_store.update(annot)
                self.update()

    def _show_context_menu(self, pos: QPointF, global_pos: QPoint):
        annot = self._find_annotation_at(pos)
        menu = QMenu(self)

        if annot:
            self._selected_annot = annot
            self.update()

            edit_action = menu.addAction("✏️ テキスト編集")
            color_action = menu.addAction("🎨 色を変更")
            menu.addSeparator()
            delete_action = menu.addAction("🗑️ 削除")

            action = menu.exec(global_pos)
            if action == edit_action:
                self._edit_annotation(annot)
            elif action == color_action:
                color = QColorDialog.getColor(QColor(annot.color), self, "色を選択")
                if color.isValid():
                    annot.color = color.name()
                    if self.annot_store:
                        self.annot_store.update(annot)
                    self.update()
            elif action == delete_action:
                self.annotations.remove(annot)
                if self.annot_store:
                    self.annot_store.delete(annot.id)
                self._selected_annot = None
                self.annotation_deleted.emit(annot.id)
                self.update()
        else:
            paste_action = menu.addAction("ここに付箋を追加")
            action = menu.exec(global_pos)
            if action == paste_action:
                self.tool_mode = ToolMode.TEXT_NOTE
                self._create_text_note(pos)
                self.tool_mode = ToolMode.SELECT

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Delete or event.key() == Qt.Key.Key_Backspace:
            if self._selected_annot:
                annot = self._selected_annot
                if annot in self.annotations:
                    self.annotations.remove(annot)
                if self.annot_store:
                    self.annot_store.delete(annot.id)
                self._selected_annot = None
                self.annotation_deleted.emit(annot.id)
                self.update()
        super().keyPressEvent(event)
