# Grading tools (private, not published)

Scripts for analyzing Canvas grade exports **without exposing student identities**.
This folder holds code only. Grade files never go in the repo: the scripts refuse to
read or write grade data inside any git repository.

The site build only copies the folders listed in `package.json`, so nothing here is
deployed to GitHub Pages.

## Layout on your computer

Keep grades in a folder outside the repo and outside the vault, one subfolder per
semester, for example:

```
~/Documents/MGMT339-grades/
├── Spring 2026/
│   ├── <canvas export>.csv
│   └── masked/            ← created by mask.py; safe to share with AI tools
└── Fall 2026/
    ├── <canvas export>.csv
    └── masked/
```

The salt and the code→student key live in **`~/.mgmt339-grading-key/`** (created on
the first run, readable only by you). Because it's the same folder every run, a student
keeps the same code across files and semesters. Never share or upload that folder;
if you move computers, copy it over. Use `-k` to point somewhere else.

## 1. Mask an export (`mask.py`)

```bash
python3 tools/grading/mask.py ~/Documents/MGMT339-grades/"Fall 2026"
```

- The path can be one `.csv` or a folder of them.
- Output: `<name>__masked.csv` in `<path>/masked/` (change with `-o`).
- Removes `Student`, `ID`, `SIS User ID`, `SIS Login ID` (and email / integration ID
  columns if present). Each student becomes a code like `S-3F9A2C`, built from a
  keyed hash of the SIS User ID, so codes can't be reversed without your salt.
- Keeps Canvas's non-student rows (the blank row and `Points Possible`) with their
  label in the `code` column. Drops `Student, Test`.
- Keeps `Section` (add `--drop-section` to remove it).
- Before writing, it checks that no name or ID from the file appears anywhere in the
  output, and stops if one does.

## 2. Look someone up (`lookup.py`)

```bash
python3 tools/grading/lookup.py S-3F9A2C
python3 tools/grading/lookup.py "Doe"
```

## 3. Analysis

Run on the `masked/` files only. (Analyzer: next step.)
