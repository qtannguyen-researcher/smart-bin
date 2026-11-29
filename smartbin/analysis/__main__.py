"""Lập bảng và biểu đồ từ CSV: `python -m analysis`."""

from __future__ import annotations

import argparse
from pathlib import Path

from analysis.stats import collect, markdown_table, render_svg


def main() -> None:
    parser = argparse.ArgumentParser(description="Thong ke phien do smartbin")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--out", default="data/bang_4_3.md")
    args = parser.parse_args()
    data_dir = Path(args.data_dir)
    runs = collect(data_dir)
    text = markdown_table(runs)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    svg_path = out.with_suffix(".svg")
    svg_path.write_text(render_svg(runs), encoding="utf-8")
    print(text, end="")
    print(f"Da ghi {out} va {svg_path}")


if __name__ == "__main__":
    main()
