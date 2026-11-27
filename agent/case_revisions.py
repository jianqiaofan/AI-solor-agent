"""设计案例的修订快照。

每写一次 design_case.json，先把磁盘上那一版存进 成果/revisions/，
这样改错了可以回到上一版，也看得出每次改了什么。

目录结构：
    成果/
      design_case.json          当前这一版
      revisions/
        r0.json                 第一次写之前的样子
        r1.json                 第二次写之前的样子
        ...
      revisions/index.json      每一版的说明，按新到旧排列
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REVISIONS_DIR = "revisions"
_MAX_KEEP = 50

# 修订号的样子：r0、r1、r2……
_REVISION = re.compile(r"^r(\d+)$")


def revisions_dir(case_path: Path) -> Path:
    """快照目录，跟 design_case.json 放在一起。"""
    return case_path.parent / REVISIONS_DIR


def index_path(case_path: Path) -> Path:
    return revisions_dir(case_path) / "index.json"


def current_revision(case: dict[str, Any]) -> str:
    """案例上记着的修订号。读不出来就按 r0 算。"""
    value = case.get("revision")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return "r0"


def next_revision(case: dict[str, Any] | None) -> str:
    """下一个修订号。比给的那个往后挪一格。

    没有案例时，第一版就是 r0。
    """
    if not case:
        return "r0"
    number = _revision_number(current_revision(case))
    return f"r{number + 1}"


def snapshot_path(case_path: Path, revision: str) -> Path:
    return revisions_dir(case_path) / f"{revision}.json"


def read_case(case_path: Path) -> dict[str, Any] | None:
    """读当前的设计案例。读不出来返回 None。"""
    try:
        data = json.loads(case_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def commit(
    case_path: Path,
    old: dict[str, Any] | None,
    new: dict[str, Any],
    note: str = "",
    changes: list[tuple[str, Any, Any]] | None = None,
) -> str:
    """存下旧版，给新版定下修订号。

    返回新版该用的修订号。
    """
    if old is None:
        # 磁盘上还没有这一版，第一版就是 r0。
        revision = "r0"
    else:
        revision = next_revision(old)
        store_snapshot(case_path, current_revision(old), old)
    new["revision"] = revision
    record(case_path, revision, note, changes)
    return revision


def store_snapshot(case_path: Path, revision: str, case: dict[str, Any]) -> bool:
    """把一版内容存进快照目录。"""
    target = snapshot_path(case_path, revision)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        return False
    return True


def read_index(case_path: Path) -> list[dict[str, Any]]:
    """每一版的说明，最新的排在最前面。"""
    try:
        data = json.loads(index_path(case_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


def list_revisions(case_path: Path) -> list[dict[str, Any]]:
    """快照目录里实际存着的版本。索引缺了就按文件补齐。"""
    folder = revisions_dir(case_path)
    if not folder.is_dir():
        return []
    known = {item.get("revision"): item for item in read_index(case_path)}
    rows: list[dict[str, Any]] = []
    for item in sorted(folder.glob("r*.json")):
        if not item.is_file():
            continue
        revision = item.stem
        if not _REVISION.match(revision):
            continue
        entry = dict(known.get(revision) or {})
        entry.setdefault("revision", revision)
        entry.setdefault("note", "")
        entry.setdefault("changes", [])
        entry.setdefault("saved_at", _mtime(item))
        rows.append(entry)
    rows.sort(key=lambda item: _revision_number(item.get("revision")), reverse=True)
    return rows


def read_snapshot(case_path: Path, revision: str) -> dict[str, Any] | None:
    """读某一版快照。"""
    if not _REVISION.match(revision or ""):
        return None
    target = snapshot_path(case_path, revision)
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def record(
    case_path: Path,
    revision: str,
    note: str,
    changes: list[tuple[str, Any, Any]] | None,
) -> None:
    """把这一版记进索引。索引坏了就重建，不影响快照本身。"""
    rows = read_index(case_path)
    rows = [item for item in rows if item.get("revision") != revision]
    rows.insert(
        0,
        {
            "revision": revision,
            "note": note,
            "saved_at": _now(),
            "changes": _describe(changes),
        },
    )
    try:
        target = index_path(case_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(rows[:_MAX_KEEP], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError:
        return
    _prune(case_path, keep=_MAX_KEEP)


def _describe(changes: list[tuple[str, Any, Any]] | None) -> list[dict[str, Any]]:
    """把改动记成给人看的几条。"""
    if not changes:
        return []
    rows = []
    for key, old, new in changes:
        rows.append({"key": key, "from": _show(old), "to": _show(new)})
    return rows


def _prune(case_path: Path, keep: int) -> None:
    """快照太多时删掉最老的。"""
    folder = revisions_dir(case_path)
    if not folder.is_dir():
        return
    files = [
        item
        for item in folder.glob("r*.json")
        if item.is_file() and _REVISION.match(item.stem)
    ]
    if len(files) <= keep:
        return
    files.sort(key=lambda item: _revision_number(item.stem))
    for item in files[: len(files) - keep]:
        try:
            item.unlink()
        except OSError:
            continue


def _revision_number(revision: Any) -> int:
    match = _REVISION.match(str(revision or ""))
    return int(match.group(1)) if match else -1


def _show(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _mtime(path: Path) -> str:
    try:
        stamp = datetime.fromtimestamp(path.stat().st_mtime).astimezone()
    except OSError:
        return ""
    return stamp.isoformat(timespec="seconds")
