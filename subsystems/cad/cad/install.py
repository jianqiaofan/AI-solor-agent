"""这台电脑的 AutoCAD 路径。

真正的路径写在仓库根目录的 machine.local.json，不提交。
machine.example.json 只说明格式，给别的电脑对照。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CONFIG = ROOT / "machine.local.json"

ASK_DRAW = (
    "还没有这台电脑的 AutoCAD。"
    "请发来 acad.exe 的安装路径，或把启动 AutoCAD 的快捷方式拖进对话框。"
)
ASK_CHANGE = (
    "要改这台电脑的 AutoCAD，请发来新的 acad.exe 安装路径，"
    "或把新的启动快捷方式拖进对话框。"
)

_EXE = re.compile(r"[A-Za-z]:\\[^\"\r\n]*?acad\.exe", re.IGNORECASE)
_LNK = re.compile(r"[A-Za-z]:\\[^\"\r\n]*?\.lnk", re.IGNORECASE)
_RETARGET = re.compile(
    r"(?:改变|更换|修改|调整|重设).{0,8}(?:AutoCAD|CAD).{0,12}(?:安装路径|安装目录|启动路径|路径|版本|程序|启动)"
    r"|(?:AutoCAD|CAD).{0,8}(?:安装路径|安装目录|启动路径|路径|版本).{0,8}(?:改变|更换|修改|调整|改成|换成|改为)"
    r"|(?:换一个|换个|改用|换成).{0,12}(?:AutoCAD|CAD)"
    r"|(?:换|改).{0,6}(?:AutoCAD|CAD).{0,6}(?:版本|安装)",
    re.IGNORECASE,
)


def load_executable() -> Path | None:
    if not CONFIG.is_file():
        return None
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    block = data.get("autocad") if isinstance(data, dict) else None
    raw = ""
    if isinstance(block, dict):
        raw = str(block.get("executable") or "").strip()
    if not raw:
        return None
    return Path(raw)


def save_executable(path: Path) -> None:
    from cad.program import year_of

    block = {"executable": str(path)}
    version = year_of(path)
    if version:
        block["version"] = version
    text = json.dumps({"autocad": block}, ensure_ascii=False, indent=2) + "\n"
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    temporary = CONFIG.with_suffix(".json.tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(CONFIG)


def remember_executable(path: Path) -> bool:
    """写入配置。路径和原来不同时返回 True。"""
    current = load_executable()
    save_executable(path)
    if current is None:
        return True
    try:
        return current.resolve() != Path(path).resolve()
    except OSError:
        return str(current) != str(path)


def wants_new_program(text: str) -> bool:
    return _RETARGET.search(text) is not None


def mentions_program(text: str) -> bool:
    return _EXE.search(text) is not None or _LNK.search(text) is not None


def program_from_user(text: str) -> tuple[Path | None, str]:
    """从用户的话里取出 acad.exe。(路径, 错误说明)。没提路径时错误说明为空。"""
    raw = _last_match(_EXE, text)
    if raw:
        path = Path(raw)
        if path.is_file() and path.name.lower() == "acad.exe":
            return path, ""
        return None, f"没有找到 {raw}。"
    raw = _last_match(_LNK, text)
    if not raw:
        return None, ""
    from cad.program import shortcut_target

    target = shortcut_target(Path(raw))
    if target is not None and target.is_file() and target.name.lower() == "acad.exe":
        return target, ""
    return None, "这个快捷方式没有指向 acad.exe。"


def _last_match(pattern: re.Pattern[str], text: str) -> str:
    found = list(pattern.finditer(text))
    if not found:
        return ""
    return found[-1].group(0).strip().strip('"').rstrip("。．，,")
