from copy import deepcopy
from typing import Any

from yaml import dump as yaml_dump

from core.setup.bar_config import CONFIG_HEADER, ROOT_BAR, ROOT_CONFIG
from core.setup.default_styles import DEFAULT_STYLE
from core.setup.widgets_config import WIDGETS_CONFIG
from core.setup.widgets_styles import WIDGET_STYLES

WINDOW_MANAGER_GROUPS: tuple[tuple[str, str, str], ...] = (
    ("komorebi", "Komorebi", "Workspace switcher with per-workspace app icons and scroll support"),
    ("glazewm", "GlazeWM", "Workspace switcher - click to switch, scroll to cycle workspaces"),
    ("windows_desktops", "Virtual Desktops", "Native Windows desktops - switch, rename, create and delete"),
)
OPTIONAL_GROUPS: tuple[tuple[str, str, str], ...] = (
    ("cpu", "CPU", "Real-time CPU usage with histogram and popup graph"),
    ("memory", "Memory", "RAM usage percentage and free memory display"),
    ("quick_launch", "Quick Launch", "Spotlight-style search for apps, files and more"),
    ("active_window", "Active Window", "Title and icon of the currently focused window"),
    ("systray", "Systray", "System tray icons pinned directly to the bar"),
    ("weather", "Weather", "7-day forecast via Open-Meteo, no API key needed"),
    ("github", "GitHub", "Unread count with popup grouped by repo and type"),
    ("microphone", "Microphone", "Mic mute and input level, scroll to adjust volume"),
    ("media", "Media", "Now playing track with popup playback controls"),
)
FEATURE_GROUPS: tuple[tuple[str, str, str], ...] = (*OPTIONAL_GROUPS,)

# Groups written when the user skips the wizard
DEFAULT_OPTIONAL = ("quick_launch", "microphone", "memory", "active_window", "cpu", "systray", "weather")
DEFAULT_GROUPS = ["base", *DEFAULT_OPTIONAL]


def build_config(selected_groups: list[str] | None = None, bar_overrides: dict[str, Any] | None = None) -> str:
    if selected_groups is None:
        selected_groups = DEFAULT_GROUPS
    if "base" not in selected_groups:
        selected_groups = ["base", *selected_groups]

    all_widgets: dict[str, dict[str, Any]] = {}
    all_placements: dict[str, tuple[str, int]] = {}

    for group_name in selected_groups:
        preset = deepcopy(WIDGETS_CONFIG[group_name])
        all_widgets.update(preset["config"])
        all_placements.update(preset["placement"])

    left: list[str] = []
    center: list[str] = []
    right: list[str] = []
    section_map = {"left": left, "center": center, "right": right}

    for widget_name, (section, _) in sorted(all_placements.items(), key=lambda x: x[1][1]):
        section_map.get(section, left).append(widget_name)

    config: dict[str, Any] = {**ROOT_CONFIG}

    bar: dict[str, Any] = {
        **ROOT_BAR,
        "alignment": dict(ROOT_BAR["alignment"]),
        "padding": dict(ROOT_BAR["padding"]),
        "animation": dict(ROOT_BAR["animation"]),
        "blur_effect": dict(ROOT_BAR["blur_effect"]),
    }
    if bar_overrides:
        if "screens" in bar_overrides:
            bar["screens"] = bar_overrides["screens"]
        if "bar_style" in bar_overrides:
            if bar_overrides["bar_style"] == "floating":
                bar["dimensions"] = {**bar["dimensions"], "width": "100%"}
                bar["padding"] = {"top": 4, "left": 4, "bottom": 0, "right": 4}
                bar["blur_effect"]["round_corners"] = True
                bar["blur_effect"]["round_corners_type"] = "normal"
                bar["blur_effect"]["border_color"] = "system"
            else:
                bar["padding"] = {"top": 0, "left": 0, "bottom": 0, "right": 0}
                bar["blur_effect"]["round_corners"] = False
        if "blur_type" in bar_overrides:
            bar["blur_effect"]["blur_type"] = bar_overrides["blur_type"]
        if "blur_enabled" in bar_overrides:
            bar["blur_effect"]["enabled"] = bar_overrides["blur_enabled"]

    config["bars"] = {
        "primary-bar": {
            **bar,
            "widgets": {"left": left, "center": center, "right": right},
        },
    }

    features = (bar_overrides or {}).get("features")
    if features:
        _apply_features(all_widgets, features)

    config["widgets"] = all_widgets

    yaml_body = yaml_dump(config, default_flow_style=False, sort_keys=False, allow_unicode=False)

    return CONFIG_HEADER + yaml_body


def _apply_features(widgets: dict[str, dict[str, Any]], features: dict[str, Any]) -> None:
    """Write the choices from the wizard's features page into the selected widgets."""
    count = features["process_count"]  # 0 = panel off
    for name in ("cpu", "memory"):
        if name in widgets:
            menu = widgets[name]["options"].setdefault("menu", {})
            menu["process_panel"] = count > 0
            if count > 0:
                menu["process_count"] = count
                menu["process_refresh"] = features["process_refresh"]
                menu["process_confirm_kill"] = features["confirm_kill"]

    if "shortcuts" in widgets:
        size = features["home_icon_size"]  # 0 = icons off
        widgets["shortcuts"]["options"]["icons"] = size > 0
        if size > 0:
            widgets["shortcuts"]["options"]["icon_size"] = size

    if "quick_launch" in widgets:
        options = widgets["quick_launch"]["options"]
        options["submit_icon"] = features["submit_icon"]
        if not features["universal_search"]:
            options["providers"].pop("universal_search", None)


def build_styles(
    selected_groups: list[str] | None = None,
    bar_opacity: int = 100,
    bar_style: str = "taskbar",
) -> str:
    if selected_groups is None:
        selected_groups = DEFAULT_GROUPS
    if "base" not in selected_groups:
        selected_groups = ["base", *selected_groups]

    alpha = max(0.01, max(0, min(100, bar_opacity)) / 100)
    sheet = DEFAULT_STYLE.replace("--yalcsb-bar-bg: rgba(0, 0, 0, 0.5);", f"--yalcsb-bar-bg: rgba(0, 0, 0, {alpha:.2f});")
    if bar_style == "floating":
        sheet = sheet.replace("border-bottom: 0px solid var(--yalcsb-bar-border);", "border-radius: 8px;")

    parts = [sheet]
    for group_name in selected_groups:
        if group_name in ("komorebi", "glazewm", "windows_desktops", "github", "media"):
            parts.append(WIDGET_STYLES.get(group_name, ""))

    return "\n".join(parts)
