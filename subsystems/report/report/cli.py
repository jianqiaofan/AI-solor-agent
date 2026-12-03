"""从成果目录生成结构计算书。

```text
python -m report -i ..\\..\\projects\\甲项目\\成果 -o ..\\..\\projects\\甲项目\\成果\\计算书.docx
```

只读成果目录里的合同文件，不改任何输入。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from report.chapters import build_document
from report.docx import write_docx
from report.inputs import ReportError, load_inputs

DEFAULT_NAME = "计算书.docx"


def generate(results_dir: Path, output: Path | None = None) -> Path:
    """生成计算书，返回写出的文件路径。"""
    results_dir = Path(results_dir)
    inputs = load_inputs(results_dir)
    blocks = build_document(inputs)
    target = Path(output) if output else results_dir / DEFAULT_NAME
    return write_docx(blocks, target)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成光伏支架结构计算书")
    parser.add_argument("-i", "--input", required=True, help="成果目录")
    parser.add_argument("-o", "--output", default="", help="输出的 .docx 路径")
    args = parser.parse_args(argv)
    results_dir = Path(args.input)
    output = Path(args.output) if args.output else results_dir / DEFAULT_NAME
    try:
        written = generate(results_dir, output)
    except ReportError as exc:
        print(str(exc))
        return 1
    print(f"已生成 {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
