from collections.abc import Iterable, Sequence
from typing import Protocol, override

from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, Qt
from PyQt6.QtGui import (
    QBrush,
    QCloseEvent,
    QColor,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PyQt6.QtWidgets import QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from core.utils.tooltip import set_tooltip
from core.utils.utilities import PopupWidget, refresh_widget_style

# Width of the arrow strip on the popup's right edge (only added when a side panel is attached)
SIDE_PANEL_STRIP_WIDTH = 18


def side_for_panel(main_x: int, main_width: int, needed: int, screen_left: int, screen_right: int) -> str:
    """'right' if the panel fits there, otherwise the side with more room."""
    room_right = screen_right - (main_x + main_width)
    if room_right >= needed:
        return "right"
    return "left" if main_x - screen_left > room_right else "right"


class PinnablePopup(PopupWidget):
    """Popup that can be pinned to stay open and draggable when pinned."""

    def __init__(
        self,
        parent: QWidget,
        blur: bool = False,
        round_corners: bool = False,
        round_corners_type: str = "normal",
        border_color: str = "None",
    ):
        super().__init__(
            parent,
            blur=blur,
            round_corners=round_corners,
            round_corners_type=round_corners_type,
            border_color=border_color,
        )
        self.is_pinned = False
        self._drag_pos: QPoint | None = None
        self.graph: GraphWidget | None = None
        self.stat_labels: dict[str, QLabel] = {}
        self._side_panel: QWidget | None = None
        self._side_arrow: QPushButton | None = None
        self._side_layout: QVBoxLayout | None = None
        self._side_panel_width = 0
        self._side_icons = ("\u203a", "\u2039")
        self._side_open = False
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint
        )

    @override
    def event(self, a0: QEvent | None) -> bool:
        if a0 is not None and a0.type() == QEvent.Type.WindowDeactivate:
            if self.is_pinned:
                return True
            self.hide_animated()
            return True
        return super().event(a0)

    @override
    def mousePressEvent(self, a0: QMouseEvent | None) -> None:
        if a0 is not None and self.is_pinned and a0.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = a0.globalPosition().toPoint() - self.frameGeometry().topLeft()
            a0.accept()
        else:
            super().mousePressEvent(a0)

    @override
    def mouseMoveEvent(self, a0: QMouseEvent | None) -> None:
        if (
            a0 is not None
            and self.is_pinned
            and self._drag_pos is not None
            and a0.buttons() & Qt.MouseButton.LeftButton
        ):
            self.move(a0.globalPosition().toPoint() - self._drag_pos)
            a0.accept()
        else:
            super().mouseMoveEvent(a0)

    @override
    def mouseReleaseEvent(self, a0: QMouseEvent | None) -> None:
        if a0 is not None and self.is_pinned and a0.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = None
            a0.accept()
        else:
            super().mouseReleaseEvent(a0)

    @override
    def eventFilter(self, a0: QObject | None, a1: QEvent | None) -> bool:
        if self.is_pinned:
            return False
        return super().eventFilter(a0, a1)

    def attach_side_panel(
        self,
        panel: QWidget,
        layout: QVBoxLayout,
        panel_width: int,
        open_icon: str = "\u203a",
        close_icon: str = "\u2039",
    ) -> None:
        """Add a collapsible panel beside the popup, opened by an arrow strip on whichever side has room.

        The popup's own layout keeps its width: a right margin makes room for the strip (and for the panel
        while it is open), and the arrow and panel are placed by hand next to it.
        """
        self._side_panel = panel
        self._side_layout = layout
        self._side_panel_width = panel_width
        self._side_icons = (open_icon, close_icon)
        self._side = "right"
        panel.setParent(self)
        panel.hide()
        arrow = QPushButton(open_icon, self)
        arrow.setProperty("class", "side-arrow")
        arrow.setCursor(Qt.CursorShape.PointingHandCursor)
        arrow.clicked.connect(self.toggle_side_panel)
        set_tooltip(arrow, "Show details")
        self._side_arrow = arrow
        layout.setContentsMargins(0, 0, SIDE_PANEL_STRIP_WIDTH, 0)

    def _main_geometry(self) -> tuple[int, int]:
        """Screen x and width of the popup's own content, without the arrow strip and panel."""
        extra = SIDE_PANEL_STRIP_WIDTH + (self._side_panel_width if self._side_open else 0)
        left_extra = extra if self._side == "left" else 0
        return self.x() + left_extra, max(0, self.width() - extra)

    def _apply_side(self, side: str, opened: bool, main_x: int, main_width: int) -> None:
        """Lay the popup out for this side and state, keeping its own content where it is on screen."""
        if self._side_panel is None or self._side_layout is None or self._side_arrow is None:
            return
        self._side, self._side_open = side, opened
        extra = SIDE_PANEL_STRIP_WIDTH + (self._side_panel_width if opened else 0)
        left = extra if side == "left" else 0
        self._side_layout.setContentsMargins(left, 0, extra - left, 0)
        # Re-run the layout now: it sets the popup's minimum width, and a resize would be held at the old one
        self._side_layout.invalidate()
        self._side_layout.activate()
        closed_icon, open_icon = self._side_icons if side == "right" else self._side_icons[::-1]
        self._side_arrow.setText(open_icon if opened else closed_icon)
        set_tooltip(self._side_arrow, "Hide details" if opened else "Show details")
        self._side_panel.setVisible(opened)
        # Stylesheets cap these popups (max-width) on both the window and its background frame,
        # which would squeeze the panel into the popup instead of widening it
        for widget in (self, self._popup_content):
            widget.ensurePolished()
            widget.setMinimumWidth(main_width + extra)
            widget.setMaximumWidth(main_width + extra)
        self.setGeometry(main_x - left, self.y(), main_width + extra, self.height())
        self._relayout_side()

    def choose_side(self) -> None:
        if self._side_panel is None or self._side_open:
            return
        main_x, main_width = self._main_geometry()
        screen = QApplication.screenAt(QPoint(main_x + main_width // 2, self.y())) or self.screen()
        area = screen.geometry()
        needed = SIDE_PANEL_STRIP_WIDTH + self._side_panel_width
        side = side_for_panel(main_x, main_width, needed, area.left(), area.right() + 1)
        self._apply_side(side, False, main_x, main_width)

    def toggle_side_panel(self) -> None:
        if self._side_panel is None:
            return
        if not self._side_open:
            self.choose_side()  # the popup may have been dragged since it opened
        main_x, main_width = self._main_geometry()
        self._apply_side(self._side, not self._side_open, main_x, main_width)

    def _relayout_side(self) -> None:
        if self._side_panel is None or self._side_arrow is None:
            return
        panel_width = self._side_panel_width if self._side_open else 0
        main_width = max(0, self.width() - SIDE_PANEL_STRIP_WIDTH - panel_width)
        strip = SIDE_PANEL_STRIP_WIDTH
        if self._side == "right":
            arrow_x, panel_x = main_width, main_width + strip
        else:
            arrow_x, panel_x = panel_width, 0
        self._side_arrow.setGeometry(arrow_x, 0, strip, self.height())
        self._side_panel.setGeometry(panel_x, 0, panel_width, self.height())
        self._side_arrow.raise_()

    @override
    def resizeEvent(self, a0: QResizeEvent | None) -> None:
        super().resizeEvent(a0)
        self._relayout_side()

    @override
    def closeEvent(self, a0: QCloseEvent | None) -> None:
        if self.is_pinned:
            if a0 is not None:
                a0.accept()
            return
        super().closeEvent(a0)


class GraphWidget(QFrame):
    """Rolling area chart for percentage-based history data (0-100)."""

    STROKE_WIDTH = 2
    FILL_TOP_OPACITY = 100
    FILL_BOTTOM_OPACITY = 10
    SPLINE_TENSION = 0.2
    GRID_CELL_SIZE = 16

    def __init__(self, css_class: str = "graph", show_grid: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self._data: list[float] = []
        self._line_path: QPainterPath | None = None
        self._fill_path: QPainterPath | None = None
        self._show_grid = show_grid
        self.setMinimumHeight(20)
        self.setProperty("class", css_class)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # Hidden style proxy its CSS 'color' drives grid line color
        self._grid_proxy = QFrame(self)
        self._grid_proxy.setProperty("class", f"{css_class}-grid")
        self._grid_proxy.setFixedSize(0, 0)

    def set_data(self, data: list[float]) -> None:
        self._data = data
        self._rebuild_paths()
        self.update()

    @override
    def resizeEvent(self, a0: QResizeEvent | None) -> None:
        super().resizeEvent(a0)
        self._rebuild_paths()

    def _rebuild_paths(self) -> None:
        self._line_path = None
        self._fill_path = None
        if not self._data:
            return
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        pad = self.STROKE_WIDTH / 2
        chart_h = h - pad * 2
        n = len(self._data)
        x_step = w / (n - 1) if n > 1 else w
        pts: list[QPointF] = []
        for i, val in enumerate(self._data):
            frac = max(0.0, min(val / 100.0, 1.0))
            pts.append(QPointF(i * x_step, pad + chart_h * (1.0 - frac)))
        if len(pts) < 2:
            return
        line_path = self._build_smooth_path(pts)
        fill_path = QPainterPath()
        fill_path.moveTo(pts[0].x(), h)
        fill_path.lineTo(pts[0])
        fill_path.connectPath(line_path)
        fill_path.lineTo(pts[-1].x(), h)
        fill_path.closeSubpath()
        self._line_path = line_path
        self._fill_path = fill_path

    @staticmethod
    def _build_smooth_path(pts: list[QPointF]) -> QPainterPath:
        path = QPainterPath()
        path.moveTo(pts[0])
        tension = GraphWidget.SPLINE_TENSION
        if tension == 0 or len(pts) == 2:
            for i in range(1, len(pts)):
                path.lineTo(pts[i])
            return path
        last = len(pts) - 1
        for i in range(last):
            p0 = pts[max(0, i - 1)]
            p1 = pts[i]
            p2 = pts[i + 1]
            p3 = pts[min(last, i + 2)]
            cp1_x = p1.x() + (p2.x() - p0.x()) * tension
            cp1_y = p1.y() + (p2.y() - p0.y()) * tension
            cp2_x = p2.x() - (p3.x() - p1.x()) * tension
            cp2_y = p2.y() - (p3.y() - p1.y()) * tension
            lo = min(p1.y(), p2.y())
            hi = max(p1.y(), p2.y())
            cp1_y = max(lo, min(cp1_y, hi))
            cp2_y = max(lo, min(cp2_y, hi))
            path.cubicTo(cp1_x, cp1_y, cp2_x, cp2_y, p2.x(), p2.y())
        return path

    @override
    def paintEvent(self, a0: QPaintEvent | None) -> None:
        super().paintEvent(a0)
        if self._line_path is None or self._fill_path is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.ensurePolished()
        line_color = self.palette().color(self.foregroundRole())
        h = self.height()
        w = self.width()
        # Square grid (anchored to bottom-right so edges align cleanly)
        if self._show_grid:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            self._grid_proxy.ensurePolished()
            grid_color = self._grid_proxy.palette().color(self._grid_proxy.foregroundRole())
            if not grid_color.isValid() or grid_color == QColor(0, 0, 0):
                grid_color = QColor(line_color)
                grid_color.setAlpha(30)
            painter.setPen(QPen(grid_color, 1))
            cell = self.GRID_CELL_SIZE
            last_x = w - 1
            last_y = h - 1
            # Horizontal lines (bottom to top)
            y = last_y
            while y >= 0:
                painter.drawLine(0, int(y), last_x, int(y))
                y -= cell
            if int(y + cell) > 0:
                painter.drawLine(0, 0, last_x, 0)
            # Vertical lines (right to left)
            x = last_x
            while x >= 0:
                painter.drawLine(int(x), 0, int(x), last_y)
                x -= cell
            if int(x + cell) > 0:
                painter.drawLine(0, 0, 0, last_y)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Fill gradient
        gradient = QLinearGradient(0, 0, 0, h)
        fill_top = QColor(line_color)
        fill_top.setAlpha(self.FILL_TOP_OPACITY)
        fill_bottom = QColor(line_color)
        fill_bottom.setAlpha(self.FILL_BOTTOM_OPACITY)
        gradient.setColorAt(0, fill_top)
        gradient.setColorAt(1, fill_bottom)
        painter.setBrush(QBrush(gradient))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(self._fill_path)
        # Stroke line
        pen = QPen(line_color, self.STROKE_WIDTH)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        pen.setJoinStyle(Qt.PenJoinStyle.BevelJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(self._line_path)


class StatPopupMenuConfig(Protocol):
    @property
    def blur(self) -> bool: ...
    @property
    def round_corners(self) -> bool: ...
    @property
    def round_corners_type(self) -> str: ...
    @property
    def border_color(self) -> str: ...
    @property
    def alignment(self) -> str: ...
    @property
    def direction(self) -> str: ...
    @property
    def offset_left(self) -> int: ...
    @property
    def offset_top(self) -> int: ...
    @property
    def show_graph(self) -> bool: ...
    @property
    def show_graph_grid(self) -> bool: ...
    @property
    def pin_icon(self) -> str: ...
    @property
    def unpin_icon(self) -> str: ...


type StatRow = tuple[str | None, str, str, str | None, str, str]


def build_stat_popup(
    parent: QWidget,
    menu_config: StatPopupMenuConfig,
    popup_class_name: str,
    title: str,
    history: Iterable[float],
    stat_rows: Sequence[StatRow],
    graph_class: str = "graph",
    side_panel: QWidget | None = None,
    side_panel_width: int = 330,
) -> PinnablePopup:

    popup = PinnablePopup(
        parent,
        blur=menu_config.blur,
        round_corners=menu_config.round_corners,
        round_corners_type=menu_config.round_corners_type,
        border_color=menu_config.border_color,
    )
    popup.setProperty("class", popup_class_name)
    layout = QVBoxLayout(popup)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)

    header = QFrame()
    header.setProperty("class", "header")
    header_layout = QHBoxLayout(header)
    header_layout.setContentsMargins(0, 0, 0, 0)
    header_layout.setSpacing(0)
    title_label = QLabel(title)
    title_label.setProperty("class", "text")
    header_layout.addWidget(title_label)
    header_layout.addStretch()

    pin_icon = menu_config.pin_icon
    unpin_icon = menu_config.unpin_icon
    pin_btn = QPushButton(pin_icon)
    pin_btn.setCheckable(True)
    pin_btn.setProperty("class", "pin-btn")
    set_tooltip(pin_btn, "Pin this window")

    def on_pin_toggled(checked: bool):
        pin_btn.setText(unpin_icon if checked else pin_icon)
        pin_btn.setProperty("class", "pin-btn pinned" if checked else "pin-btn")
        set_tooltip(pin_btn, "Pin this window" if not checked else "Unpin this window")
        refresh_widget_style(pin_btn)
        popup.is_pinned = checked

    pin_btn.toggled.connect(on_pin_toggled)
    header_layout.addWidget(pin_btn)
    layout.addWidget(header)

    if menu_config.show_graph:
        graph_container = QFrame()
        graph_container.setProperty("class", "graph-container")
        graph_layout = QVBoxLayout(graph_container)
        graph_layout.setContentsMargins(0, 0, 0, 0)
        graph_layout.setSpacing(0)
        graph = GraphWidget(
            graph_class,
            show_grid=menu_config.show_graph_grid,
        )
        graph_layout.addWidget(graph)
        layout.addWidget(graph_container)
        popup.graph = graph
        history_values = list(history)
        if history_values:
            graph.set_data(history_values)

    stats_frame = QFrame()
    stats_frame.setProperty("class", "stats")
    grid = QGridLayout(stats_frame)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setSpacing(0)

    stat_labels: dict[str, QLabel] = {}
    for i, (left_header, left_key, left_value, right_header, right_key, right_value) in enumerate(stat_rows):
        for col, (header_text, key, value, is_right) in enumerate(
            [
                (left_header, left_key, left_value, False),
                (right_header, right_key, right_value, True),
            ]
        ):
            if header_text is None:
                continue
            align = Qt.AlignmentFlag.AlignRight if is_right else Qt.AlignmentFlag.AlignLeft
            item = QFrame()
            item.setProperty("class", "stat-item")
            item_layout = QVBoxLayout(item)
            item_layout.setContentsMargins(0, 0, 0, 0)
            item_layout.setSpacing(0)
            header_label = QLabel(header_text)
            header_label.setProperty("class", "stat-label")
            header_label.setAlignment(align)
            value_label = QLabel(value)
            value_label.setProperty("class", "stat-value")
            value_label.setAlignment(align)
            item_layout.addWidget(header_label)
            item_layout.addWidget(value_label)
            grid.addWidget(item, i, col)
            stat_labels[key] = value_label

    layout.addWidget(stats_frame)
    popup.stat_labels = stat_labels

    if side_panel is not None:
        popup.attach_side_panel(side_panel, layout, side_panel_width)

    popup.adjustSize()
    popup._relayout_side()
    popup.setPosition(
        alignment=menu_config.alignment,
        direction=menu_config.direction,
        offset_left=menu_config.offset_left,
        offset_top=menu_config.offset_top,
    )
    popup.choose_side()
    return popup
