"""Accept the YASB names used by older configs, stylesheets, themes and environment variables."""

import os
from typing import Any


def widget_type(name: str) -> str:
    return "yalcsb." + name[len("yasb.") :] if name.startswith("yasb.") else name


def upgrade_config(config: Any) -> Any:
    """Translate old widget types and bar class names after the YAML is loaded."""
    if not isinstance(config, dict):
        return config
    for widget in (config.get("widgets") or {}).values():
        if isinstance(widget, dict) and isinstance(widget.get("type"), str):
            widget["type"] = widget_type(widget["type"])
            options = widget.get("options")
            if widget["type"].endswith("NotificationsWidget") and isinstance(options, dict):
                if isinstance(options.get("label"), str):
                    options["label"] = options["label"].replace("notifications|\uf2a5", "notifications|\uea8f")
    for bar in (config.get("bars") or {}).values():
        if isinstance(bar, dict) and bar.get("class_name") == "yasb-bar":
            bar["class_name"] = "yalcsb-bar"
    return config


def upgrade_css(css: str) -> str:
    return css.replace("--yasb-", "--yalcsb-").replace(".yasb-bar", ".yalcsb-bar")


def upgrade_environment() -> None:
    """Make YASB_* variables such as API tokens visible under their new names."""
    for key, value in list(os.environ.items()):
        # The config folder stays separate so the two apps never share one
        if key.startswith("YASB_") and key != "YASB_CONFIG_HOME":
            os.environ.setdefault("YALCSB_" + key[len("YASB_") :], value)
