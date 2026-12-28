"""QLabel that can show an image file instead of an icon glyph.

Put image files in ``assets/icons`` (next to the YALCSB sources) or in
``<config dir>/icons`` and use the file name where you would normally put a glyph.
Add ``|`` and the original glyph to use it when the image file is missing:

    label: "<span>home|\\uE8A9</span> {title}"
    label: "<span>battery.png|\\uEBA6</span>"    # extension optional (svg, png, ico, webp, jpg)
    label: "<span>wifi:20|\\uE701</span>"        # optional ":size" in pixels (default: font size)
    label: "<span>home</span>"                  # no fallback: shows the text "home" if no file

Anything that is not a file name found in those folders is shown as normal text,
so existing glyph icons keep working.

Widgets that refill ``{icon}`` on every update pass the text with its ``<span>`` wrapper still
attached, so a lone ``<span ...>...</span>`` around the whole text is stripped before parsing.
"""

import logging
import os
import re
import shutil
from functools import lru_cache

from PyQt6.QtCore import QEvent, QRectF, QSize, Qt
from PyQt6.QtGui import QIcon, QImage, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QAbstractButton, QLabel

from settings import DEFAULT_CONFIG_DIRECTORY, SCRIPT_PATH

BUNDLED_ICONS = os.path.join(SCRIPT_PATH, "assets", "icons")
USER_ICONS = os.path.join(DEFAULT_CONFIG_DIRECTORY, "icons")
# The user's folder wins, so replacing a file there changes the icon
ICON_DIRECTORIES = (USER_ICONS, BUNDLED_ICONS)
ICON_EXTENSIONS = (".svg", ".png", ".ico", ".webp", ".jpg", ".jpeg")
# name[:size][|fallback]  (glyphs are private-use characters, so they never match the name part)
_SPEC = re.compile(r"^(?P<name>[\w\-. ]{1,60}?)(?::(?P<size>\d{1,3}))?(?:\|(?P<fallback>.*))?$", re.DOTALL)
# A single <span ...>...</span> wrapping the whole text (what widgets pass on each update)
_SPAN = re.compile(r"^\s*<span[^>]*>(.*?)</span>\s*$", re.DOTALL)


def seed_user_icons() -> None:
    """Create <config dir>/icons and copy in the bundled icons that are not there yet."""
    try:
        os.makedirs(USER_ICONS, exist_ok=True)
        for name in os.listdir(BUNDLED_ICONS):
            target = os.path.join(USER_ICONS, name)
            if name.lower().endswith(ICON_EXTENSIONS) and not os.path.exists(target):
                shutil.copyfile(os.path.join(BUNDLED_ICONS, name), target)
    except OSError:
        logging.warning("Could not set up the icons folder", exc_info=True)


@lru_cache(maxsize=512)
def resolve_icon(text: str) -> tuple[str | None, int | None, str | None] | None:
    """Parse an icon spec.

    Returns (path, size, fallback) where path is None if no image file was found,
    or None if ``text`` is not an icon spec (so it should be shown as plain text).
    """
    match = _SPEC.match(text.strip())
    if not match:
        return None
    name = match.group("name").strip()
    size = int(match.group("size")) if match.group("size") else None
    fallback = match.group("fallback")
    if name:
        has_ext = os.path.splitext(name)[1].lower() in ICON_EXTENSIONS
        names = [name] if has_ext else [name + ext for ext in ICON_EXTENSIONS]
        for directory in ICON_DIRECTORIES:
            for candidate in names:
                path = os.path.join(directory, candidate)
                if os.path.isfile(path):
                    return path, size, fallback
    # No image found: only an explicit fallback makes this an icon spec
    return (None, size, fallback) if fallback is not None else None


def render_icon(path: str, height: int, dpr: float) -> QPixmap:
    """Render an image file to a pixmap of the given logical height, crisp on HiDPI."""
    target_h = max(1, round(height * dpr))
    if path.lower().endswith(".svg"):
        renderer = QSvgRenderer(path)
        if not renderer.isValid():
            return QPixmap()
        default = renderer.defaultSize()
        ratio = default.width() / default.height() if default.height() else 1.0
        target_w = max(1, round(target_h * ratio))
        image = QImage(target_w, target_h, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter, QRectF(0, 0, target_w, target_h))
        painter.end()
        pixmap = QPixmap.fromImage(image)
    else:
        pixmap = QPixmap(path)
        if pixmap.isNull():
            return pixmap
        pixmap = pixmap.scaledToHeight(target_h, Qt.TransformationMode.SmoothTransformation)
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


def set_button_icon(button: QAbstractButton, text: str) -> None:
    """setText for buttons that also understands "name|glyph" image icons."""
    spec = resolve_icon(text)
    if spec is not None and spec[0] is not None:
        path, size, _ = spec
        button.ensurePolished()
        size = size or max(button.fontInfo().pixelSize(), 12)
        pixmap = render_icon(path, size, button.devicePixelRatioF())
        if not pixmap.isNull():
            button.setText("")
            button.setIcon(QIcon(pixmap))
            button.setIconSize(QSize(size, size))
            return
    button.setIcon(QIcon())
    button.setText(text if spec is None or spec[2] is None else spec[2])


class IconLabel(QLabel):
    """Icon label: shows an image if its text names an icon file, otherwise the fallback glyph or plain text."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._icon: tuple[str, int | None, str | None] | None = None
        self.setText(text)

    def setText(self, a0: str | None) -> None:
        text = a0 or ""
        wrapped = _SPAN.match(text)
        if wrapped:
            text = wrapped.group(1)
        self._icon = None
        spec = resolve_icon(text)
        if spec is None:
            super().setText(text)
            return
        path, size, fallback = spec
        if path is None:
            super().setText(fallback or "")
            return
        self._icon = (path, size, fallback)
        super().setText("")
        self._apply_icon()

    def _apply_icon(self) -> None:
        if self._icon is None:
            return
        path, size, fallback = self._icon
        # Default size follows the label's font (set via the stylesheet, e.g. font-size on .icon)
        height = size or self.fontMetrics().height()
        pixmap = render_icon(path, height, self.devicePixelRatioF())
        if pixmap.isNull():
            # Unreadable image: use the original glyph if there is one
            self._icon = None
            super().setText(fallback if fallback is not None else os.path.basename(path))
        else:
            self.setPixmap(pixmap)

    def event(self, a0: QEvent | None) -> bool:
        # The stylesheet font is applied after creation, so re-render when it arrives
        if a0 is not None and self._icon is not None and a0.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            result = super().event(a0)
            self._apply_icon()
            return result
        return super().event(a0)
