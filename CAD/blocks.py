"""图块库。

从源图里抽出来的图块存在 `CAD/assets/blocks/` 下，一个图块一个 DXF，
外加一个 json 记着它是从哪张源图、什么时候抽的。

源图改了或者图块库缺了，就重新抽一次。

源图本身不是必需的。没有源图时，图块库里现成的就用着。

抽块只用 Importer 搬图层、线型、文字样式和图块定义本身，
源图里的代理图形（ACDB_BLOCKREPRESENTATION_DATA 那些）搬不过去，
所以抽出来的块跟源图里的块不完全一样，第一次抽完要在 AutoCAD 里看一眼。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import ezdxf
from ezdxf.addons import Importer

HERE = Path(__file__).resolve().parent
BLOCKS = HERE / "assets" / "blocks"

META_SUFFIX = ".json"
_VERSION = "R2018"


def block_path(name: str) -> Path:
    """图块库里的 DXF 路径。"""
    return BLOCKS / f"{name}.dxf"


def meta_path(name: str) -> Path:
    """图块库的记录文件路径。"""
    return BLOCKS / f"{name}{META_SUFFIX}"


def is_current(name: str, source: Path | None) -> bool:
    """图块库里这个块还有效吗。源图变了或者抽出来过，就失效。

    source 是 None 表示没有源图可用，这时图块库里有的就算数。
    """
    dxf = block_path(name)
    meta = meta_path(name)
    if not dxf.is_file() or not meta.is_file():
        return False
    try:
        record = json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if source is None:
        return True
    source = Path(source)
    try:
        stat = source.stat()
    except OSError:
        return False
    return (
        record.get("source") == str(source.resolve())
        and record.get("mtime") == stat.st_mtime
        and record.get("size") == stat.st_size
    )


def ensure_block(source: Path | None, name: str) -> Path:
    """拿到图块库的 DXF 路径。

    没有源图就用图块库里现成的。源图有了而且变了，就重新抽。
    """
    if source is None:
        if not block_path(name).is_file():
            raise FileNotFoundError(
                f"图块库里没有 {name}，也没有源图可以抽。先放一份源图再来。"
            )
        return block_path(name)
    source = Path(source)
    if is_current(name, source):
        return block_path(name)
    return extract(source, name)


def extract(source: Path, name: str) -> Path:
    """从源图抽一个图块，存进图块库。"""
    source = Path(source)
    if not source.is_file():
        raise FileNotFoundError(f"源图不存在：{source}")
    src = ezdxf.readfile(source)
    if name not in src.blocks:
        known = ", ".join(sorted(b.name for b in src.blocks if not b.name.startswith("*")))
        raise KeyError(f"源图里没有图块 {name}。有的图块：{known}")
    target = ezdxf.new(_VERSION)
    target.header["$INSUNITS"] = 4
    importer = Importer(src, target)
    for table in ("layers", "linetypes", "styles"):
        importer.import_table(table)
    importer.import_block(name, rename=False)
    importer.finalize()
    BLOCKS.mkdir(parents=True, exist_ok=True)
    out = block_path(name)
    target.saveas(out)
    _write_meta(name, source)
    return out


def read_block(name: str) -> Any:
    """读图块库里的图块。"""
    path = block_path(name)
    if not path.is_file():
        raise FileNotFoundError(f"图块库里没有 {name}。先抽出来：{path}")
    return ezdxf.readfile(path)


def _write_meta(name: str, source: Path) -> None:
    stat = source.stat()
    record = {
        "source": str(source.resolve()),
        "mtime": stat.st_mtime,
        "size": stat.st_size,
        "block": name,
    }
    meta_path(name).write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 3:
        print("用法：python -m CAD.blocks 源.dxf 图块名")
        raise SystemExit(2)
    print(extract(Path(sys.argv[1]), sys.argv[2]))
