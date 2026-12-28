"""Built-in file name index, so universal search does not need the Everything app.

It works like Everything's core idea, without the NTFS tricks:

* A background thread walks the configured folders once and keeps only names, paths and sizes.
  The index is cached on disk, so the next start can search straight away.
* File names are stored per kind (shortcuts, programs, files, icons, other) as lowercase UTF-8
  blocks. A search is a plain C-speed ``bytes.find`` over those blocks, so it stays fast even
  with a million files.
* There is no Python object per file: names, sizes and folder ids are packed into byte strings and
  arrays, and each folder path is stored once. Full paths are rebuilt only for search candidates.
* On Windows, ``ReadDirectoryChangesW`` watchers report creates, deletes and renames, which are
  applied on top of the snapshot right away. A periodic rescan fixes anything that was missed.
"""

import atexit
import bisect
import ctypes
import fnmatch
import gzip
import json
import logging
import os
import re
import struct
import sys
import threading
import time
from array import array
from collections import deque
from collections.abc import Callable, Iterator
from typing import Any

INDEX_VERSION = 2
_CACHE_MAGIC = b"YIDX2\n"

SHORTCUT_EXTS = (".lnk", ".url", ".appref-ms")
PROGRAM_EXTS = (".exe", ".msi", ".bat", ".cmd", ".com", ".scr", ".msix", ".appx")
ICON_EXTS = (".ico", ".icns", ".png", ".svg", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
OTHER_EXTS = (".dll", ".sys", ".mui", ".tmp", ".bak", ".cab", ".pyc")  # folders also count as "other"

# "files" has no extension list: it is every file that is not in another kind.
KIND_EXTS: dict[str, tuple[str, ...]] = {
    "shortcuts": SHORTCUT_EXTS,
    "programs": PROGRAM_EXTS,
    "files": (),
    "icons": ICON_EXTS,
    "other": OTHER_EXTS,
}
KINDS = tuple(KIND_EXTS)
_EXT_TO_KIND: dict[str, str] = {ext: kind for kind, exts in KIND_EXTS.items() for ext in exts}

DEFAULT_EXCLUDE = (
    "$recycle.bin",
    "system volume information",
    "$windows.~bt",
    "$windows.~ws",
    "node_modules",
    ".git",
    "__pycache__",
)

_CANDIDATE_LIMIT = 3000
_REBUILD_AFTER_CHANGES = 20000
_DEFAULT_EVENT_DELAY_MS = 500
_PARTIAL_PUBLISH_EVERY = 150_000
_SEGMENT_SIZE = 16_384  # entries per packed block

Row = tuple[str, bool, int]  # path, is_folder, size


def kind_of(name: str, is_folder: bool) -> str:
    """Return which group a file or folder belongs to."""
    if is_folder:
        return "other"
    return _EXT_TO_KIND.get(os.path.splitext(name)[1].lower(), "files")


def _key(path: str) -> str:
    return os.path.normcase(path)


def _has_wildcard(token: str) -> bool:
    return any(c in token for c in "*?[]")


def _encode(text: str) -> bytes:
    """UTF-8 that also accepts the lone surrogates Windows allows in file names."""
    return text.encode("utf-8", "surrogatepass")


def _decode(data: bytes | bytearray) -> str:
    return data.decode("utf-8", "surrogatepass")


class _Folders:
    """The folder prefixes of one snapshot, stored once and shared by all kinds.

    A prefix is everything in a path before the name, separator included. The table is only
    appended to, so segments that are already published stay valid while a scan adds more.
    """

    __slots__ = ("blob", "offsets", "_last")

    def __init__(self, blob: bytes | bytearray | None = None, offsets: array[int] | None = None):
        self.blob = bytearray() if blob is None else blob
        self.offsets = array("I", [0]) if offsets is None else offsets
        self._last: str | None = None

    def __len__(self) -> int:
        return len(self.offsets) - 1

    def add(self, prefix: str) -> int:
        """Id of a prefix. A crawl lists a folder in one go, so only the previous one is compared."""
        if prefix != self._last:
            self.blob += _encode(prefix)
            self.offsets.append(len(self.blob))
            self._last = prefix
        return len(self.offsets) - 2

    def get(self, i: int) -> bytes | bytearray:
        return self.blob[self.offsets[i] : self.offsets[i + 1]]


class _Segment:
    """An immutable block of entries, packed column by column."""

    # In cache file order
    COLUMNS = ("lower", "starts", "names", "name_starts", "folder_ids", "sizes", "flags")
    TYPECODES = {"starts": "I", "name_starts": "I", "folder_ids": "I", "sizes": "q"}

    __slots__ = COLUMNS

    lower: bytes  # lowercase names, each followed by "\n"
    starts: array[int]  # where each name begins in `lower`
    names: bytes  # names as on disk, only for those that differ from the lowercase form
    name_starts: array[int]  # one more than there are entries; an empty slice means "same as lower"
    folder_ids: array[int]
    sizes: array[int]
    flags: bytes  # 1 = folder

    def __init__(self, **columns: Any):
        for column in self.COLUMNS:
            setattr(self, column, columns[column])

    def __len__(self) -> int:
        return len(self.starts)

    def name(self, i: int) -> bytes:
        """The name of an entry as on disk, encoded."""
        a, b = self.name_starts[i], self.name_starts[i + 1]
        if a != b:
            return self.names[a:b]
        end = self.starts[i + 1] if i + 1 < len(self.starts) else len(self.lower)
        return self.lower[self.starts[i] : end - 1]

    def matches(self, literals: list[bytes], wild: list[re.Pattern[str]]) -> Iterator[int]:
        """Indexes, in order, of names that contain every literal and match every wildcard pattern."""
        lower, starts = self.lower, self.starts
        if literals:
            count = len(starts)
            anchor = max(literals, key=len)
            others = [t for t in literals if t != anchor]
            i = 0
            pos = lower.find(anchor)
            while pos >= 0:
                # Hits only move forward, so entries before `i` need not be searched again
                i = bisect.bisect_right(starts, pos, i) - 1
                end = starts[i + 1] if i + 1 < count else len(lower)  # where the next name begins
                for other in others:
                    if lower.find(other, starts[i], end - 1) < 0:
                        break
                else:
                    if not wild or _match_all(wild, _decode(lower[starts[i] : end - 1])):
                        yield i
                i += 1
                if i == count:
                    return
                pos = lower.find(anchor, end)
            return
        # Only wildcards (e.g. "*.txt"): check every name. Decoding the whole block at once is much
        # faster than decoding the names one by one.
        names = _decode(lower).split("\n")
        names.pop()
        if len(names) != len(starts):  # a name with a newline in it (not possible on Windows)
            names = [_decode(lower[start : lower.find(b"\n", start)]) for start in starts]
        for i, name in enumerate(names):
            if _match_all(wild, name):
                yield i


def _match_all(patterns: list[re.Pattern[str]], name: str) -> bool:
    return all(p.match(name) for p in patterns)


class _Builder:
    """Collects the entries of one kind and packs them into segments as they arrive."""

    def __init__(self, folders: _Folders):
        self.folders = folders
        self.segments: list[_Segment] = []
        self._reset()

    def _reset(self) -> None:
        self._lower = bytearray()
        self._starts = array("I")
        self._names = bytearray()
        self._name_starts = array("I", [0])
        self._folder_ids = array("I")
        self._sizes = array("q")
        self._flags = bytearray()

    def add(self, prefix: str, name: str, is_folder: bool, size: int) -> None:
        lower = name.lower()
        self._starts.append(len(self._lower))
        self._lower += _encode(lower)
        self._lower += b"\n"
        if lower != name:
            self._names += _encode(name)
        self._name_starts.append(len(self._names))
        self._folder_ids.append(self.folders.add(prefix))
        self._sizes.append(size)
        self._flags.append(is_folder)
        if len(self._starts) >= _SEGMENT_SIZE:
            self.flush()

    def flush(self) -> None:
        """Turn what has been collected into a segment (copies, so the sizes are exact)."""
        if not self._starts:
            return
        self.segments.append(
            _Segment(
                lower=bytes(self._lower),
                starts=self._starts[:],
                names=bytes(self._names),
                name_starts=self._name_starts[:],
                folder_ids=self._folder_ids[:],
                sizes=self._sizes[:],
                flags=bytes(self._flags),
            )
        )
        self._reset()


class _Bucket:
    """Immutable per-kind search structure."""

    __slots__ = ("segments", "folders", "_length")

    def __init__(self, segments: list[_Segment], folders: _Folders):
        self.segments = segments
        self.folders = folders
        self._length = sum(map(len, segments))

    def __len__(self) -> int:
        return self._length

    def search(self, literals: list[str], wild: list[re.Pattern[str]], limit: int) -> list[tuple[str, str, bool, int]]:
        """(path, name, is_folder, size) of the first `limit` entries that match the query."""
        found: list[tuple[str, str, bool, int]] = []
        encoded = [_encode(t) for t in literals]
        folder_id, prefix = -1, ""  # matches often come from the same folder: decode it once
        for segment in self.segments:
            for i in segment.matches(encoded, wild):
                if segment.folder_ids[i] != folder_id:
                    folder_id = segment.folder_ids[i]
                    prefix = _decode(self.folders.get(folder_id))
                name = _decode(segment.name(i))
                found.append((prefix + name, name, bool(segment.flags[i]), segment.sizes[i]))
                if len(found) >= limit:
                    return found
        return found


def parse_query(query: str) -> tuple[list[str], list[re.Pattern[str]]]:
    """Split a query into plain words and wildcard patterns (all must match, case-insensitive)."""
    literals: list[str] = []
    wild: list[re.Pattern[str]] = []
    for token in query.lower().split():
        if _has_wildcard(token):
            wild.append(re.compile(fnmatch.translate(token)))
        else:
            literals.append(token)
    return literals, wild


class FileIndex:
    """Process-wide file name index. Use ``FileIndex.instance()``."""

    _instance: FileIndex | None = None
    _instance_lock = threading.Lock()

    @classmethod
    def instance(cls) -> FileIndex:
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
                atexit.register(cls._instance.stop)
            return cls._instance

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._snapshot: dict[str, _Bucket] = {}
        self._added: dict[str, tuple[str, bool, int, str]] = {}  # key -> (path, is_folder, size, kind)
        self._removed: set[str] = set()
        self._scan_events: list[tuple[int, str]] = []
        self._scanning = False
        self._ready = False
        self._count = 0

        self._signature = ""
        self._roots: list[str] = []
        self._exclude_names: set[str] = set()
        self._exclude_paths: tuple[str, ...] = ()
        self._cache_path = ""
        self._rescan_seconds = 0
        self._event_delay = _DEFAULT_EVENT_DELAY_MS / 1000
        self._watch = True
        self._on_update: Callable[[], None] | None = None

        self._stop = threading.Event()
        self._rescan = threading.Event()
        self._wake = threading.Event()
        self._queue: deque[tuple[int, str]] = deque()
        self._thread: threading.Thread | None = None
        self._handles: dict[int, Any] = {}
        self._watchers: list[threading.Thread] = []

    # ---- configuration -------------------------------------------------------------------

    @property
    def ready(self) -> bool:
        return self._ready

    @property
    def count(self) -> int:
        return self._count

    def configure(
        self,
        paths: list[str],
        exclude: list[str],
        cache_path: str = "",
        rescan_minutes: int = 30,
        watch: bool = True,
        event_delay_ms: int = _DEFAULT_EVENT_DELAY_MS,
        on_update: Callable[[], None] | None = None,
    ) -> None:
        """Start (or restart, if the settings changed) indexing. Safe to call repeatedly."""
        roots = self._expand_roots(paths)
        names = {e.lower() for e in exclude if not any(c in e for c in "\\/")}
        paths_ex = tuple(_key(os.path.normpath(os.path.expandvars(e))) for e in exclude if any(c in e for c in "\\/"))
        signature = json.dumps([roots, sorted(names), paths_ex, INDEX_VERSION])
        self._on_update = on_update
        if self._thread is not None and self._thread.is_alive() and signature == self._signature:
            self._rescan_seconds = max(0, rescan_minutes) * 60
            self._event_delay = max(0, event_delay_ms) / 1000
            return
        self.stop()
        self._stop = threading.Event()
        self._rescan = threading.Event()
        self._wake = threading.Event()
        self._queue = deque()
        self._signature = signature
        self._roots = roots
        self._exclude_names = names
        self._exclude_paths = paths_ex
        self._cache_path = cache_path
        self._rescan_seconds = max(0, rescan_minutes) * 60
        self._event_delay = max(0, event_delay_ms) / 1000
        self._watch = watch and sys.platform == "win32"
        self._ready = False
        self._thread = threading.Thread(target=self._run, name="quick-launch-file-index", daemon=True)
        self._thread.start()

    @staticmethod
    def _expand_roots(paths: list[str]) -> list[str]:
        roots: list[str] = []
        for p in paths:
            if p.strip().lower() == "drives":
                roots.extend(FileIndex._fixed_drives())
                continue
            full = os.path.normpath(os.path.expandvars(os.path.expanduser(p.strip())))
            if os.path.isdir(full) and full not in roots:
                roots.append(full)
        # Drop roots that are inside another root: they would be indexed twice
        keys = [_key(r) for r in roots]
        return [
            r
            for i, r in enumerate(roots)
            if not any(i != j and keys[i].startswith(keys[j].rstrip("\\/") + os.sep) for j in range(len(roots)))
        ]

    @staticmethod
    def _fixed_drives() -> list[str]:
        if sys.platform != "win32":
            return []
        drives: list[str] = []
        mask = ctypes.windll.kernel32.GetLogicalDrives()  # type: ignore[attr-defined]
        for i in range(26):
            if mask & (1 << i):
                root = f"{chr(65 + i)}:\\"
                if ctypes.windll.kernel32.GetDriveTypeW(root) == 3:  # type: ignore[attr-defined]  # DRIVE_FIXED
                    drives.append(root)
        return drives

    def stop(self) -> None:
        self._stop.set()
        self._rescan.set()
        self._wake.set()
        if sys.platform == "win32":
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CancelIoEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            for handle in list(self._handles.values()):
                k32.CancelIoEx(handle, None)
        self._handles.clear()

    def request_rescan(self) -> None:
        self._rescan.set()

    # ---- searching -----------------------------------------------------------------------

    def search_kind(self, kind: str, query: str, limit: int) -> list[dict[str, Any]]:
        """Entries of one kind whose name matches every word of the query."""
        literals, wild = parse_query(query)
        if not literals and not wild:
            return []
        results: list[dict[str, Any]] = []
        with self._lock:
            bucket = self._snapshot.get(kind)
            added = [v for v in self._added.values() if v[3] == kind]
            removed = set(self._removed)
        # A file that was deleted and created again (an editor saving) is in the snapshot and in `added`
        replaced = {_key(path) for path, _, _, _ in added}
        if bucket is not None:
            for path, name, is_folder, size in bucket.search(literals, wild, _CANDIDATE_LIMIT):
                if removed and self._is_removed(path, removed):
                    continue
                if replaced and _key(path) in replaced:
                    continue
                results.append({"path": path, "name": name, "is_folder": is_folder, "size": size})
        for path, is_folder, size, _ in added:
            name = os.path.basename(path).lower()
            if all(t in name for t in literals) and all(p.match(name) for p in wild):
                results.append(self._entry(path, is_folder, size))
        return results

    @staticmethod
    def _entry(path: str, is_folder: bool, size: int) -> dict[str, Any]:
        return {"path": path, "name": os.path.basename(path), "is_folder": is_folder, "size": size}

    @staticmethod
    def _is_removed(path: str, removed: set[str]) -> bool:
        """True if the path, or any folder above it, was deleted or renamed since the snapshot."""
        current = _key(path)
        while current:
            if current in removed:
                return True
            parent = os.path.dirname(current)
            if parent == current:
                return False
            current = parent
        return False

    # ---- background work -----------------------------------------------------------------

    def _run(self) -> None:
        stop = self._stop
        try:
            if self._load_cache():
                logging.info("Quick Launch index: loaded %s entries from cache", f"{self._count:,}")
            if self._watch:
                self._start_watchers()
            while not stop.is_set():
                self._scan(publish_partial=not self._ready)
                if stop.is_set():
                    return
                self._rescan.clear()
                # Wait for the next rescan time, or for an explicit request (journal overflow)
                self._rescan.wait(self._rescan_seconds or None)
                if stop.is_set():
                    return
        except Exception:
            logging.exception("Quick Launch file index stopped")

    def _scan(self, publish_partial: bool) -> None:
        started = time.time()
        with self._lock:
            self._scanning = True
            self._scan_events = []
        folders = _Folders()
        builders = {kind: _Builder(folders) for kind in KINDS}
        total = 0
        for path, is_folder, size in self._crawl(self._roots):
            name = os.path.basename(path)
            builders[kind_of(name, is_folder)].add(path[: len(path) - len(name)], name, is_folder, size)
            total += 1
            if publish_partial and total % _PARTIAL_PUBLISH_EVERY == 0:
                self._publish(builders, folders, final=False)
        if self._stop.is_set():
            with self._lock:
                self._scanning = False
            return
        snapshot = self._publish(builders, folders, final=True)
        logging.info("Quick Launch index: %s entries in %.1fs", f"{total:,}", time.time() - started)
        self._save_cache(snapshot, folders)

    def _crawl(self, roots: list[str]) -> Iterator[Row]:
        stack = list(roots)
        visited = 0
        while stack:
            if self._stop.is_set():
                return
            directory = stack.pop()
            try:
                iterator = os.scandir(directory)
            except OSError:
                continue
            with iterator:
                for entry in iterator:
                    try:
                        is_dir = entry.is_dir(follow_symlinks=False)
                        if is_dir and self._is_excluded(entry.name, entry.path):
                            continue
                        is_link = entry.is_symlink() or (is_dir and getattr(entry, "is_junction", lambda: False)())
                        size = 0 if is_dir else entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
                    yield entry.path, is_dir, size
                    if is_dir and not is_link:
                        stack.append(entry.path)
            visited += 1
            if visited % 200 == 0:
                time.sleep(0.001)  # stay out of the UI thread's way

    def _is_excluded(self, name: str, path: str) -> bool:
        if name.lower() in self._exclude_names:
            return True
        if self._exclude_paths:
            return _key(path).startswith(self._exclude_paths)
        return False

    def _publish(self, builders: dict[str, _Builder], folders: _Folders, final: bool) -> dict[str, _Bucket]:
        for builder in builders.values():
            builder.flush()
        snapshot = {kind: _Bucket(list(b.segments), folders) for kind, b in builders.items()}
        count = sum(len(b) for b in snapshot.values())
        with self._lock:
            self._snapshot = snapshot
            self._count = count
            if final:
                self._added.clear()
                self._removed.clear()
                self._scanning = False
                events, self._scan_events = self._scan_events, []
                for action, path in events:  # changes that happened while scanning
                    self._apply_event(action, path)
            self._ready = True
        if self._on_update is not None:
            try:
                self._on_update()
            except Exception:
                pass
        return snapshot

    # ---- cache ---------------------------------------------------------------------------

    def _load_cache(self) -> bool:
        if not self._cache_path or not os.path.isfile(self._cache_path):
            return False
        try:
            with gzip.open(self._cache_path, "rb") as f:
                if f.read(len(_CACHE_MAGIC)) != _CACHE_MAGIC:
                    return False  # an older format: the next scan replaces it
                header = json.loads(f.readline())
                if header["signature"] != self._signature or header["layout"] != self._cache_layout():
                    return False

                def read(length: int) -> bytes:
                    data = f.read(length)
                    if len(data) != length:
                        raise ValueError("truncated")
                    return data

                blob_length, offsets_length = header["folders"]
                folders = _Folders(read(blob_length), array("I", read(offsets_length)))
                builders = {kind: _Builder(folders) for kind in KINDS}
                # One line of column lengths before each segment. Reading to the end checks the CRC.
                while line := f.readline():
                    kind, lengths = json.loads(line)
                    columns: dict[str, Any] = {}
                    for column, length in zip(_Segment.COLUMNS, lengths, strict=True):
                        data = read(length)
                        code = _Segment.TYPECODES.get(column)
                        columns[column] = array(code, data) if code else data
                    builders[kind].segments.append(_Segment(**columns))
            self._publish(builders, folders, final=False)
            return True
        except Exception as e:
            logging.debug("Quick Launch index cache ignored: %s", e)
            return False

    @staticmethod
    def _cache_layout() -> list[Any]:
        """The arrays are stored as raw memory, so a cache only fits a machine with the same layout."""
        return [sys.byteorder, array("I").itemsize, array("q").itemsize]

    def _save_cache(self, snapshot: dict[str, _Bucket], folders: _Folders) -> None:
        if not self._cache_path:
            return
        try:
            os.makedirs(os.path.dirname(self._cache_path), exist_ok=True)
            tmp = self._cache_path + ".tmp"
            with gzip.open(tmp, "wb", compresslevel=3) as f:
                header = {
                    "signature": self._signature,
                    "layout": self._cache_layout(),
                    "folders": [len(folders.blob), len(folders.offsets) * folders.offsets.itemsize],
                }
                f.write(_CACHE_MAGIC + json.dumps(header).encode("ascii") + b"\n")
                f.write(folders.blob)
                f.write(memoryview(folders.offsets).cast("B"))
                for kind, bucket in snapshot.items():
                    for segment in bucket.segments:
                        columns = [memoryview(getattr(segment, c)).cast("B") for c in _Segment.COLUMNS]
                        f.write(json.dumps([kind, [len(c) for c in columns]]).encode("ascii") + b"\n")
                        for column in columns:
                            f.write(column)
            os.replace(tmp, self._cache_path)
        except Exception as e:
            logging.debug("Quick Launch index cache not saved: %s", e)

    # ---- live changes --------------------------------------------------------------------

    def _on_event(self, action: int, path: str) -> None:
        """Called by the watchers: 1 added, 2 removed, 4 renamed (old name), 5 renamed (new name)."""
        if self._event_delay > 0:
            # A burst (a build, an extract, a browser cache) is gathered and applied as one batch
            self._queue.append((action, path))
            self._wake.set()
            return
        with self._lock:
            if self._scanning:
                self._scan_events.append((action, path))
            self._apply_event(action, path)
            if len(self._added) + len(self._removed) > _REBUILD_AFTER_CHANGES:
                self._rescan.set()

    def _flush_loop(self, stop: threading.Event, wake: threading.Event) -> None:
        """Apply the queued changes once per delay, for as long as changes keep coming."""
        while not stop.is_set():
            wake.wait()
            if stop.is_set() or stop.wait(self._event_delay):
                return
            wake.clear()
            batch: list[tuple[int, str]] = []
            while True:
                try:
                    batch.append(self._queue.popleft())
                except IndexError:
                    break
            if not batch:
                continue
            try:
                self._apply_batch(batch)
            except Exception:
                logging.debug("Quick Launch index: could not apply %d changes", len(batch), exc_info=True)

    def _apply_batch(self, batch: list[tuple[int, str]]) -> None:
        """Apply many changes at once. The disk is read before the lock is taken, so searches never wait on it."""
        # An add followed by the removal of that path, or of a folder above it, ends up as nothing,
        # and so does an add that is repeated. Those are not read from the disk.
        later_removed: set[str] = set()
        later_added: set[str] = set()
        planned: list[tuple[int, str]] = []
        for action, path in reversed(batch):
            key = _key(path)
            if action in (2, 4):
                later_removed.add(key)
            elif action in (1, 5):
                if key in later_added or self._is_removed(key, later_removed):
                    continue
                later_added.add(key)
            else:
                continue
            planned.append((action, path))
        planned.reverse()

        steps: list[tuple[str, list[Row]]] = []  # ("", rows) adds rows, (key, []) removes key
        for action, path in planned:
            if action in (2, 4):
                steps.append((_key(path), []))
            else:
                steps.append(("", self._read_new(path)))

        with self._lock:
            if self._scanning:
                self._scan_events.extend(batch)
            removals: list[str] = []
            for key, rows in steps:
                if key:
                    removals.append(key)
                    continue
                if removals:
                    self._remove_keys(removals)
                    removals = []
                for row in rows:
                    self._add(*row)
            if removals:
                self._remove_keys(removals)
            if len(self._added) + len(self._removed) > _REBUILD_AFTER_CHANGES:
                self._rescan.set()

    def _apply_event(self, action: int, path: str) -> None:
        if action in (2, 4):
            self._remove_keys([_key(path)])
        elif action in (1, 5):
            for row in self._read_new(path):
                self._add(*row)

    def _remove_keys(self, keys: list[str]) -> None:
        """Forget what was added under these paths, and hide them in the snapshot."""
        if len(keys) == 1:
            key = keys[0]
            stale = [k for k in self._added if k == key or k.startswith(key + os.sep)]
        else:  # one pass for all of them, instead of one pass for each
            gone = set(keys)
            stale = [k for k in self._added if self._is_removed(k, gone)]
        for added_key in stale:
            del self._added[added_key]
        self._removed.update(keys)

    def _read_new(self, path: str) -> list[Row]:
        """What a created or moved-in path adds: itself and, for a folder, everything in it."""
        name = os.path.basename(path)
        try:
            is_dir = os.path.isdir(path) and not os.path.islink(path)
            if is_dir and self._is_excluded(name, path):
                return []
            if any(self._is_excluded(part, path) for part in self._parents(path)):
                return []
            size = 0 if is_dir else os.stat(path).st_size
        except OSError:
            return []
        rows: list[Row] = [(path, is_dir, size)]
        if is_dir:  # a folder that was created or moved in arrives with its contents
            rows.extend(self._crawl([path]))
        return rows

    def _add(self, path: str, is_folder: bool, size: int) -> None:
        key = _key(path)
        self._removed.discard(key)
        self._added[key] = (path, is_folder, size, kind_of(os.path.basename(path), is_folder))

    @staticmethod
    def _parents(path: str) -> list[str]:
        parts: list[str] = []
        current = os.path.dirname(path)
        while current and os.path.dirname(current) != current:
            parts.append(os.path.basename(current))
            current = os.path.dirname(current)
        return parts

    def _start_watchers(self) -> None:
        for root in self._roots:
            thread = threading.Thread(target=self._watch_root, args=(root,), name="quick-launch-watch", daemon=True)
            thread.start()
            self._watchers.append(thread)
        flusher = threading.Thread(
            target=self._flush_loop, args=(self._stop, self._wake), name="quick-launch-index-flush", daemon=True
        )
        flusher.start()
        self._watchers.append(flusher)

    def _watch_root(self, root: str) -> None:
        """Block on ReadDirectoryChangesW for one root and feed the changes into the index."""
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.restype = ctypes.c_void_p
        k32.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
        ]
        k32.ReadDirectoryChangesW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        file_list_directory, share_all, open_existing, backup_semantics = 0x1, 0x7, 3, 0x02000000
        handle = k32.CreateFileW(root, file_list_directory, share_all, None, open_existing, backup_semantics, None)
        if handle is None or handle == ctypes.c_void_p(-1).value:
            logging.debug("Quick Launch index: cannot watch %s", root)
            return
        self._handles[id(threading.current_thread())] = handle
        size = 65536
        buffer = ctypes.create_string_buffer(size)
        returned = wintypes.DWORD()
        notify_names = 0x1 | 0x2  # FILE_NOTIFY_CHANGE_FILE_NAME | FILE_NOTIFY_CHANGE_DIR_NAME
        try:
            while not self._stop.is_set():
                ok = k32.ReadDirectoryChangesW(
                    handle, buffer, size, True, notify_names, ctypes.byref(returned), None, None
                )
                if not ok:
                    break
                if returned.value == 0:  # too many changes for the buffer: rebuild from disk
                    self._rescan.set()
                    continue
                raw = buffer.raw[: returned.value]
                offset = 0
                while True:
                    next_offset, action, name_length = struct.unpack_from("<III", raw, offset)
                    name = raw[offset + 12 : offset + 12 + name_length].decode("utf-16-le")
                    self._on_event(action, os.path.join(root, name))
                    if next_offset == 0:
                        break
                    offset += next_offset
        except Exception:
            logging.debug("Quick Launch index watcher for %s stopped", root, exc_info=True)
        finally:
            k32.CloseHandle(handle)


class NativeIndexBackend:
    """Search backend over the built-in index, with the same shape as the other file search backends."""

    def __init__(self, config: dict[str, Any], on_update: Callable[[], None] | None = None):
        self._config = config
        self._on_update = on_update
        self.index = FileIndex.instance()

    def ensure_started(self) -> None:
        cfg = self._config
        cache = ""
        try:
            from core.utils.system import app_data_path

            cache = str(app_data_path("quick_launch_file_index.json.gz"))
        except Exception:
            pass
        home_paths = ["~", "%ProgramData%", "%ProgramFiles%", "%ProgramFiles(x86)%"]
        self.index.configure(
            paths=list(cfg.get("index_paths", home_paths)),
            exclude=list(cfg.get("index_exclude", DEFAULT_EXCLUDE)),
            cache_path=cache,
            rescan_minutes=int(cfg.get("index_rescan_minutes", 30)),
            watch=bool(cfg.get("index_watch", True)),
            event_delay_ms=int(cfg.get("index_event_delay_ms", _DEFAULT_EVENT_DELAY_MS)),
            on_update=self._on_update,
        )

    @property
    def ready(self) -> bool:
        return self.index.ready

    def search_kind(self, kind: str, query: str, limit: int) -> list[dict[str, Any]]:
        return self.index.search_kind(kind, query, limit)
