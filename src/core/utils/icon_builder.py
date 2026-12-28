"""Draw the "name|glyph" icons of a config as PNG files, using the icon fonts installed on this PC."""

import filecmp
import hashlib
import logging
import os
import re
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QRawFont, QTransform

from core.utils.icon_label import BUNDLED_ICONS, USER_ICONS, resolve_icon

FONT_FAMILIES = ("Segoe Fluent Icons", "Segoe MDL2 Assets", "JetBrainsMono Nerd Font", "JetBrainsMono NFP")
SIZE = 128
PADDING = 0.08
# notifications.png drawn from U+F2A5, which is a logo and not a bell
WRONG_ICONS = {"notifications": ("444a9954f803c998956a5f5e41864cc51fc07c2d88a40f58add0dfbdd6d06159", "\uea8f")}

_SPAN = re.compile(r"<span[^>]*>\s*([\w\-. ]{1,60}?)(?::\d{1,3})?\|([^<]+?)</span>")
_WHOLE = re.compile(r"^\s*([\w\-. ]{1,60}?)(?::\d{1,3})?\|(.+)$", re.DOTALL)


def collect_icons(node: Any, icons: dict[str, str] | None = None) -> dict[str, str]:
    """Every name|glyph pair found anywhere in a loaded config."""
    icons = {} if icons is None else icons
    if isinstance(node, dict):
        for value in node.values():
            collect_icons(value, icons)
    elif isinstance(node, list):
        for value in node:
            collect_icons(value, icons)
    elif isinstance(node, str):
        found = _SPAN.findall(node)
        if not found and (match := _WHOLE.match(node)):
            found = [(match[1], match[2])]
        for name, glyph in found:
            # YAML escapes such as "\uDB80\uDF41" arrive as two halves of one character
            glyph = glyph.strip().encode("utf-16", "surrogatepass").decode("utf-16", "replace")
            if glyph and ord(glyph[0]) >= 0xE000:
                icons.setdefault(os.path.splitext(name.strip())[0], glyph)
    return icons


def render_glyph(glyph: str, families: tuple[str, ...] = FONT_FAMILIES) -> QImage | None:
    """White glyph, centred on a transparent square. None if no font here has it."""
    for family in families:
        font = QFont(family)
        font.setPixelSize(SIZE)
        raw = QRawFont.fromFont(font)
        # Qt substitutes another font for a missing family, so check what we really got
        if raw.familyName().lower() != family.lower() or not raw.supportsCharacter(ord(glyph[0])):
            continue
        path = raw.pathForGlyph(raw.glyphIndexesForString(glyph[0])[0])
        box = path.boundingRect()
        if box.isEmpty():
            continue
        scale = SIZE * (1 - 2 * PADDING) / max(box.width(), box.height())
        transform = QTransform().translate(SIZE / 2, SIZE / 2).scale(scale, scale)
        transform.translate(-box.center().x(), -box.center().y())
        image = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillPath(transform.map(path), QColor("white"))
        painter.end()
        return image
    return None


def _untouched(target: str, name: str) -> bool:
    """True if the file is missing or still the bundled copy, so it is safe to replace."""
    if not os.path.exists(target):
        return True
    bundled = os.path.join(BUNDLED_ICONS, f"{name}.png")
    return os.path.isfile(bundled) and filecmp.cmp(target, bundled, shallow=False)


def build_icons(config: Any, families: tuple[str, ...] = FONT_FAMILIES) -> int:
    """Create the config's icons in <config dir>/icons. Images you replaced are left alone."""
    built = 0
    try:
        os.makedirs(USER_ICONS, exist_ok=True)
        for name, glyph in collect_icons(config).items():
            target = os.path.join(USER_ICONS, f"{name}.png")
            if _untouched(target, name) and (image := render_glyph(glyph, families)) is not None:
                built += image.save(target, "PNG")
    except Exception:
        logging.warning("Could not build the icons", exc_info=True)
    resolve_icon.cache_clear()
    return built


def repair_wrong_icons(families: tuple[str, ...] = FONT_FAMILIES) -> None:
    """Replace icons that earlier builds drew from the wrong glyph."""
    for name, (digest, glyph) in WRONG_ICONS.items():
        target = os.path.join(USER_ICONS, f"{name}.png")
        try:
            with open(target, "rb") as f:
                if hashlib.sha256(f.read()).hexdigest() != digest:
                    continue
            image = render_glyph(glyph, families)
            if image is None or not image.save(target, "PNG"):
                os.remove(target)  # the bundled bell is used instead
        except FileNotFoundError:
            continue
        except OSError:
            logging.warning("Could not repair the %s icon", name, exc_info=True)
    resolve_icon.cache_clear()
