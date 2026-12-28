"""The packed file index: same results as the list based one it replaced, cache handling, threads."""

import bisect
import fnmatch
import gzip
import json
import ntpath
import os
import posixpath
import random
import re
import threading
import types

import pytest

from core.widgets.services.quick_launch import file_index as fi

NATIVE_ROOT = "C:\\base" if os.name == "nt" else "/base"
PIECES = [
    *("report", "Report", "REPORT", "data", "a", "b", "x", "zz", " ", ".", "-", "_", "(1)", "[2]"),
    *("é", "Ü", "ß", "İ", "ΟΔΟΣ", "отчёт", "文档", "🎉", "\udcff", "\ud800"),
]
EXTS = ["", ".txt", ".TXT", ".lnk", ".exe", ".png", ".dll", ".Mui", ".tar.gz"]


class Entry:
    def __init__(self, path, name, is_folder, size):
        self.path, self.name, self.folder, self.size = path, name, is_folder, size

    def is_dir(self, follow_symlinks=True):
        return self.folder

    def is_symlink(self):
        return False

    def is_junction(self):
        return False

    def stat(self, follow_symlinks=True):
        return types.SimpleNamespace(st_size=self.size)


class Listing(list):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def use_virtual_disk(monkeypatch, tree, flavor, sep):
    """Make the module crawl `tree` ({folder: [(name, is_folder, size)]}) with the given path rules."""

    def scandir(directory):
        prefix = directory if directory.endswith(sep) else directory + sep
        return Listing(Entry(prefix + n, n, d, s) for n, d, s in tree.get(directory, []))

    shim = types.SimpleNamespace(
        path=flavor, sep=sep, scandir=scandir, makedirs=os.makedirs, replace=os.replace, stat=os.stat
    )
    monkeypatch.setattr(fi, "os", shim)


def random_tree(rng, root, sep, folders=80):
    def name():
        return "".join(rng.choice(PIECES) for _ in range(rng.randint(1, 4))).strip() or "n"

    tree: dict[str, list] = {root: []}
    for _ in range(folders):
        parent = rng.choice(list(tree))
        child = name()
        path = parent + child if parent.endswith(sep) else parent + sep + child
        if path not in tree:
            tree[parent].append((child, True, 0))
            tree[path] = []
    for items in tree.values():
        for _ in range(rng.randint(0, 25)):
            items.append((name() + rng.choice(EXTS), False, rng.choice([0, 1, 300, 2**33])))
        rng.shuffle(items)
    return tree


def scanned(root, cache_path=""):
    index = fi.FileIndex()
    index._roots = [root]
    index._signature = "test"
    index._cache_path = cache_path
    index._scan(publish_partial=True)
    return index


# ---- the previous implementation, kept as the reference ----------------------------------


def old_search_names(rows, literals, wild, limit):
    names = [fi.os.path.basename(path).lower() for path, _, _ in rows]
    starts, pos = [], 0
    for name in names:
        starts.append(pos)
        pos += len(name) + 1
    blob = "\n".join(names) + "\n" if names else ""
    found: list[int] = []
    if not starts:
        return found
    if literals:
        anchor = max(literals, key=len)
        pos = 0
        while len(found) < limit:
            pos = blob.find(anchor, pos)
            if pos < 0:
                break
            i = bisect.bisect_right(starts, pos) - 1
            end = blob.find("\n", starts[i])
            name = blob[starts[i] : end]
            if all(t in name for t in literals) and all(p.match(name) for p in wild):
                found.append(i)
            pos = end + 1
        return found
    for i, start in enumerate(starts):
        name = blob[start : blob.find("\n", start)]
        if all(p.match(name) for p in wild):
            found.append(i)
            if len(found) >= limit:
                break
    return found


def old_search(index, rows, query, candidate_limit):
    literals, wild = [], []
    for token in query.lower().split():
        if any(c in token for c in "*?[]"):
            wild.append(re.compile(fnmatch.translate(token)))
        else:
            literals.append(token)
    if not literals and not wild:
        return []
    return [index._entry(*rows[i]) for i in old_search_names(rows, literals, wild, candidate_limit)]


def rows_by_kind(index):
    rows = {kind: [] for kind in fi.KINDS}
    for path, is_folder, size in index._crawl(index._roots):
        rows[fi.kind_of(fi.os.path.basename(path), is_folder)].append((path, is_folder, size))
    return rows


def random_queries(rng, rows, count):
    names = [fi.os.path.basename(r[0]) for items in rows.values() for r in items]
    queries = ["*", "*.txt", "?????", "report", "report .txt", "[a-c]*", "nothing-here", "", "   ", "İ", "\udcff"]
    for _ in range(count):
        tokens = []
        for _ in range(rng.choice([1, 1, 2, 3])):
            name = rng.choice(names)
            start = rng.randrange(len(name))
            token = name[start : start + rng.randint(1, 6)]
            wrap = rng.choice(["{}", "{}", "{}", "*{}", "{}*", "?{}", "*{}*"])
            tokens.append(wrap.format(token.upper() if rng.random() < 0.3 else token))
        queries.append(" ".join(tokens))
    return queries


FLAVORS = [
    pytest.param(ntpath, "\\", "C:\\", id="drive-root"),
    pytest.param(ntpath, "\\", "\\\\server\\share", id="unc"),
    pytest.param(ntpath, "\\", "D:\\My Files\\a.b c", id="spaces-dots"),
    pytest.param(posixpath, "/", "/home/me", id="posix"),
]


@pytest.mark.parametrize("flavor,sep,root", FLAVORS)
def test_same_results_as_before(monkeypatch, flavor, sep, root):
    rng = random.Random(f"{root}")
    use_virtual_disk(monkeypatch, random_tree(rng, root, sep), flavor, sep)
    # Small blocks and limit, so both are crossed many times
    monkeypatch.setattr(fi, "_SEGMENT_SIZE", 7)
    monkeypatch.setattr(fi, "_PARTIAL_PUBLISH_EVERY", 50)
    monkeypatch.setattr(fi, "_CANDIDATE_LIMIT", 40)
    index = scanned(root)
    rows = rows_by_kind(index)
    assert index.count == sum(map(len, rows.values()))
    for query in random_queries(rng, rows, 250):
        for kind in fi.KINDS:
            assert index.search_kind(kind, query, 30) == old_search(index, rows[kind], query, 40), (kind, query)


def test_removed_and_added_entries_on_top_of_the_snapshot(monkeypatch):
    tree = {
        "C:\\r": [("Sub", True, 0), ("report.txt", False, 1)],
        "C:\\r\\Sub": [("report two.txt", False, 2)],
    }
    use_virtual_disk(monkeypatch, tree, ntpath, "\\")
    index = scanned("C:\\r")

    def paths():
        return [r["path"] for r in index.search_kind("files", "report", 30)]

    index._apply_event(2, "c:\\R\\SUB")
    assert paths() == ["C:\\r\\report.txt"]
    index._add("C:\\r\\report.txt", False, 9)
    assert [r["size"] for r in index.search_kind("files", "report", 30)] == [9]


def test_real_folder_with_live_changes(tmp_path):
    (tmp_path / "Sub").mkdir()
    (tmp_path / "Sub" / "Alpha Report.TXT").write_bytes(b"abc")
    index = scanned(str(tmp_path))
    found = index.search_kind("files", "alpha", 10)
    assert found == [
        {"path": str(tmp_path / "Sub" / "Alpha Report.TXT"), "name": "Alpha Report.TXT", "is_folder": False, "size": 3}
    ]
    new = tmp_path / "alpha new.txt"
    new.write_bytes(b"")
    index._apply_event(1, str(new))
    assert len(index.search_kind("files", "alpha", 10)) == 2
    index._apply_event(2, str(tmp_path / "Sub"))
    assert [r["name"] for r in index.search_kind("files", "alpha", 10)] == ["alpha new.txt"]


def all_results(index, queries):
    return [index.search_kind(kind, q, 100) for q in queries for kind in fi.KINDS]


def cached(monkeypatch, tmp_path):
    rng = random.Random(5)
    use_virtual_disk(monkeypatch, random_tree(rng, NATIVE_ROOT, os.sep), os.path, os.sep)
    monkeypatch.setattr(fi, "_SEGMENT_SIZE", 16)
    cache = str(tmp_path / "index.json.gz")
    return scanned(NATIVE_ROOT, cache), cache


def fresh(cache, signature="test"):
    index = fi.FileIndex()
    index._cache_path, index._signature = cache, signature
    return index


def test_cache_round_trip(monkeypatch, tmp_path):
    index, cache = cached(monkeypatch, tmp_path)
    loaded = fresh(cache)
    assert loaded._load_cache() and loaded.ready and loaded.count == index.count
    queries = ["report", "*.txt", "a", "é", "🎉", "\udcff", "data *x*"]
    assert all_results(loaded, queries) == all_results(index, queries)


def test_unusable_cache_is_ignored(monkeypatch, tmp_path):
    _, cache = cached(monkeypatch, tmp_path)
    with open(cache, "rb") as f:
        good = f.read()
    assert not fresh(cache, "other settings")._load_cache()

    old = {"signature": "test", "paths": ["a.txt"], "folders": "0", "sizes": [1]}
    bad = {
        "old format": gzip.compress(json.dumps(old).encode()),
        "empty": b"",
        "not gzip": b"garbage",
        "cut off": good[: len(good) // 2],
        "damaged": good[:-8] + bytes(8),
        "bad body": gzip.compress(gzip.decompress(good)[:-5]),
    }
    for label, content in bad.items():
        with open(cache, "wb") as f:
            f.write(content)
        index = fresh(cache)
        assert not index._load_cache(), label
        assert not index.ready and index.count == 0, label


def test_searching_while_scanning_and_applying_changes(monkeypatch):
    rng = random.Random(9)
    tree = random_tree(rng, "C:\\t", "\\", folders=300)
    use_virtual_disk(monkeypatch, tree, ntpath, "\\")
    monkeypatch.setattr(fi, "_SEGMENT_SIZE", 32)
    monkeypatch.setattr(fi, "_PARTIAL_PUBLISH_EVERY", 100)
    index = fi.FileIndex()
    index._roots = ["C:\\t"]
    errors: list[BaseException] = []
    done = threading.Event()

    def search():
        try:
            while not done.is_set():
                for kind in fi.KINDS:
                    for result in index.search_kind(kind, "a", 50):
                        assert "a" in result["name"].lower()
                        assert result["path"].endswith("\\" + result["name"])
        except BaseException as e:
            errors.append(e)

    def change():
        try:
            n = 0
            while not done.is_set():
                n += 1
                index._apply_batch([(2, f"C:\\t\\gone{n % 50}")])
        except BaseException as e:
            errors.append(e)

    threads = [threading.Thread(target=search), threading.Thread(target=change)]
    for thread in threads:
        thread.start()
    try:
        for n in range(5):
            index._scan(publish_partial=n == 0)
    finally:
        done.set()
        for thread in threads:
            thread.join(10)
    assert not errors
