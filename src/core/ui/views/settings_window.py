"""Small built-in settings window. Only the controls you change are written to the config."""

import logging
from collections.abc import Callable
from os import path
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget

from core.setup.config_editor import CPU, HOME, MEMORY, QUICK_LAUNCH, ConfigEditor
from core.ui.components.button import Button
from core.ui.components.card import Card
from core.ui.components.dropdown import DropDown
from core.ui.components.scroll_area import thin_scroll_area
from core.ui.components.text_block import TextBlock
from core.ui.components.toggle_switch import ToggleSwitchWithLabel
from core.ui.views.view_base import ViewBase
from core.utils.win32.backdrop import is_blur_type_supported
from settings import APP_NAME, DEFAULT_CONFIG_DIRECTORY, DEFAULT_CONFIG_FILENAME, DEFAULT_STYLES_FILENAME


class SettingsWindow(ViewBase, QDialog):
    def __init__(self, on_saved: Callable[[], object]) -> None:
        super().__init__()
        self._on_saved = on_saved
        self._editor = ConfigEditor(
            path.join(DEFAULT_CONFIG_DIRECTORY, DEFAULT_CONFIG_FILENAME),
            path.join(DEFAULT_CONFIG_DIRECTORY, DEFAULT_STYLES_FILENAME),
        )
        self._changes: dict[str, Callable[[], None]] = {}
        self.setWindowTitle(f"{APP_NAME} Settings")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(720, 600)
        self.build_view()
        self.build_app_icon()

        content = QWidget()
        self._rows = QVBoxLayout(content)
        self._rows.setContentsMargins(0, 0, 8, 0)
        self._rows.setSpacing(4)
        self._add_bar_rows()
        self._add_feature_rows()
        self._add_widget_rows()
        self._rows.addStretch()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 16, 16)
        layout.addWidget(thin_scroll_area(content), 1)
        self._status = TextBlock("", variant="caption")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)
        buttons = QHBoxLayout()
        buttons.addStretch()
        close = Button("Close")
        close.clicked.connect(self.close)
        save = Button("Save", variant="accent")
        save.clicked.connect(self._save)
        buttons.addWidget(close)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    # rows

    def _section(self, title: str) -> None:
        self._rows.addSpacing(8)
        self._rows.addWidget(TextBlock(title, variant="body-strong"))

    def _row(self, title: str, control: QWidget) -> None:
        card = Card()
        layout = QHBoxLayout(card)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.addWidget(TextBlock(title, variant="body-strong"))
        layout.addStretch()
        layout.addWidget(control)
        self._rows.addWidget(card)

    def _toggle(self, key: str, title: str, value: bool, apply: Callable[[bool], None]) -> None:
        toggle = ToggleSwitchWithLabel(on_text="On", off_text="Off", checked=value)
        toggle.toggled.connect(lambda on: self._changes.__setitem__(key, lambda: apply(on)))
        self._row(title, toggle)

    def _choice(
        self,
        key: str,
        title: str,
        value: Any,
        items: list[tuple[Any, str]],
        apply: Callable[[Any], None],
        disabled: set[str] | None = None,
    ) -> None:
        if value not in [v for v, _ in items]:
            items = [(value, str(value)), *items]  # keep a hand-written value selectable
        values = {str(v): v for v, _ in items}
        dropdown = DropDown(items=[(str(v), label) for v, label in items])
        dropdown.set_current(str(value))
        if disabled:
            dropdown.set_disabled_items(disabled)
        dropdown.currentChanged.connect(
            lambda chosen: self._changes.__setitem__(key, lambda: apply(values[chosen]))
        )
        self._row(title, dropdown)

    def _add_bar_rows(self) -> None:
        editor = self._editor
        bar = editor.bars[0]
        blur = bar.get("blur_effect") or {}
        self._section("Bar")
        self._choice(
            "position",
            "Position",
            (bar.get("alignment") or {}).get("position", "top"),
            [("top", "Top"), ("bottom", "Bottom")],
            editor.set_bar_position,
        )
        self._toggle("blur", "Blur effect", blur.get("enabled", False), lambda v: editor.set_blur("enabled", v))
        self._choice(
            "blur_type",
            "Blur type",
            blur.get("blur_type", "blur"),
            [("blur", "Blur behind"), ("acrylic", "Acrylic")],
            lambda v: editor.set_blur("blur_type", v),
            disabled={k for k in ("blur", "acrylic") if not is_blur_type_supported(k)},
        )

    def _add_feature_rows(self) -> None:
        editor = self._editor
        self._section("Features")
        if monitors := editor.widgets_of_type(CPU) + editor.widgets_of_type(MEMORY):
            menu = monitors[0].get("menu") or {}
            self._toggle(
                "panel",
                "Process panel",
                menu.get("process_panel", True),
                lambda v: editor.set_process("process_panel", v),
            )
            self._choice(
                "count",
                "Processes shown",
                menu.get("process_count", 10),
                [(n, str(n)) for n in (5, 10, 15, 20)],
                lambda v: editor.set_process("process_count", v),
            )
            self._choice(
                "refresh",
                "Process refresh",
                menu.get("process_refresh", 2000),
                [(1000, "1 second"), (2000, "2 seconds"), (5000, "5 seconds")],
                lambda v: editor.set_process("process_refresh", v),
            )
            self._toggle(
                "confirm",
                "Confirm before ending a process",
                menu.get("process_confirm_kill", True),
                lambda v: editor.set_process("process_confirm_kill", v),
            )
        if launchers := editor.widgets_of_type(QUICK_LAUNCH):
            search = (launchers[0].get("providers") or {}).get("universal_search") or {}
            self._toggle("search", "Universal search", search.get("enabled", False), editor.set_universal_search)
            self._choice(
                "submit",
                "Quick Launch button",
                str(launchers[0].get("submit_icon", "\ue751")).replace("\ue71E", "\ue71e"),
                [("\ue751", "Default"), ("\ue72a", "Arrow"), ("search|\ue71e", "Magnifier")],
                editor.set_submit_icon,
            )
        if homes := editor.widgets_of_type(HOME):
            size = next((h.get("icon_size", 16) for h in homes if h.get("icons")), 0)
            self._choice(
                "home",
                "Home menu icons",
                size,
                [(0, "Off"), (16, "Small"), (20, "Medium"), (24, "Large")],
                editor.set_home_icons,
            )

    def _add_widget_rows(self) -> None:
        editor = self._editor
        self._section("Widgets")
        for name in editor.widget_names():
            self._toggle(
                f"widget:{name}",
                name.replace("_", " ").capitalize(),
                editor.is_on_bar(name),
                lambda on, n=name: editor.set_on_bar(n, on),
            )

    def _save(self) -> None:
        if not self._changes:
            self._status.setText("Nothing to save.")
            return
        try:
            for apply in self._changes.values():
                apply()
            self._editor.save()
        except Exception as exc:
            logging.exception("Failed to save settings")
            self._status.setText(f"Could not save: {exc}")
            return
        self._changes.clear()
        self._status.setText("Saved. A backup of the previous config is next to it.")
        self._on_saved()
