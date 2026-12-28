"""Open YALCSB at log on with a shortcut in the user's Startup folder."""

import logging
import os
import sys

from core.utils.win32.bindings.ole32 import create_dispatch
from core.utils.win32.utils import disable_autostart, is_autostart_enabled
from settings import APP_NAME, SCRIPT_PATH


def shortcut_path() -> str:
    return os.path.join(
        os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs", "Startup", f"{APP_NAME}.lnk"
    )


def create_shortcut(link: str) -> None:
    """A .lnk that starts this copy of YALCSB."""
    shortcut = create_dispatch("WScript.Shell").CreateShortcut(link)
    shortcut.TargetPath, shortcut.Arguments, shortcut.WorkingDirectory = launch_command()
    shortcut.IconLocation = os.path.join(SCRIPT_PATH, "assets", "images", "app_icon.ico")
    shortcut.Description = APP_NAME
    shortcut.Save()


def app_shortcut_path(folder: str) -> str:
    """folder is "Desktop" or "Programs" (the Start menu); Windows resolves moved folders such as OneDrive."""
    directory = create_dispatch("WScript.Shell").SpecialFolders.Item(folder)
    return os.path.join(directory, f"{APP_NAME}.lnk")


def has_app_shortcut(folder: str) -> bool:
    try:
        return os.path.isfile(app_shortcut_path(folder))
    except Exception:
        return False


def set_app_shortcut(folder: str, enabled: bool) -> bool:
    try:
        link = app_shortcut_path(folder)
        if enabled:
            create_shortcut(link)
        elif os.path.isfile(link):
            os.remove(link)
        return True
    except Exception:
        logging.exception("Failed to change the %s shortcut", folder)
        return False


def launch_command() -> tuple[str, str, str]:
    """(program, arguments, working folder) that starts this copy of YALCSB."""
    if getattr(sys, "frozen", False):
        return sys.executable, "", os.path.dirname(sys.executable)
    # Running from source: the environment's pythonw.exe avoids a console window
    windowless = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    program = windowless if os.path.exists(windowless) else sys.executable
    return program, f'"{os.path.join(SCRIPT_PATH, "main.py")}"', os.path.dirname(SCRIPT_PATH)


def _remove_older_entries() -> None:
    """Remove the registry entry and scheduled task from earlier builds, so it never starts twice."""
    disable_autostart(APP_NAME)
    try:
        scheduler = create_dispatch("Schedule.Service")
        scheduler.Connect()
        scheduler.GetFolder("\\").DeleteTask(APP_NAME, 0)
    except Exception:
        logging.debug("No scheduled task to remove")


def is_enabled() -> bool:
    return os.path.isfile(shortcut_path()) or is_autostart_enabled(APP_NAME)


def set_enabled(enabled: bool) -> bool:
    try:
        link = shortcut_path()
        if enabled:
            create_shortcut(link)
        elif os.path.isfile(link):
            os.remove(link)
        _remove_older_entries()
        return True
    except Exception:
        logging.exception("Failed to change the startup shortcut")
        return False
