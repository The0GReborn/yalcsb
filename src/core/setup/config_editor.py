"""Edit an existing config in place, keeping comments and everything the Settings window does not touch."""

from copy import deepcopy
from io import StringIO
from os import path, replace
from shutil import copy2
from time import strftime
from typing import Any

from ruamel.yaml import YAML

from core.setup.widgets_config import WIDGETS_CONFIG
from core.setup.widgets_styles import WIDGET_STYLES
from core.utils.legacy_names import widget_type as normalise

SECTIONS = ("left", "center", "right")
CPU = "yalcsb.cpu.CpuWidget"
MEMORY = "yalcsb.memory.MemoryWidget"
HOME = "yalcsb.home.HomeWidget"
QUICK_LAUNCH = "yalcsb.quick_launch.QuickLaunchWidget"


def _yaml() -> YAML:
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 1_000_000
    yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


def _child(parent: dict, key: str) -> dict:
    if not isinstance(parent.get(key), dict):
        parent[key] = {}
    return parent[key]


class ConfigEditor:
    def __init__(self, config_path: str, styles_path: str):
        self.config_path = config_path
        self.styles_path = styles_path
        with open(config_path, encoding="utf-8") as f:
            self.data = _yaml().load(f)
        self._new_styles: list[str] = []

    @property
    def bars(self) -> list[dict]:
        return list(self.data["bars"].values())

    def widgets_of_type(self, widget_type: str) -> list[dict]:
        """Options of every defined widget of one type, whatever the user named it."""
        return [
            _child(widget, "options")
            for widget in self.data.get("widgets", {}).values()
            if normalise(str(widget.get("type", ""))) == widget_type
        ]

    def widget_names(self) -> list[str]:
        presets = [name for name in WIDGETS_CONFIG if name in WIDGETS_CONFIG[name]["config"]]
        return list(dict.fromkeys([*self.data.get("widgets", {}), *presets]))

    def is_on_bar(self, name: str) -> bool:
        return any(name in (bar.get("widgets", {}).get(s) or []) for bar in self.bars for s in SECTIONS)

    def set_on_bar(self, name: str, on: bool) -> None:
        if on == self.is_on_bar(name):
            return
        if not on:
            for bar in self.bars:
                for section in SECTIONS:
                    items = bar.get("widgets", {}).get(section) or []
                    while name in items:
                        items.remove(name)
            return
        widgets = _child(self.data, "widgets")
        preset = WIDGETS_CONFIG.get(name)
        if name not in widgets:
            widgets[name] = deepcopy(preset["config"][name])
            if WIDGET_STYLES.get(name):
                self._new_styles.append(name)
        section = preset["placement"][name][0] if preset and name in preset["placement"] else "right"
        layout = _child(self.bars[0], "widgets")
        if layout.get(section) is None:
            layout[section] = []
        layout[section].append(name)

    def set_bar_position(self, position: str) -> None:
        for bar in self.bars:
            _child(bar, "alignment")["position"] = position

    def set_blur(self, key: str, value: Any) -> None:
        for bar in self.bars:
            _child(bar, "blur_effect")[key] = value

    def set_process(self, key: str, value: Any) -> None:
        for widget_type in (CPU, MEMORY):
            for options in self.widgets_of_type(widget_type):
                _child(options, "menu")[key] = value

    def set_home_icons(self, size: int) -> None:
        for options in self.widgets_of_type(HOME):
            options["icons"] = size > 0
            if size > 0:
                options["icon_size"] = size

    def set_universal_search(self, on: bool) -> None:
        for options in self.widgets_of_type(QUICK_LAUNCH):
            _child(_child(options, "providers"), "universal_search")["enabled"] = on

    def set_submit_icon(self, icon: str) -> None:
        for options in self.widgets_of_type(QUICK_LAUNCH):
            options["submit_icon"] = icon

    def dumps(self) -> str:
        stream = StringIO()
        _yaml().dump(self.data, stream)
        return stream.getvalue()

    def save(self) -> None:
        stamp = strftime("%Y%m%d-%H%M%S")
        if self._new_styles and path.isfile(self.styles_path):
            copy2(self.styles_path, f"{self.styles_path}.{stamp}.bak")
            with open(self.styles_path, encoding="utf-8") as f:
                current = f.read()
            extra = [WIDGET_STYLES[n] for n in self._new_styles if f".{n.replace('_', '-')}-widget" not in current]
            if extra:
                with open(self.styles_path, "a", encoding="utf-8") as f:
                    f.write("\n" + "\n".join(extra))
        text = self.dumps()
        copy2(self.config_path, f"{self.config_path}.{stamp}.bak")
        with open(f"{self.config_path}.tmp", "w", encoding="utf-8") as f:
            f.write(text)
        replace(f"{self.config_path}.tmp", self.config_path)
        self._new_styles = []
