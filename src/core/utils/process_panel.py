"""Top-process panel for the memory and CPU popups.

Lists the heaviest processes grouped by executable and lets the user end them.
Nothing runs while the panel is hidden: the process scan starts when the panel is shown and stops
when it is hidden, so a closed popup costs no CPU and no RAM.

Memory is the *private working set* (the RAM a process really holds, the same number Task Manager
shows by default), so the total of a group such as a browser does not double-count shared pages.
When Windows does not provide it for a process, private bytes and then the plain working set are used.
"""

import ctypes
import logging
import os
import time
from collections.abc import Callable
from types import SimpleNamespace
from typing import Literal, NamedTuple, override

from PyQt6.QtCore import QEvent, QFileInfo, QObject, QRunnable, Qt, QThreadPool, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QEnterEvent, QHideEvent, QMouseEvent, QPainter, QPaintEvent, QPen, QPixmap, QShowEvent
from PyQt6.QtWidgets import (
    QFileIconProvider,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ERROR_ACCESS_DENIED = 5

KILL_TEXT = "Kill"
KILL_CONFIRM_TEXT = "Sure?"
KILL_CONFIRM_SECONDS = 3.0
NOTICE_SECONDS = 2.5

# Layout widths shared by the column header and every row so the columns line up
ICON_SIZE = 18
ROW_MARGIN = 10
ROW_SPACING = 8
VALUE_WIDTH = 72
KILL_WIDTH = 46
TREE_WIDTH = 22
CHEVRON_OPEN = "\u2303"
CHEVRON_CLOSED = "\u2304"

# Never offered a kill button: ending these breaks or logs out Windows
PROTECTED_NAMES = frozenset(
    {
        "system",
        "system idle process",
        "registry",
        "memory compression",
        "secure system",
        "smss.exe",
        "csrss.exe",
        "wininit.exe",
        "winlogon.exe",
        "services.exe",
        "lsass.exe",
        "lsaiso.exe",
        "svchost.exe",
        "dwm.exe",
        "fontdrvhost.exe",
    }
)

type Mode = Literal["memory", "cpu"]


class ProcSample(NamedTuple):
    pid: int
    parent_pid: int
    name: str  # executable file name, e.g. "chrome.exe"
    mem_bytes: int
    cpu_time: int  # kernel + user time in 100 ns units
    path: str  # full image path, empty when Windows does not allow reading it


class ProcMember(NamedTuple):
    pid: int
    mem_bytes: int
    cpu_percent: float


class ProcGroup(NamedTuple):
    key: str
    name: str
    count: int
    pids: tuple[int, ...]
    mem_bytes: int
    cpu_percent: float
    path: str
    protected: bool
    members: tuple[ProcMember, ...] = ()


class KillResult(NamedTuple):
    killed: int
    denied: int
    skipped: int


# --------------------------------------------------------------------------------------------
# Pure logic (no Windows calls, unit-testable anywhere)
# --------------------------------------------------------------------------------------------


def display_name(exe: str) -> str:
    """'chrome.exe' -> 'Chrome'. Mixed-case names such as 'WindowsTerminal' are kept as they are."""
    stem = exe[:-4] if exe.lower().endswith(".exe") else exe
    return stem[:1].upper() + stem[1:] if stem.islower() else stem


def format_bytes(value: int) -> str:
    if value >= 1 << 30:
        return f"{value / (1 << 30):.1f} GB"
    return f"{value / (1 << 20):.0f} MB"


def format_percent(value: float) -> str:
    return f"{value:.1f}%" if value < 10 else f"{value:.0f}%"


def build_groups(
    samples: list[ProcSample],
    prev_cpu: dict[int, int],
    elapsed: float,
    cpu_count: int,
    own_pids: frozenset[int] | set[int],
) -> list[ProcGroup]:
    """Group processes by executable (name + path) and work out each group's CPU share.

    CPU % is the time all of a group's processes used since the previous scan, as a share of
    the whole machine (all logical cores), like Task Manager. The first scan has nothing to
    compare against, so it reports 0.
    """
    grouped: dict[str, dict] = {}
    for sample in samples:
        if sample.pid == 0:
            continue
        key = f"{sample.name.lower()}|{sample.path.lower()}"
        entry = grouped.setdefault(key, {"name": sample.name, "pids": [], "mem": 0, "cpu": 0.0, "path": sample.path, "members": []})
        entry["pids"].append(sample.pid)
        entry["mem"] += sample.mem_bytes
        before = prev_cpu.get(sample.pid)
        percent = 0.0
        if before is not None and elapsed > 0 and sample.cpu_time >= before:
            percent = (sample.cpu_time - before) / (elapsed * 10_000_000) / max(cpu_count, 1) * 100.0
        entry["cpu"] += percent
        entry["members"].append(ProcMember(sample.pid, sample.mem_bytes, min(percent, 100.0)))

    groups: list[ProcGroup] = []
    for key, entry in grouped.items():
        pids = tuple(entry["pids"])
        protected = entry["name"].lower() in PROTECTED_NAMES or any(pid in own_pids for pid in pids)
        groups.append(
            ProcGroup(
                key=key,
                name=display_name(entry["name"]),
                count=len(pids),
                pids=pids,
                mem_bytes=entry["mem"],
                cpu_percent=min(entry["cpu"], 100.0),
                path=entry["path"],
                protected=protected,
                members=tuple(entry["members"]),
            )
        )
    return groups


def top_groups(groups: list[ProcGroup], mode: Mode, limit: int) -> list[ProcGroup]:
    if mode == "cpu":
        ordered = sorted(groups, key=lambda g: (g.cpu_percent, g.mem_bytes), reverse=True)
    else:
        ordered = sorted(groups, key=lambda g: (g.mem_bytes, g.cpu_percent), reverse=True)
    return ordered[:limit]


# --------------------------------------------------------------------------------------------
# Windows calls (loaded on first use so this module imports anywhere)
# --------------------------------------------------------------------------------------------


class _MemoryCountersEx2(ctypes.Structure):
    """PROCESS_MEMORY_COUNTERS_EX2: the tail fields hold private bytes and the private working set."""

    _fields_ = [
        ("cb", ctypes.c_uint32),
        ("PageFaultCount", ctypes.c_uint32),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
        ("PrivateWorkingSetSize", ctypes.c_uint64),
        ("SharedCommitUsage", ctypes.c_uint64),
    ]


class _FileTime(ctypes.Structure):
    _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_uint32)]


_native_api: SimpleNamespace | None = None


def _native() -> SimpleNamespace:
    global _native_api
    if _native_api is None:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        psapi = ctypes.WinDLL("psapi", use_last_error=True)  # type: ignore[attr-defined]
        handle = ctypes.c_void_p

        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = handle
        kernel32.CloseHandle.argtypes = [handle]
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.TerminateProcess.argtypes = [handle, wintypes.UINT]
        kernel32.TerminateProcess.restype = wintypes.BOOL
        kernel32.GetProcessTimes.argtypes = [handle] + [ctypes.POINTER(_FileTime)] * 4
        kernel32.GetProcessTimes.restype = wintypes.BOOL
        kernel32.QueryFullProcessImageNameW.argtypes = [
            handle,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        psapi.GetProcessMemoryInfo.argtypes = [handle, ctypes.c_void_p, wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL

        _native_api = SimpleNamespace(kernel32=kernel32, psapi=psapi, DWORD=wintypes.DWORD)
    return _native_api


def _memory_bytes(native: SimpleNamespace, handle: int) -> int:
    counters = _MemoryCountersEx2()
    counters.cb = ctypes.sizeof(counters)
    if native.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
        return int(counters.PrivateWorkingSetSize or counters.PrivateUsage or counters.WorkingSetSize)
    # Older Windows rejects the EX2 size: ask for the shorter structure (private bytes, then working set)
    counters = _MemoryCountersEx2()
    counters.cb = _MemoryCountersEx2.PrivateWorkingSetSize.offset
    if native.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
        return int(counters.PrivateUsage or counters.WorkingSetSize)
    return 0


def _cpu_time(native: SimpleNamespace, handle: int) -> int:
    created, exited, kernel, user = _FileTime(), _FileTime(), _FileTime(), _FileTime()
    ok = native.kernel32.GetProcessTimes(
        handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel), ctypes.byref(user)
    )
    if not ok:
        return 0
    return ((kernel.high << 32) | kernel.low) + ((user.high << 32) | user.low)


def _image_path(native: SimpleNamespace, handle: int) -> str:
    buffer = ctypes.create_unicode_buffer(1024)
    size = native.DWORD(len(buffer))
    if native.kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
        return buffer.value
    return ""


def read_processes() -> list[ProcSample]:
    """Snapshot every process with its memory, CPU time and image path. Runs on a worker thread."""
    from core.utils.win32.bindings.kernel32 import snapshot_processes

    native = _native()
    samples: list[ProcSample] = []
    for entry in snapshot_processes():
        if entry.pid == 0:
            continue
        mem_bytes = cpu_time = 0
        path = ""
        handle = native.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, entry.pid)
        if handle:
            try:
                mem_bytes = _memory_bytes(native, handle)
                cpu_time = _cpu_time(native, handle)
                path = _image_path(native, handle)
            finally:
                native.kernel32.CloseHandle(handle)
        samples.append(ProcSample(entry.pid, entry.parent_pid, entry.exe, mem_bytes, cpu_time, path))
    return samples


def kill_group(group: ProcGroup, own_pids: frozenset[int] | set[int]) -> KillResult:
    """End every process of a group. Protected groups and YALCSB's own processes are never touched."""
    if group.protected:
        return KillResult(0, 0, len(group.pids))
    native = _native()
    killed = denied = skipped = 0
    for pid in group.pids:
        if pid in own_pids or pid in (0, 4):
            skipped += 1
            continue
        handle = native.kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
        if not handle:
            if ctypes.get_last_error() == ERROR_ACCESS_DENIED:  # type: ignore[attr-defined]
                denied += 1
            else:  # already gone
                skipped += 1
            continue
        try:
            if native.kernel32.TerminateProcess(handle, 1):
                killed += 1
            else:
                denied += 1
        finally:
            native.kernel32.CloseHandle(handle)
    return KillResult(killed, denied, skipped)


# --------------------------------------------------------------------------------------------
# Panel widget
# --------------------------------------------------------------------------------------------


class _ScanSignals(QObject):
    done = pyqtSignal(object, float)


class _ScanTask(QRunnable):
    """Reads the process list off the UI thread."""

    def __init__(self, reader: Callable[[], list[ProcSample]]):
        super().__init__()
        self.setAutoDelete(False)  # the panel keeps it alive until the result arrives
        self.signals = _ScanSignals()
        self._reader = reader

    @override
    def run(self) -> None:
        try:
            samples = self._reader()
        except Exception:
            logging.exception("Process scan failed")
            samples = []
        self.signals.done.emit(samples, time.monotonic())


def _refresh_style(widget: QWidget) -> None:
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


class _ProcessRow(QFrame):
    """One line of the list: a whole app, or (indented, with tree lines) one of its processes."""

    clicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setProperty("class", "process-row")
        self._child = False
        self._last = False
        self._killable = True
        self._state = "idle"
        self._hovered = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(ROW_MARGIN, 0, ROW_MARGIN, 0)
        layout.setSpacing(ROW_SPACING)
        self.indent = QWidget()
        self.indent.setFixedWidth(TREE_WIDTH)
        self.icon = QLabel()
        self.icon.setProperty("class", "process-icon")
        self.icon.setFixedSize(ICON_SIZE, ICON_SIZE)
        self.name = QLabel()
        self.name.setProperty("class", "process-name")
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.value = QLabel()
        self.value.setProperty("class", "process-value")
        self.value.setFixedWidth(VALUE_WIDTH)
        self.value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.kill = QPushButton(KILL_TEXT)
        self.kill.setProperty("class", "process-kill")
        self.kill.setFixedSize(KILL_WIDTH, 18)
        self.kill.setCursor(Qt.CursorShape.PointingHandCursor)
        policy = self.kill.sizePolicy()
        policy.setRetainSizeWhenHidden(True)  # keeps the columns aligned while the button is hidden
        self.kill.setSizePolicy(policy)
        self.kill.hide()

        layout.addWidget(self.indent)
        layout.addWidget(self.icon)
        layout.addWidget(self.name, 1)
        layout.addWidget(self.value)
        layout.addWidget(self.kill)

    def set_child(self, child: bool, last: bool) -> None:
        self._last = last
        self.indent.setVisible(child)
        if child != self._child:
            self._child = child
            self.setProperty("class", "process-row child" if child else "process-row")
            _refresh_style(self)
        self.update()

    def set_kill_state(self, state: str, text: str = KILL_TEXT) -> None:
        """state: idle | confirm | notice | locked (protected, no button)."""
        self._state = state
        self._killable = state != "locked"
        self.kill.setText(text)
        self.kill.setEnabled(state != "notice")
        css_class = f"process-kill {state}" if state in ("confirm", "notice") else "process-kill"
        if self.kill.property("class") != css_class:
            self.kill.setProperty("class", css_class)
            _refresh_style(self.kill)
        self._update_kill()

    def _update_kill(self) -> None:
        # Shown on hover; a pending confirmation or result stays visible
        self.kill.setVisible(self._killable and (self._hovered or self._state in ("confirm", "notice")))

    @override
    def enterEvent(self, event: QEnterEvent | None) -> None:
        self._hovered = True
        self._update_kill()
        super().enterEvent(event)

    @override
    def leaveEvent(self, a0: QEvent | None) -> None:
        self._hovered = False
        self._update_kill()
        super().leaveEvent(a0)

    @override
    def mouseReleaseEvent(self, a0: QMouseEvent | None) -> None:
        if a0 is not None and a0.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            a0.accept()

    @override
    def paintEvent(self, a0: QPaintEvent | None) -> None:
        super().paintEvent(a0)
        if not self._child:
            return
        painter = QPainter(self)
        painter.setPen(QPen(QColor(255, 255, 255, 80), 1))
        x = ROW_MARGIN + ICON_SIZE // 2
        middle = self.height() // 2
        painter.drawLine(x, 0, x, middle if self._last else self.height())
        painter.drawLine(x, middle, ROW_MARGIN + TREE_WIDTH + 2, middle)


class _Divider(QWidget):
    """Dotted line between the process and usage columns, drawn over the list."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    @override
    def paintEvent(self, a0: QPaintEvent | None) -> None:
        painter = QPainter(self)
        pen = QPen(QColor(255, 255, 255, 70), 2, Qt.PenStyle.DotLine)
        painter.setPen(pen)
        painter.drawLine(1, 0, 1, self.height())


class ProcessPanel(QFrame):
    """Top processes by memory or CPU, grouped by app, with expandable process trees."""

    def __init__(
        self,
        mode: Mode,
        count: int = 10,
        refresh_ms: int = 2000,
        confirm_kill: bool = True,
        total_memory: Callable[[], int] | None = None,
        reader: Callable[[], list[ProcSample]] | None = None,
        killer: Callable[[ProcGroup, frozenset[int]], KillResult] | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setProperty("class", "process-panel")
        self._mode: Mode = mode
        self._count = count
        self._confirm_kill = confirm_kill
        self._total_memory = total_memory or (lambda: 0)
        self._reader = reader or read_processes
        self._killer = killer or kill_group
        self._own_pids = frozenset({os.getpid(), os.getppid()})
        self._cpu_count = os.cpu_count() or 1

        self._groups: list[ProcGroup] = []
        self._prev_cpu: dict[int, int] = {}
        self._prev_time = 0.0
        self._busy = False
        self._task: _ScanTask | None = None
        self._icons: dict[str, QPixmap] = {}
        self._icon_provider: QFileIconProvider | None = None
        self._confirm_key: str | None = None
        self._confirm_until = 0.0
        self._notices: dict[str, tuple[str, float]] = {}
        self._expanded: set[str] = set()
        self._entries: list[tuple[ProcGroup, ProcMember | None, bool]] = []

        self._timer = QTimer(self)
        self._timer.setInterval(refresh_ms)
        self._timer.timeout.connect(self._scan)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        title = QLabel("Top Process - Memory" if mode == "memory" else "Top Process - CPU")
        title.setProperty("class", "process-title")
        layout.addWidget(title)

        columns = QFrame()
        columns.setProperty("class", "process-columns")
        columns_layout = QHBoxLayout(columns)
        columns_layout.setContentsMargins(ROW_MARGIN, 0, ROW_MARGIN, 0)
        columns_layout.setSpacing(ROW_SPACING)
        columns_layout.addWidget(self._column_label("Process"), 1)
        value_header = self._column_label("RAM Usage" if mode == "memory" else "CPU Usage")
        value_header.setFixedWidth(VALUE_WIDTH)
        value_header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        columns_layout.addWidget(value_header)
        kill_gap = QLabel()
        kill_gap.setFixedWidth(KILL_WIDTH)
        columns_layout.addWidget(kill_gap)
        layout.addWidget(columns)

        self._scroll = QScrollArea()
        self._scroll.setProperty("class", "process-scroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # The wheel still scrolls; a visible bar would push the columns out of line
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget()
        container.setProperty("class", "process-list")
        self._rows_layout = QVBoxLayout(container)
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.setSpacing(0)
        self._rows_layout.addStretch(1)
        self._rows: list[_ProcessRow] = []
        self._scroll.setWidget(container)
        # QScrollArea paints an opaque background by default; the popup style should show through
        container.setAutoFillBackground(False)
        viewport = self._scroll.viewport()
        if viewport is not None:
            viewport.setAutoFillBackground(False)
        layout.addWidget(self._scroll, 1)
        self._columns = columns
        self._divider = _Divider(self)

    @override
    def resizeEvent(self, a0) -> None:
        super().resizeEvent(a0)
        self._place_divider()

    def _place_divider(self) -> None:
        x = self.width() - ROW_MARGIN - KILL_WIDTH - ROW_SPACING - VALUE_WIDTH - ROW_SPACING // 2 - 1
        top = self._columns.y()
        self._divider.setGeometry(x, top, 3, max(0, self.height() - top))
        self._divider.raise_()

    @staticmethod
    def _column_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setProperty("class", "process-column")
        return label

    # -- lifecycle: scan only while visible -------------------------------------------------

    @override
    def showEvent(self, a0: QShowEvent | None) -> None:
        super().showEvent(a0)
        self._place_divider()
        self._timer.start()
        self._scan()

    @override
    def hideEvent(self, a0: QHideEvent | None) -> None:
        super().hideEvent(a0)
        self._timer.stop()
        self._prev_cpu.clear()
        self._prev_time = 0.0
        self._confirm_key = None

    def _later(self, delay_ms: int, callback: Callable[[], None]) -> None:
        """Run callback once after delay_ms. The timer belongs to the panel, so it dies with the popup."""
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(callback)
        timer.timeout.connect(timer.deleteLater)
        timer.start(delay_ms)

    def _scan(self) -> None:
        if self._busy or not self.isVisible():
            return
        self._busy = True
        task = _ScanTask(self._reader)
        task.signals.done.connect(self._on_scanned)
        self._task = task
        QThreadPool.globalInstance().start(task)  # type: ignore[union-attr]

    def _on_scanned(self, samples: list[ProcSample], timestamp: float) -> None:
        self._busy = False
        self._task = None
        if not self.isVisible():
            return
        elapsed = timestamp - self._prev_time if self._prev_time else 0.0
        groups = build_groups(samples, self._prev_cpu, elapsed, self._cpu_count, self._own_pids)
        self._prev_cpu = {sample.pid: sample.cpu_time for sample in samples}
        self._prev_time = timestamp
        ordered = top_groups(groups, self._mode, self._count)
        if self._scroll.underMouse():
            # Do not reshuffle rows under the pointer, or a click could hit another process
            seen = {group.key: index for index, group in enumerate(self._groups)}
            ordered.sort(key=lambda g: seen.get(g.key, len(seen)))
        self._groups = ordered
        self._render()

    # -- drawing ---------------------------------------------------------------------------

    def _icon_for(self, path: str) -> QPixmap | None:
        if not path:
            return None
        if path not in self._icons:
            if self._icon_provider is None:
                self._icon_provider = QFileIconProvider()
            icon = self._icon_provider.icon(QFileInfo(path))
            self._icons[path] = icon.pixmap(ICON_SIZE, ICON_SIZE) if not icon.isNull() else QPixmap()
        pixmap = self._icons[path]
        return None if pixmap.isNull() else pixmap

    def _flatten(self) -> list[tuple[ProcGroup, ProcMember | None, bool]]:
        entries: list[tuple[ProcGroup, ProcMember | None, bool]] = []
        attr = "mem_bytes" if self._mode == "memory" else "cpu_percent"
        for group in self._groups:
            entries.append((group, None, False))
            if group.key in self._expanded and group.count > 1:
                members = sorted(group.members, key=lambda m: getattr(m, attr), reverse=True)
                entries.extend((group, member, member is members[-1]) for member in members)
        return entries

    def _entry_key(self, group: ProcGroup, member: ProcMember | None) -> str:
        return group.key if member is None else f"{group.key}#{member.pid}"

    def _ensure_rows(self, count: int) -> None:
        while len(self._rows) < count:
            row = _ProcessRow()
            index = len(self._rows)
            row.kill.clicked.connect(lambda _checked=False, i=index: self._on_kill_clicked(i))
            row.clicked.connect(lambda i=index: self._toggle_group(i))
            self._rows_layout.insertWidget(index, row)
            self._rows.append(row)

    def _toggle_group(self, index: int) -> None:
        if index >= len(self._entries):
            return
        group, member, _ = self._entries[index]
        if member is None and group.count > 1:
            self._expanded.symmetric_difference_update({group.key})
            self._render()

    def _render(self) -> None:
        now = time.monotonic()
        self._notices = {key: notice for key, notice in self._notices.items() if notice[1] > now}
        self._entries = self._flatten()
        self._ensure_rows(len(self._entries))
        for index, row in enumerate(self._rows):
            if index >= len(self._entries):
                row.hide()
                continue
            group, member, last = self._entries[index]
            item = group if member is None else member
            row.set_child(member is not None, last)
            pixmap = self._icon_for(group.path)
            if pixmap is not None:
                row.icon.setPixmap(pixmap)
            else:
                row.icon.clear()
            label = group.name
            if member is None and group.count > 1:
                chevron = CHEVRON_OPEN if group.key in self._expanded else CHEVRON_CLOSED
                label = f"{group.name} x{group.count}  {chevron}"
                row.setCursor(Qt.CursorShape.PointingHandCursor)
            else:
                row.unsetCursor()
            row.name.setText(label)
            row.name.setToolTip(f"PID {member.pid}" if member else group.path or group.name)
            if self._mode == "memory":
                row.value.setText(format_bytes(item.mem_bytes))
            else:
                row.value.setText(format_percent(item.cpu_percent))
            key = self._entry_key(group, member)
            if group.protected:
                row.set_kill_state("locked")
            elif key in self._notices:
                row.set_kill_state("notice", self._notices[key][0])
            elif self._confirm_key == key and now < self._confirm_until:
                row.set_kill_state("confirm", KILL_CONFIRM_TEXT)
            else:
                row.set_kill_state("idle")
            row.show()

    # -- killing ---------------------------------------------------------------------------

    def _on_kill_clicked(self, index: int) -> None:
        if index >= len(self._entries):
            return
        group, member, _ = self._entries[index]
        if group.protected:
            return
        key = self._entry_key(group, member)
        now = time.monotonic()
        if self._confirm_kill and not (self._confirm_key == key and now < self._confirm_until):
            self._confirm_key = key
            self._confirm_until = now + KILL_CONFIRM_SECONDS
            self._render()
            self._later(int(KILL_CONFIRM_SECONDS * 1000) + 50, self._expire_confirm)
            return
        self._confirm_key = None
        target = group if member is None else group._replace(pids=(member.pid,), count=1)
        result = self._killer(target, self._own_pids)
        if result.killed:
            text = "Ended"
        elif result.denied:
            text = "Denied"
        else:
            text = "Gone"
        self._notices[key] = (text, now + NOTICE_SECONDS)
        self._render()
        self._later(int(NOTICE_SECONDS * 1000) + 50, self._render)
        self._later(400, self._scan)  # show the new list soon after the kill

    def _expire_confirm(self) -> None:
        if self._confirm_key is not None and time.monotonic() >= self._confirm_until:
            self._confirm_key = None
            self._render()
