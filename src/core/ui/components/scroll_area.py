from PyQt6.QtWidgets import QScrollArea, QWidget

from core.ui.theme import is_dark


def thin_scroll_area(content: QWidget) -> QScrollArea:
    """Transparent scroll area with a thin rounded scrollbar."""
    rgb = "255, 255, 255" if is_dark() else "0, 0, 0"
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setStyleSheet(f"""
        QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}
        QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; border: none; }}
        QScrollBar::handle:vertical {{ background: rgba({rgb}, 0.25); border-radius: 3px; min-height: 32px; margin: 0 1px; }}
        QScrollBar::handle:vertical:hover {{ background: rgba({rgb}, 0.45); }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; border: none; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    """)
    area.setWidget(content)
    return area
