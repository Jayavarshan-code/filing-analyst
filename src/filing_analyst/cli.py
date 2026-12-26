"""filing-analyst brief TICKER [--out FILE]"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .brief import build, render


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="filing-analyst")
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("brief", help="risk changes and reported figures for one company, side by side")
    b.add_argument("ticker")
    b.add_argument("--out", help="write the brief to this markdown file instead of printing it")
    args = parser.parse_args(argv)
    text = render(build(args.ticker))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
