"""把源 DWG 转成 DXF。

图块是从 DWG 里取的，ezdxf 读不了 DWG，所以先把 DWG 转成 DXF。
这一步只做一次，转好的 DXF 缓存在 CAD/assets/ 下。
转换用的是 AutoCAD 的核心控制台 accoreconsole，不开图形界面。
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "machine.local.json"

_FALLBACK = Path(r"C:\Program Files\Autodesk\AutoCAD 2021")
_DXF_VERSION = "2018"


class DwgError(RuntimeError):
    """DWG 转 DXF 没成功。"""


def core_console() -> Path:
    """找到 accoreconsole.exe。优先用 machine.local.json 记的 AutoCAD。"""
    candidates: list[Path] = []
    configured = _configured_executable()
    if configured is not None:
        candidates.append(configured.parent / "accoreconsole.exe")
    candidates.append(_FALLBACK / "accoreconsole.exe")
    for path in candidates:
        if path.is_file():
            return path
    raise DwgError(
        "找不到 AutoCAD 的核心控制台 accoreconsole.exe。"
        "请在 machine.local.json 里写好 AutoCAD 的安装路径。"
    )


def dwg_to_dxf(source: Path, target: Path) -> Path:
    """把 DWG 转成 DXF。已经转好就直接返回。"""
    source = Path(source)
    target = Path(target)
    if target.is_file() and target.stat().st_size > 0:
        return target
    if not source.is_file():
        raise DwgError(f"源文件不存在：{source}")
    console = core_console()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        script = Path(work) / "convert.scr"
        script.write_text(
            "_.SAVEAS\n"
            f"{_DXF_VERSION}\n"
            f'"{target.resolve()}"\n',
            encoding="ascii",
        )
        completed = subprocess.run(
            [
                str(console),
                "/i",
                str(source.resolve()),
                "/s",
                str(script),
            ],
            check=False,
            capture_output=True,
            timeout=600,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    if not target.is_file() or target.stat().st_size == 0:
        raise DwgError(
            "DWG 转 DXF 失败。"
            f"AutoCAD 返回码 {completed.returncode}："
            f"{completed.stderr.decode('utf-8', errors='replace')[:500]}"
        )
    return target


def _configured_executable() -> Path | None:
    if not CONFIG.is_file():
        return None
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    block = data.get("autocad") if isinstance(data, dict) else None
    if not isinstance(block, dict):
        return None
    raw = str(block.get("executable") or "").strip()
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_file() else None


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("用法：python -m CAD.dwg 源.dwg 目标.dxf")
        raise SystemExit(2)
    print(dwg_to_dxf(Path(sys.argv[1]), Path(sys.argv[2])))
