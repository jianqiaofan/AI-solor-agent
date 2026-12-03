"""新建 DXF 图纸，把图块搬过来。

图块本体、图层、线型、文字样式都从图块库里复制过来，
这样 AutoCAD 打开后看到的样子跟源图一致。

图块库在 `CAD/assets/blocks/`，由 `CAD/blocks.py` 从源图抽出来。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import ezdxf
from ezdxf import bbox
from ezdxf.math import Vec3

VERSION = "R2018"

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"
OUTPUT = HERE / "output"

NAME_PREFIX = "test"
NAME_DIGITS = 2


def next_name(directory: Path | None = None) -> str:
    """下一个图纸名：test01、test02 一直往后排。

    目录里已有的同名文件不算数，看的是编号本身。
    DXF 和 SVG 共用这个编号，一个图纸一对文件。
    """
    folder = Path(directory or OUTPUT)
    highest = 0
    if folder.is_dir():
        for item in folder.iterdir():
            number = _number_of(item.name)
            if number is not None and number > highest:
                highest = number
    return f"{NAME_PREFIX}{highest + 1:0{NAME_DIGITS}d}"


def _number_of(name: str) -> int | None:
    stem = Path(name).stem
    if not stem.startswith(NAME_PREFIX):
        return None
    digits = stem[len(NAME_PREFIX):]
    if not digits.isdigit():
        return None
    return int(digits)


def new_document() -> Any:
    """一张空图，单位毫米。"""
    doc = ezdxf.new(VERSION)
    doc.header["$INSUNITS"] = 4
    return doc


def source_dxf(source_dwg: Path | None = None) -> Path | None:
    """源 DWG 对应的 DXF。没有就转一次，转好的留在 CAD/assets/ 下。

    没给源图就返回 None，调用方用图块库里现成的。
    """
    from .dwg import dwg_to_dxf

    if source_dwg is None:
        return None
    dwg = Path(source_dwg)
    ASSETS.mkdir(parents=True, exist_ok=True)
    return dwg_to_dxf(dwg, ASSETS / f"{dwg.stem}.dxf")


def copy_block(
    source: Path,
    block_name: str,
    target: Any,
    new_name: str | None = None,
) -> str:
    """把图块连同图层、线型、文字样式复制到目标图。

    new_name 给了就把图块换个名字。源图里的图块名可能不适合我们自己的图纸，
    换名只改图块定义，引用由调用方在换名之后插入。
    """
    from ezdxf.addons import Importer

    src = ezdxf.readfile(source)
    if block_name not in src.blocks:
        known = ", ".join(sorted(b.name for b in src.blocks if not b.name.startswith("*")))
        raise KeyError(f"图块 {block_name} 不在 {source} 里。里面有的图块：{known}")
    importer = Importer(src, target)
    for table in ("layers", "linetypes", "styles"):
        importer.import_table(table)
    importer.import_block(block_name, rename=False)
    importer.finalize()
    if new_name and new_name != block_name:
        target.blocks.rename_block(block_name, new_name)
        return new_name
    return block_name


def insert_point(target: Any, block_name: str, origin: tuple[float, float]) -> Vec3:
    """图块插入点。图块内容挪到 origin，插入点按内容偏移量算。"""
    block = target.blocks.get(block_name)
    entities = [e for e in block if e.dxftype() != "INSERT"]
    if not entities:
        return Vec3(origin[0], origin[1], 0)
    extents = bbox.extents(entities)
    return Vec3(
        origin[0] - extents.extmin.x,
        origin[1] - extents.extmin.y,
        0,
    )


def add_block(target: Any, block_name: str, origin: tuple[float, float] = (0.0, 0.0)) -> Any:
    """把图块摆到模型空间。"""
    insert = insert_point(target, block_name, origin)
    return target.modelspace().add_blockref(block_name, insert)
