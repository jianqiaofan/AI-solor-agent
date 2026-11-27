"""本机打开 AutoCAD 的方式。

用哪一版、装在哪，记在仓库根目录的 machine.local.json。
读快捷方式时不显示 PowerShell 窗口。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

_YEAR = re.compile(r"AutoCAD\s*(20\d\d)", re.IGNORECASE)
_PROG_BY_YEAR = {
    "2018": "AutoCAD.Application.22",
    "2019": "AutoCAD.Application.23",
    "2020": "AutoCAD.Application.23.1",
    "2021": "AutoCAD.Application.24",
    "2022": "AutoCAD.Application.24.1",
    "2023": "AutoCAD.Application.24.2",
    "2024": "AutoCAD.Application.24.3",
    "2025": "AutoCAD.Application.25",
    "2026": "AutoCAD.Application.25.1",
}


def acad_executable() -> Path:
    from cad.install import ASK_DRAW, load_executable

    found = load_executable()
    if found is not None and found.is_file() and found.name.lower() == "acad.exe":
        return found
    raise FileNotFoundError(ASK_DRAW)


def year_of(program: Path) -> str:
    match = _YEAR.search(str(program))
    return match.group(1) if match else ""


def prog_ids_for(program: Path) -> tuple[str, ...]:
    specific = _PROG_BY_YEAR.get(year_of(program))
    if specific:
        return (specific, "AutoCAD.Application")
    return ("AutoCAD.Application",)


def shortcut_target(path: Path) -> Path | None:
    return _shortcut_target(path)


def shortcut_target_bytes(data: bytes) -> Path | None:
    parsed = _parse_lnk_target(data)
    if parsed is not None:
        return parsed
    descriptor, name = tempfile.mkstemp(suffix=".lnk")
    os.close(descriptor)
    temporary = Path(name)
    try:
        temporary.write_bytes(data)
        return _shortcut_target(temporary)
    finally:
        temporary.unlink(missing_ok=True)


def metric_template(program: Path) -> Path | None:
    """毫米模板。找不到就让 AutoCAD 用自己的新建默认模板。"""
    cache = program.parent / "UserDataCache"
    candidates = [
        cache / "Template" / "acadiso.dwt",
        cache / "zh-cn" / "Template" / "acadiso.dwt",
        program.parent / "Template" / "acadiso.dwt",
    ]
    for path in candidates:
        if path.is_file():
            return path
    if cache.is_dir():
        found = sorted(cache.glob("*/Template/acadiso.dwt"))
        if found:
            return found[0]
    return None


def _shortcut_target(path: Path) -> Path | None:
    if not path.is_file():
        return None
    command = (
        "$sh = New-Object -ComObject WScript.Shell; "
        f"$lnk = $sh.CreateShortcut('{path}'); "
        "Write-Output $lnk.TargetPath"
    )
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            check=False,
            capture_output=True,
            timeout=15,
            creationflags=flags,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    target = completed.stdout.decode("utf-8", errors="replace").strip()
    if not target:
        return None
    return Path(target)


def _parse_lnk_target(data: bytes) -> Path | None:
    """从快捷方式内容里读出目标程序。读不出就交给 PowerShell。"""
    if len(data) < 76:
        return None
    header_size = int.from_bytes(data[0:4], "little")
    if header_size < 76 or header_size > len(data):
        return None
    flags = int.from_bytes(data[0x14:0x18], "little")
    offset = header_size
    if flags & 0x1:
        if offset + 2 > len(data):
            return None
        idlist_size = int.from_bytes(data[offset:offset + 2], "little")
        if idlist_size < 2:
            return None
        offset += idlist_size
    if not flags & 0x2 or offset + 28 > len(data):
        return None
    info = data[offset:]
    header = int.from_bytes(info[4:8], "little")
    info_flags = int.from_bytes(info[8:12], "little")
    if not info_flags & 0x1:
        return None
    unicode_off = 0
    if header >= 0x24 and len(info) >= 32:
        unicode_off = int.from_bytes(info[28:32], "little")
    if unicode_off:
        text = _utf16z(info, unicode_off)
        if text:
            return Path(text)
    local_off = int.from_bytes(info[16:20], "little")
    text = _asciiz(info, local_off)
    if text:
        return Path(text)
    return None


def _utf16z(data: bytes, offset: int) -> str:
    if offset <= 0 or offset >= len(data):
        return ""
    chars: list[str] = []
    index = offset
    while index + 1 < len(data):
        unit = int.from_bytes(data[index:index + 2], "little")
        if unit == 0:
            break
        chars.append(chr(unit))
        index += 2
    return "".join(chars)


def _asciiz(data: bytes, offset: int) -> str:
    if offset <= 0 or offset >= len(data):
        return ""
    end = data.find(b"\x00", offset)
    if end < 0:
        end = len(data)
    return data[offset:end].decode("mbcs", errors="replace")
