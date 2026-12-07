#!/usr/bin/env python3
"""
Look up who a masked code belongs to (or find a student's code). Runs locally
against the private key that mask.py writes. Never share the key folder.

Usage
  python3 lookup.py S-3F9A2C
  python3 lookup.py "Doe"        # search by part of a name or ID
"""

import argparse
import csv
import sys
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(description="Look up masked student codes.")
    ap.add_argument("query", nargs="+", help="Code(s) like S-3F9A2C, or part of a name / CWID")
    ap.add_argument("-k", "--key-dir", default=str(Path.home() / ".mgmt339-grading-key"),
                    help="Folder holding key.csv (default: ~/.mgmt339-grading-key)")
    args = ap.parse_args()

    path = Path(args.key_dir).expanduser() / "key.csv"
    if not path.exists():
        sys.exit(f"No key at {path}")
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    for q in args.query:
        ql = q.strip().lower()
        hits = [r for r in rows if r["code"].lower() == ql] or \
               [r for r in rows if any(ql in (r.get(c) or "").lower()
                                       for c in ("student", "canvas_id", "sis_user_id", "sis_login_id"))]
        if not hits:
            print(f"{q}: no match")
        for r in hits:
            print(f"{r['code']}  {r['student']}  CWID {r['sis_user_id'] or '-'}  "
                  f"Canvas ID {r['canvas_id'] or '-'}")


if __name__ == "__main__":
    main()
