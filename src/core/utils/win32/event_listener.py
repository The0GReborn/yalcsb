import ctypes
import logging
import time
from ctypes import wintypes

from PyQt6.QtCore import QThread

from core.events.service import EventService
from core.events.win32 import WinEvent
from core.utils.win32.bindings.kernel32 import GetCurrentThreadId
from core.utils.win32.bindings.ole32 import ole32
from core.utils.win32.bindings.user32 import GetForegroundWindow, user32
from core.utils.win32.structs import WINEVENTPROC

msg = wintypes.MSG()

# The object a window event is about: the window itself, rather than a control or item inside it
OBJID_WINDOW = 0
CHILDID_SELF = 0

# Each hooked event is a call from Windows into Python, so only the events a widget listens for are hooked.
# Hooking the whole range meant thousands of name, state and value changes a second from every app on screen.
# Add an event here when a widget starts listening for it through the EventService.
_HOOKED_EVENTS = (
    WinEvent.EventSystemForeground,
    WinEvent.EventSystemMoveSizeEnd,
    WinEvent.EventObjectDestroy,
    WinEvent.EventObjectStateChange,
    WinEvent.EventObjectNameChange,
)
_EVENTS_BY_CODE = {event.value: event for event in _HOOKED_EVENTS}
# These also fire for every control inside a window, but the widgets only follow the window itself
_WINDOW_ONLY_CODES = frozenset(
    event.value
    for event in (WinEvent.EventObjectDestroy, WinEvent.EventObjectStateChange, WinEvent.EventObjectNameChange)
)


class SystemEventListener(QThread):
    def __init__(self):
        super().__init__()
        self._hooks: list[int] = []
        self._event_service = EventService()
        self._win_event_process = WINEVENTPROC(self._event_handler)

    def __str__(self):
        return "Win32 System Event Listener"

    def _event_handler(
        self,
        _win_event_hook: int | None,
        event: int,
        hwnd: int | None,
        id_object: int,
        id_child: int,
        _event_thread: int,
        _event_time: int,
    ) -> None:
        event_type = _EVENTS_BY_CODE.get(event)
        if event_type is None:
            return
        if event in _WINDOW_ONLY_CODES and (id_object != OBJID_WINDOW or id_child != CHILDID_SELF):
            return
        try:
            self._event_service.emit_event(event_type, hwnd, event_type)
        except Exception:
            logging.exception("Failed to emit event %s for %s", event_type, hwnd)

    def _hook_range(self, event_min: int, event_max: int) -> int:
        return user32.SetWinEventHook(
            event_min,
            event_max,
            0,
            self._win_event_process,
            0,
            0,
            WinEvent.WinEventOutOfContext.value,
        )

    def _build_event_hooks(self) -> list[int]:
        hooks = [self._hook_range(event.value, event.value) for event in _HOOKED_EVENTS]

        if not all(hooks):
            for hook in hooks:
                user32.UnhookWinEvent(hook)
            return []

        return hooks

    def _emit_foreground_window_event(self):
        foreground_event = WinEvent.EventSystemForeground
        foreground_window_hwnd = GetForegroundWindow()

        if foreground_window_hwnd:
            self._event_service.emit_event(foreground_event, foreground_window_hwnd, foreground_event)

    def run(self):
        ole32.CoInitialize(0)
        try:
            self._thread_id = GetCurrentThreadId()
            self._hooks = self._build_event_hooks()

            if not self._hooks:
                logging.warning("SetWinEventHook failed. Retrying indefinitely...")

            while not self._hooks:
                time.sleep(1)
                self._hooks = self._build_event_hooks()

            self._emit_foreground_window_event()

            user32.GetMessageW(ctypes.byref(msg), 0, 0, 0)
        finally:
            ole32.CoUninitialize()

    def stop(self):
        for hook in self._hooks:
            user32.UnhookWinEvent(hook)
        self._hooks = []
        # Post WM_QUIT to unblock GetMessageW
        user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)
