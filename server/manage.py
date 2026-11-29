"""Manage tester access codes.

    python -m server.manage create --note "Olena, Kyiv" --files 30 --checks 300 --days 14
    python -m server.manage list
    python -m server.manage add TG-ABCD-EFGH --files 10 --days 7
    python -m server.manage disable TG-ABCD-EFGH
"""

from __future__ import annotations

import argparse
import time
from datetime import datetime

from . import codes


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m server.manage")
    sub = parser.add_subparsers(dest="cmd", required=True)

    create = sub.add_parser("create", help="make new access codes")
    create.add_argument("--note", default="", help="who the code is for")
    create.add_argument("--files", type=int, default=30, help="question-generation requests (~6000 characters each)")
    create.add_argument("--checks", type=int, default=300, help="typed answers checked by Claude")
    create.add_argument("--days", type=int, default=14)
    create.add_argument("--count", type=int, default=1)

    sub.add_parser("list", help="show all codes and their usage")

    add = sub.add_parser("add", help="raise the limits of a code")
    add.add_argument("code")
    add.add_argument("--files", type=int, default=0)
    add.add_argument("--checks", type=int, default=0)
    add.add_argument("--days", type=int, default=0)

    for name in ("disable", "enable"):
        p = sub.add_parser(name)
        p.add_argument("code")

    args = parser.parse_args()
    if args.cmd == "create":
        for _ in range(args.count):
            print(codes.create(args.note, args.files, args.checks, args.days))
    elif args.cmd == "list":
        print(f"{'CODE':<14} {'FILES':>9} {'CHECKS':>9}  {'EXPIRES':<16} {'STATE':<8} NOTE")
        for row in codes.all_codes():
            state = "off" if row["disabled"] else ("expired" if row["expires_at"] <= time.time() else "active")
            expires = datetime.fromtimestamp(row["expires_at"]).strftime("%d.%m.%Y %H:%M")
            print(f"{row['code']:<14} {row['used_files']:>4}/{row['max_files']:<4} {row['used_checks']:>4}/{row['max_checks']:<4}"
                  f"  {expires:<16} {state:<8} {row['note'] or ''}")
    elif args.cmd == "add":
        print("ok" if codes.add(args.code, args.files, args.checks, args.days) else "code not found")
    else:
        print("ok" if codes.set_disabled(args.code, args.cmd == "disable") else "code not found")


if __name__ == "__main__":
    main()
