"""Universal search: one ranked list of shortcuts, programs, files, icons and everything else.

Unlike ``file_search`` (which needs a prefix such as ``/``), this provider has no prefix, so it
runs on every normal query and adds its results below the app results. Results are grouped by
kind, in the order set by ``order`` (default: shortcuts, programs, files, icons, other), and
ranked by match quality inside each group.

Best with the Everything backend. Per-kind queries use Everything's ``ext:`` filter, so every
group gets its own results even when thousands of files match.
"""

import logging
import os
import re
from threading import Event
from typing import Any

from core.utils.icons.sources import FileIcon
from core.widgets.services.quick_launch.base_provider import ProviderResult
from core.widgets.services.quick_launch.file_index import KIND_EXTS, KINDS, NativeIndexBackend, kind_of
from core.widgets.services.quick_launch.fuzzy import fuzzy_score
from core.widgets.services.quick_launch.providers.file_search import (
    FileSearchProvider,
    _DiskSearchBackend,
    _EverythingBackend,
    _format_size,
)
from core.widgets.services.quick_launch.providers.resources.icons import ICON_SEARCH

_LABELS = {
    "shortcuts": "Shortcuts",
    "programs": "Programs",
    "files": "Files",
    "icons": "Icons & images",
    "other": "Other",
}
_KINDS: dict[str, tuple[str, tuple[str, ...]]] = {kind: (_LABELS[kind], KIND_EXTS[kind]) for kind in KINDS}
DEFAULT_ORDER = ("shortcuts", "programs", "files", "icons", "other")

_UNSAFE_QUERY_CHARS = re.compile(r'[<>|"!]')


def _everything_exts(exts: tuple[str, ...]) -> str:
    return ";".join(e.lstrip(".") for e in exts)


_ALL_KNOWN_EXTS = _everything_exts(tuple(ext for exts in KIND_EXTS.values() for ext in exts))


class UniversalSearchProvider(FileSearchProvider):
    """Search shortcuts, programs, files, icons and folders in one grouped, ranked list."""

    name = "universal_search"
    display_name = "Universal Search"
    input_placeholder = "Search everything..."
    icon = ICON_SEARCH

    def __init__(self, config: dict[str, Any] | None = None):
        super().__init__(config)
        cfg = self.config
        order = [k for k in cfg.get("order", DEFAULT_ORDER) if k in _KINDS]
        self._order: list[str] = list(dict.fromkeys(order))  # drop duplicates, keep order
        self._per_kind: int = max(1, int(cfg.get("per_kind", 6)))
        self._min_chars: int = max(1, int(cfg.get("min_chars", 2)))
        self._show_headers: bool = bool(cfg.get("show_headers", True))
        self._hide_app_duplicates: bool = bool(cfg.get("hide_app_duplicates", True))
        self._native = NativeIndexBackend(cfg, on_update=self._notify)
        if self._backend_name == "native":
            self._native.ensure_started()  # start indexing at launch so the first search is ready

    def _notify(self) -> None:
        """Ask the popup to re-run the current query (the index just got new data)."""
        if self.request_refresh is not None:
            self.request_refresh()

    def _get_backend(self):
        if self._backend_name == "native":
            self._native.ensure_started()
            return self._native
        if self._backend_name == "auto":
            if self._everything.is_running():
                return self._everything
            self._native.ensure_started()
            return self._native
        return super()._get_backend()

    # ---- searching -------------------------------------------------------------------------

    def _kind_query(self, kind: str, query: str) -> str:
        """Everything query that returns only one kind of result."""
        if kind == "files":
            return f"file: !ext:{_ALL_KNOWN_EXTS} {query}"
        exts = _everything_exts(_KINDS[kind][1])
        if kind == "other":
            return f"<folder: | ext:{exts}> {query}"
        return f"ext:{exts} {query}"

    def _fetch(self, backend: Any, query: str, limit: int, cancel_event: Event | None) -> list[dict[str, Any]]:
        if isinstance(backend, _DiskSearchBackend):
            return backend.search(query, limit, cancel_event=cancel_event)
        return backend.search(query, limit)

    def _collect(self, backend: Any, query: str, cancel_event: Event | None) -> dict[str, list[dict[str, Any]]]:
        """Raw results per kind."""
        grouped: dict[str, list[dict[str, Any]]] = {kind: [] for kind in self._order}
        fetch_limit = min(self._per_kind * 5, 100)  # fetch extra so ranking can pick the best matches

        if isinstance(backend, _EverythingBackend):
            for kind in self._order:
                if cancel_event is not None and cancel_event.is_set():
                    return grouped
                grouped[kind] = backend.search(self._kind_query(kind, query), fetch_limit)
            return grouped

        if isinstance(backend, NativeIndexBackend):
            for kind in self._order:
                if cancel_event is not None and cancel_event.is_set():
                    return grouped
                grouped[kind] = backend.search_kind(kind, query, fetch_limit)
            return grouped

        # Windows Search / disk search have no extension filter: one query, then sort into groups
        raw = self._fetch(backend, query, min(self._per_kind * len(self._order) * 8, 200), cancel_event)
        for item in raw:
            kind = kind_of(item["name"], item["is_folder"])
            if kind in grouped:
                grouped[kind].append(item)
        return grouped

    @staticmethod
    def _rank(query: str, kind: str, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Best match first: exact name, then fuzzy tier, then shorter names, then alphabetical."""
        plain = re.sub(r"[*?\[\]]", "", query).strip().lower()

        def key(item: dict[str, Any]) -> tuple[float, int, str]:
            name = item["name"]
            stem = name if item["is_folder"] else os.path.splitext(name)[0]
            if plain and stem.lower() == plain:
                score = 10.0
            else:
                score = float(fuzzy_score(plain, stem) or 0) if plain else 0.0
            return (-score, len(stem), stem.lower())

        return sorted(items, key=key)

    # ---- results ---------------------------------------------------------------------------

    def get_results(self, text: str, **kwargs: Any) -> list[ProviderResult]:
        cancel_event: Event | None = kwargs.get("cancel_event")
        query = _UNSAFE_QUERY_CHARS.sub(" ", text.strip()).strip()
        if len(query) < self._min_chars or not self._order:
            return []

        backend = self._get_backend()
        if backend is None:
            return []
        if isinstance(backend, _DiskSearchBackend) and self._backend_name == "auto":
            # Walking every drive on each keystroke is too heavy: only with backend: disk
            return []

        try:
            grouped = self._collect(backend, query, cancel_event)
        except Exception as e:
            logging.debug("Universal search error: %s", e)
            return []

        app_paths = self._app_paths() if self._hide_app_duplicates else set()
        show_path = self.config.get("show_path", True)
        home = os.path.expanduser("~")
        results: list[ProviderResult] = []

        for kind in self._order:
            if cancel_event is not None and cancel_event.is_set():
                return []
            items = [i for i in grouped.get(kind, []) if i["path"] and i["path"].lower() not in app_paths]
            items = self._rank(query, kind, items)[: self._per_kind]
            if not items:
                continue
            if self._show_headers:
                results.append(ProviderResult(title=_KINDS[kind][0], provider=self.name, is_separator=True))
            for item in items:
                results.append(self._to_result(kind, item, show_path, home))
        if not results and isinstance(backend, NativeIndexBackend) and not backend.ready:
            results.append(
                ProviderResult(
                    title="Indexing files...",
                    description="Results will appear as soon as the first index is built",
                    icon_char=ICON_SEARCH,
                    provider=self.name,
                )
            )
        return results

    def _to_result(self, kind: str, item: dict[str, Any], show_path: bool, home: str) -> ProviderResult:
        path, name, is_folder, size = item["path"], item["name"], item["is_folder"], item["size"]
        title = os.path.splitext(name)[0] if kind == "shortcuts" else name

        description = ""
        if show_path:
            parent = os.path.dirname(path)
            if parent.startswith(home):
                parent = "~" + parent[len(home) :]
            if kind == "shortcuts":
                target = self._shortcut_target(path)
                description = f"{target}" if target else parent
            else:
                size_str = _format_size(size) if size and not is_folder else ""
                description = f"{size_str} - {parent}" if size_str else parent

        return ProviderResult(
            title=title,
            description=description,
            icon_source=FileIcon(path),
            provider=self.name,
            id=path,
            action_data={"path": path, "is_folder": is_folder, "kind": kind},
            preview=self._build_file_preview(path, name, is_folder, size) if self.show_preview else {},
        )

    @staticmethod
    def _shortcut_target(path: str) -> str:
        """Where a .lnk points to (empty for .url files or unreadable shortcuts)."""
        if not path.lower().endswith(".lnk"):
            return ""
        try:
            from core.utils.win32.bindings.shell32 import read_shortcut

            shortcut = read_shortcut(path)
            return shortcut.target if shortcut is not None and shortcut.target else ""
        except Exception:
            return ""

    @staticmethod
    def _app_paths() -> set[str]:
        """Paths the apps provider already lists, so the same shortcut is not shown twice."""
        try:
            from core.widgets.services.quick_launch.service import QuickLaunchService

            return {path.lower() for _, path, _ in QuickLaunchService.instance().apps}
        except Exception:
            return set()
