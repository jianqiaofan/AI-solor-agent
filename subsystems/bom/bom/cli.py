"""从成果目录生成 BOM 清单。

```text
python -m bom -i ..\\..\\projects\\甲项目\\成果 -o ..\\..\\projects\\甲项目\\成果\\BOM清单.xlsx
```

同时在成果目录里写一份 bom.json，流程图看的就是它。
只读成果目录里的合同文件，不改任何输入。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from bom.excel import build_workbook
from bom.inputs import BomError, load_inputs
from bom.json_out import DEFAULT_NAME as JSON_NAME
from bom.json_out import build_document, write_json
from bom.rows import build_rows

DEFAULT_NAME = "BOM清单.xlsx"


def generate(results_dir: Path, output: Path | None = None) -> Path:
    """生成 BOM 清单，返回写出的 Excel 文件路径。"""
    results_dir = Path(results_dir)
    inputs = load_inputs(results_dir)
    rows = build_rows(inputs)
    target = Path(output) if output else results_dir / DEFAULT_NAME
    build_workbook(rows.all, target)
    write_json(build_document(rows, inputs), results_dir / JSON_NAME)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成光伏支架 BOM 清单")
    parser.add_argument("-i", "--input", required=True, help="成果目录")
    parser.add_argument("-o", "--output", default="", help="输出的 .xlsx 路径")
    args = parser.parse_args(argv)
    results_dir = Path(args.input)
    output = Path(args.output) if args.output else results_dir / DEFAULT_NAME
    try:
        written = generate(results_dir, output)
    except BomError as exc:
        print(str(exc))
        return 1
    print(f"已生成 {written}")
    print(f"已生成 {results_dir / JSON_NAME}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
