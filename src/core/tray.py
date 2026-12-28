import logging
import os
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from functools import partial

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import QSystemTrayIcon

from core.bar_manager import BarManager
from core.utils import logon_task
from core.utils.controller import exit_application, reload_application
from core.utils.shell_utils import shell_open
from core.utils.update_service import ReleaseInfo, register_update_callback
from core.utils.win32.bindings.user32 import (
    AppendMenu,
    CreatePopupMenu,
    DestroyMenu,
    GetCursorPos,
    GetDesktopWindow,
    PostMessage,
    SetForegroundWindow,
    TrackPopupMenu,
)
from core.utils.win32.bindings.uxtheme import AllowDarkModeForWindow, FlushMenuThemes, SetPreferredAppMode
from core.utils.win32.constants import (
    MF_POPUP,
    MF_SEPARATOR,
    MF_STRING,
    TPM_LEFTALIGN,
    TPM_NONOTIFY,
    TPM_RETURNCMD,
    WM_NULL,
)
from core.utils.win32.undocumented import PREFERRED_APP_MODE_ALLOW_DARK
from settings import (
    APP_NAME,
    DEFAULT_CONFIG_DIRECTORY,
    GITHUB_WIKI_URL,
    IS_FROZEN,
    SCRIPT_PATH,
)

EXE_PATH = os.path.join(SCRIPT_PATH, "yalcsb.exe")
THEME_EXE_PATH = os.path.join(SCRIPT_PATH, "yalcsb_themes.exe")
CLOUD_EXE_PATH = os.path.join(SCRIPT_PATH, "yalcsb_cloud.exe")
MF_CHECKED = 0x0008


class SystemTrayManager(QSystemTrayIcon):
    _update_signal = pyqtSignal(object)

    def __init__(self, bar_manager: BarManager):
        super().__init__()
        self._bar_manager = bar_manager
        self._icon = QIcon()
        self._update_available = False
        self._pending_release_info: ReleaseInfo | None = None
        self._load_favicon()
        self.setToolTip(APP_NAME)
        self._load_config()
        self.activated.connect(self._on_tray_activated)
        self._update_signal.connect(self._set_update_badge)
        register_update_callback(self._update_signal.emit)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason):
        if reason == QSystemTrayIcon.ActivationReason.Context:
            self._show_context_menu()

    def _load_config(self):
        config = self._bar_manager.config
        self.komorebi_enabled = False
        self.glazewm_enabled = False

        if config and config.komorebi:
            self.komorebi_start = config.komorebi.start_command
            self.komorebi_stop = config.komorebi.stop_command
            self.komorebi_reload = config.komorebi.reload_command
            self.komorebi_enabled = any([self.komorebi_start, self.komorebi_stop, self.komorebi_reload])

        if config and config.glazewm:
            self.glazewm_start = config.glazewm.start_command
            self.glazewm_stop = config.glazewm.stop_command
            self.glazewm_reload = config.glazewm.reload_command
            self.glazewm_enabled = any([self.glazewm_start, self.glazewm_stop, self.glazewm_reload])

    def _load_favicon(self):
        # Get the current directory of the script
        self._icon.addFile(os.path.join(SCRIPT_PATH, "assets", "images", "app_icon.png"), QSize(48, 48))
        self.setIcon(self._icon)

    def _set_update_badge(self, release_info: ReleaseInfo | None = None):
        self._update_available = True
        self._pending_release_info = release_info
        base = QPixmap(os.path.join(SCRIPT_PATH, "assets", "images", "app_icon.png")).scaled(48, 48)
        painter = QPainter(base)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor("#ef4747"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(30, 0, 18, 18)
        painter.end()
        self.setIcon(QIcon(base))
        self.setToolTip("Update available")

    def _try_enable_dark_menu(self, hwnd: int):
        try:
            SetPreferredAppMode(PREFERRED_APP_MODE_ALLOW_DARK)
            AllowDarkModeForWindow(hwnd, True)
            FlushMenuThemes()
        except Exception:
            logging.debug("Native dark tray menu unavailable", exc_info=True)

    def _show_context_menu(self):
        """Builds and shows the system tray context menu with dynamic options based on configuration and state."""
        hmenu = None
        selected_action = None
        try:
            hmenu = CreatePopupMenu()
            actions: dict[int, Callable[[], object]] = {}
            cmd_id = [1]

            def add_item(menu: int, label: str, action: Callable[[], object], checked: bool = False) -> None:
                AppendMenu(menu, MF_STRING | (MF_CHECKED if checked else 0), cmd_id[0], label)
                actions[cmd_id[0]] = action
                cmd_id[0] += 1

            def add_sep(menu: int) -> None:
                AppendMenu(menu, MF_SEPARATOR, 0, "")

            if self._update_available:
                add_item(hmenu, "Update Available", self._open_update_dialog)
                add_sep(hmenu)

            add_item(hmenu, "Open Config", self.open_config)
            add_item(hmenu, "Settings", self._open_settings)
            if os.path.exists(CLOUD_EXE_PATH):
                add_item(hmenu, "YASB Cloud", lambda: shell_open(CLOUD_EXE_PATH))
            if not IS_FROZEN or os.path.exists(THEME_EXE_PATH):
                add_item(hmenu, "Get Themes", self._open_themes)
            add_item(hmenu, "Reload YALCSB", self._reload_application)
            add_sep(hmenu)

            if self.komorebi_enabled and self.is_wm_installed("komorebi"):
                km_sub = CreatePopupMenu()
                if self.komorebi_start:
                    add_item(km_sub, "Start Komorebi", partial(self._run_wm_command, "Komorebi", self.komorebi_start))
                if self.komorebi_stop:
                    add_item(km_sub, "Stop Komorebi", partial(self._run_wm_command, "Komorebi", self.komorebi_stop))
                if self.komorebi_reload:
                    add_item(km_sub, "Reload Komorebi", partial(self._run_wm_command, "Komorebi", self.komorebi_reload))
                AppendMenu(hmenu, MF_POPUP, km_sub, "Komorebi")
                add_sep(hmenu)

            if self.glazewm_enabled and self.is_wm_installed("glazewm"):
                gw_sub = CreatePopupMenu()
                if self.glazewm_start:
                    add_item(gw_sub, "Start GlazeWM", partial(self._run_wm_command, "Glazewm", self.glazewm_start))
                if self.glazewm_stop:
                    add_item(gw_sub, "Stop GlazeWM", partial(self._run_wm_command, "Glazewm", self.glazewm_stop))
                if self.glazewm_reload:
                    add_item(gw_sub, "Reload GlazeWM", partial(self._run_wm_command, "Glazewm", self.glazewm_reload))
                AppendMenu(hmenu, MF_POPUP, gw_sub, "GlazeWM")
                add_sep(hmenu)

            logon = logon_task.is_enabled()
            add_item(hmenu, "Open at log on", partial(self._set_logon, not logon), checked=logon)

            add_item(hmenu, "Help", lambda: self.open_in_browser(GITHUB_WIKI_URL))
            add_item(hmenu, "About", self._show_about_dialog)
            add_sep(hmenu)
            add_item(hmenu, "Exit", self._exit_application)

            bars = self._bar_manager.bars
            hwnd = int(bars[0].winId()) if bars else GetDesktopWindow()
            x, y = GetCursorPos()
            self._try_enable_dark_menu(hwnd)
            try:
                SetForegroundWindow(hwnd)
            except Exception:
                logging.debug("Failed to set tray menu owner as foreground window", exc_info=True)
            cmd = TrackPopupMenu(hmenu, TPM_LEFTALIGN | TPM_RETURNCMD | TPM_NONOTIFY, x, y, hwnd)
            selected_action = actions.get(cmd)
            try:
                PostMessage(hwnd, WM_NULL, 0, 0)
            except Exception:
                logging.debug("Failed to post tray menu cleanup message", exc_info=True)
        except Exception:
            logging.exception("Failed to show context menu")
        finally:
            if hmenu:
                DestroyMenu(hmenu)

        if selected_action:
            try:
                selected_action()
            except Exception:
                logging.exception("Tray menu action failed")

    def is_wm_installed(self, wm: str) -> bool:
        try:
            wm_path = shutil.which(wm)
            return wm_path is not None
        except Exception as e:
            logging.error("Error checking %s installation: %s", wm, e)
            return False

    def _set_logon(self, enabled: bool):
        if not logon_task.set_enabled(enabled):
            self.showMessage(APP_NAME, "Could not change the log on task. See the log for details.")

    def _apply_settings(self):
        # The config watcher reloads on its own; restart only when it is turned off
        if not self._bar_manager.config.watch_config:
            self._reload_application()

    def _open_settings(self):
        try:
            from core.ui.views.settings_window import SettingsWindow

            window = SettingsWindow(self._apply_settings)
        except ImportError:
            logging.exception("Settings needs ruamel.yaml: pip install ruamel.yaml")
            self.open_config()
            return
        except Exception:
            logging.exception("Could not open Settings")
            self.open_config()
            return
        self._settings_window = window
        window.show()

    def open_config(self):
        try:
            shell_open(DEFAULT_CONFIG_DIRECTORY)
        except Exception as e:
            logging.error("Failed to open config directory: %s", e)

    def _run_wm_command(self, wm: str, command: str):
        def wm_command():
            try:
                subprocess.run(
                    command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    shell=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            except Exception as e:
                logging.error("Failed to start %s: %s", wm, e)

        threading.Thread(target=wm_command).start()

    def _open_themes(self):
        if IS_FROZEN:
            shell_open(THEME_EXE_PATH)
        else:
            subprocess.Popen([sys.executable, "-m", "core.ui.views.themes"], cwd=SCRIPT_PATH)

    def _reload_application(self):
        reload_application("Reloading Application from tray...")

    def _exit_application(self):
        exit_application("Exiting Application from tray...")

    def open_in_browser(self, url: str):
        try:
            shell_open(url)
        except Exception as e:
            logging.error("Failed to open browser: %s", e)

    def _show_about_dialog(self):
        from core.ui.views.about import AboutDialog

        dialog = AboutDialog(self)
        dialog.exec()

    def _open_update_dialog(self):
        from core.ui.views.updater import UpdateDialog

        dialog = UpdateDialog(release_info=self._pending_release_info)
        dialog.exec()
