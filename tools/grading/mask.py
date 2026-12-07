#!/usr/bin/env python3
"""
Mask a Canvas gradebook export so student identities never leave your machine.

What it does
  * Reads one Canvas gradebook CSV, or every .csv in a folder.
  * Drops the identity columns (Student, ID, SIS User ID, SIS Login ID, and
    email / integration-ID columns if present).
  * Replaces each student with a stable code such as S-3F9A2C. The same student
    gets the same code in every file and every semester, as long as you keep
    using the same key folder.
  * Keeps the non-student rows Canvas adds (the blank row, "Points Possible")
    so the analysis still knows the maximum points for each column.
  * Drops Canvas's "Student, Test" row.
  * Writes  <name>__masked.csv  to the output folder, and keeps the
    code -> student lookup in a separate key folder that should never be shared.

Usage
  python3 mask.py PATH [-o OUTPUT_DIR] [-k KEY_DIR] [--drop-section]

  PATH         a Canvas export .csv, or a folder of them
  -o           where masked files go          (default: PATH's folder/masked)
  -k           where the private key lives    (default: ~/.mgmt339-grading-key, the same
               folder every run, so a student keeps one code across files and semesters)
  --drop-section  also remove the Section column (kept by default; it's useful
                  for comparing sections and doesn't identify anyone on its own)

Only the Python standard library is used. Nothing is sent anywhere.
"""

import argparse
import csv
import hashlib
import hmac
import os
import secrets
import subprocess
import sys
from pathlib import Path

# Canvas column headers that identify a student. Matched case-insensitively.
IDENTITY_COLUMNS = {
    "student", "id", "sis user id", "sis login id", "integration id",
    "login id", "email", "e-mail", "sis id", "root account",
}
NAME_COLUMN = "student"
# Column used to build the code, in order of preference (first one present and non-blank wins).
CODE_SOURCE_COLUMNS = ["sis user id", "sis login id", "id"]
TEST_STUDENT_NAMES = {"student, test", "test student"}
SALT_FILE = "salt.txt"
KEY_FILE = "key.csv"
KEY_HEADER = ["code", "student", "canvas_id", "sis_user_id", "sis_login_id", "first_seen_file"]


# ---------------------------------------------------------------- helpers
def norm(s):
    return (s or "").strip().lower()


def inside_git_repo(path: Path) -> bool:
    """True if path sits inside a git working tree (so we never write grades into the repo)."""
    probe = path if path.is_dir() else path.parent
    while not probe.exists():
        probe = probe.parent
    try:
        out = subprocess.run(["git", "-C", str(probe), "rev-parse", "--is-inside-work-tree"],
                             capture_output=True, text=True, timeout=5)
        return out.stdout.strip() == "true"
    except (OSError, subprocess.SubprocessError):
        return False


def load_salt(key_dir: Path) -> bytes:
    key_dir.mkdir(parents=True, exist_ok=True)
    salt_path = key_dir / SALT_FILE
    if not salt_path.exists():
        salt_path.write_text(secrets.token_hex(32))
        try:
            os.chmod(salt_path, 0o600)
        except OSError:
            pass
        print(f"  created a new secret salt in {salt_path} (keep this folder private; reuse it every semester)")
    return salt_path.read_text().strip().encode()


def make_code(salt: bytes, source: str) -> str:
    digest = hmac.new(salt, source.strip().encode(), hashlib.sha256).hexdigest()
    return "S-" + digest[:6].upper()


def load_key(key_dir: Path) -> dict:
    key = {}
    path = key_dir / KEY_FILE
    if path.exists():
        with path.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                key[row["code"]] = row
    return key


def save_key(key_dir: Path, key: dict):
    path = key_dir / KEY_FILE
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=KEY_HEADER)
        w.writeheader()
        for code in sorted(key):
            w.writerow({h: key[code].get(h, "") for h in KEY_HEADER})
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


# ---------------------------------------------------------------- core
def mask_file(src: Path, out_dir: Path, salt: bytes, key: dict, drop_section: bool) -> dict:
    with src.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    if not rows:
        return {"file": src.name, "skipped": "empty file"}

    header = rows[0]
    lower = [norm(h) for h in header]
    if NAME_COLUMN not in lower:
        return {"file": src.name, "skipped": "no 'Student' column (not a Canvas gradebook export?)"}

    drop = {i for i, h in enumerate(lower) if h in IDENTITY_COLUMNS}
    if drop_section:
        drop |= {i for i, h in enumerate(lower) if h == "section"}
    keep = [i for i in range(len(header)) if i not in drop]
    idx = {h: i for i, h in enumerate(lower)}
    name_i = idx[NAME_COLUMN]

    def cell(row, col):
        i = idx.get(col)
        return row[i].strip() if i is not None and i < len(row) else ""

    out_rows = [["code"] + [header[i] for i in keep]]
    stats = {"file": src.name, "students": 0, "meta_rows": 0, "test_rows_dropped": 0,
             "blank_rows_dropped": 0, "dropped_columns": [header[i] for i in sorted(drop)]}
    seen_codes = {}
    identity_strings = set()

    for row in rows[1:]:
        if not any(c.strip() for c in row):
            stats["blank_rows_dropped"] += 1
            continue
        row = row + [""] * (len(header) - len(row))
        name = row[name_i].strip()
        source = next((cell(row, c) for c in CODE_SOURCE_COLUMNS if cell(row, c)), "")

        if norm(name) in TEST_STUDENT_NAMES:
            stats["test_rows_dropped"] += 1
            continue

        if not source:
            # Canvas header rows like "Points Possible" or the blank muted/posting row:
            # no student ID, so keep them as metadata (label goes in the code column).
            label = name or "(meta)"
            out_rows.append([label] + [row[i] for i in keep])
            stats["meta_rows"] += 1
            continue

        code = make_code(salt, source)
        if code in seen_codes and seen_codes[code] != source:
            sys.exit(f"Code collision in {src.name} for {code}; rerun with a new key folder.")
        seen_codes[code] = source
        identity_strings.update(s for s in (name, cell(row, "id"), cell(row, "sis user id"),
                                            cell(row, "sis login id")) if len(s) >= 4)
        if code not in key:
            key[code] = {"code": code, "student": name, "canvas_id": cell(row, "id"),
                         "sis_user_id": cell(row, "sis user id"),
                         "sis_login_id": cell(row, "sis login id"), "first_seen_file": src.name}
        out_rows.append([code] + [row[i] for i in keep])
        stats["students"] += 1

    # Self-check: no name or ID from this file may appear anywhere in the output.
    leaks = [s for s in identity_strings for r in out_rows for c in r if s and s in c]
    if leaks:
        sys.exit(f"Refusing to write {src.name}: identity text still present in the output "
                 f"(e.g., a column not recognized as an identity column). Check the header.")

    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / f"{src.stem}__masked.csv"
    with dest.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(out_rows)
    stats["output"] = str(dest)
    return stats


def main():
    ap = argparse.ArgumentParser(description="Mask student identities in Canvas gradebook exports.")
    ap.add_argument("path", help="A Canvas export .csv, or a folder of them")
    ap.add_argument("-o", "--output", help="Output folder for masked files")
    ap.add_argument("-k", "--key-dir", help="Private folder for the salt and the code->student key")
    ap.add_argument("--drop-section", action="store_true", help="Also remove the Section column")
    args = ap.parse_args()

    src = Path(args.path).expanduser().resolve()
    if not src.exists():
        sys.exit(f"Not found: {src}")
    base = src if src.is_dir() else src.parent
    out_dir = Path(args.output).expanduser().resolve() if args.output else base / "masked"
    key_dir = Path(args.key_dir).expanduser().resolve() if args.key_dir else Path.home() / ".mgmt339-grading-key"

    for label, p in (("Output", out_dir), ("Key", key_dir), ("Input", src)):
        if inside_git_repo(p):
            sys.exit(f"{label} location {p} is inside a git repository. Keep grade files "
                     f"outside the repo (e.g., ~/Documents/MGMT339-grades/).")

    files = sorted(p for p in src.glob("*.csv")) if src.is_dir() else [src]
    files = [f for f in files if not f.stem.endswith("__masked") and f.name != KEY_FILE]
    if not files:
        sys.exit("No .csv files to mask.")

    salt = load_salt(key_dir)
    key = load_key(key_dir)
    print(f"Masking {len(files)} file(s) -> {out_dir}")
    for f in files:
        s = mask_file(f, out_dir, salt, key, args.drop_section)
        if "skipped" in s:
            print(f"  SKIPPED {s['file']}: {s['skipped']}")
            continue
        print(f"  {s['file']}: {s['students']} students, {s['meta_rows']} header rows kept, "
              f"{s['test_rows_dropped']} test rows dropped, {s['blank_rows_dropped']} blank rows dropped")
        print(f"    removed columns: {', '.join(s['dropped_columns'])}")
    save_key(key_dir, key)
    print(f"Key ({len(key)} students) saved to {key_dir / KEY_FILE}. Never share or upload this folder.")


if __name__ == "__main__":
    main()
