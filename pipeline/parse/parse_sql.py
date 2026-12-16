"""Step 3: parse every raw ONET SQL file into a Parquet table plus a self-check report."""
import csv
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "interim" / "parquet"
OUT.mkdir(parents=True, exist_ok=True)
REPORT = ROOT / "data" / "interim" / "parse_report.csv"

# Row totals published on the ONET 31.0 database page (used as an extra check)
PUBLISHED = {
    "abilities": 94640, "knowledge": 60060, "essential_skills": 18200,
    "transferable_skills": 45500, "work_styles": 37422,
    "career_interest_types": 8307, "specific_interest_areas": 73062,
    "software_skills": 31821, "education": 11495,
}

BS = chr(92)   # backslash
BT = chr(96)   # backtick
QUOTE = "'"
ESCAPES = {"n": chr(10), "t": chr(9), "r": chr(13), "0": chr(0)}
NAME_CHARS = BT + '[]"' + QUOTE
SKIP_PREFIXES = ("PRIMARY", "FOREIGN", "KEY", "CONSTRAINT", "UNIQUE", "INDEX")


def clean_name(s):
    return s.strip().strip(NAME_CHARS).lower()


def split_top_level(text):
    parts, depth, cur = [], 0, []
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return parts


def columns_from_create(create_text):
    p = create_text.find("(")
    q = create_text.rfind(")")
    cols = []
    for part in split_top_level(create_text[p + 1:q]):
        part = part.strip()
        if not part:
            continue
        first_word = part.split()[0].upper()
        if first_word in SKIP_PREFIXES:
            continue
        cols.append(clean_name(part.split()[0]))
    return cols


def finish(cur, quoted):
    val = "".join(cur)
    if quoted:
        return val
    val = val.strip()
    if val.upper() == "NULL":
        return None
    return val


def parse_values(text):
    """Return a list of rows (each a list of strings or None) from a VALUES clause."""
    rows = []
    row = None
    cur = []
    in_q = False
    quoted = False
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if in_q:
            if c == BS and i + 1 < n:
                nxt = text[i + 1]
                cur.append(ESCAPES.get(nxt, nxt))
                i += 2
                continue
            if c == QUOTE:
                if i + 1 < n and text[i + 1] == QUOTE:
                    cur.append(QUOTE)
                    i += 2
                    continue
                in_q = False
            else:
                cur.append(c)
            i += 1
            continue
        if c == QUOTE:
            in_q = True
            quoted = True
            cur = []
        elif c == "(" and row is None:
            row = []
            cur = []
            quoted = False
        elif row is not None:
            if c == ",":
                row.append(finish(cur, quoted))
                cur = []
                quoted = False
            elif c == ")":
                row.append(finish(cur, quoted))
                rows.append(row)
                row = None
                cur = []
                quoted = False
            elif not quoted:
                cur.append(c)
        i += 1
    return rows


def parse_insert(s):
    """Split an INSERT line into (table, columns or None, values_text)."""
    idx = s.upper().find("VALUES")
    if idx < 0:
        return None
    head = s[:idx]
    values_text = s[idx + 6:]
    head = head[len("INSERT INTO"):].strip()
    p = head.find("(")
    if p >= 0:
        table = clean_name(head[:p])
        q = head.rfind(")")
        cols = [clean_name(c) for c in head[p + 1:q].split(",")]
    else:
        table = clean_name(head)
        cols = None
    return table, cols, values_text


report = []
schemas = {}
files = sorted(p for p in RAW.iterdir() if p.suffix.lower() == ".sql")
print(f"{len(files)} SQL files found in {RAW}")

for f in files:
    create_lines = []
    in_create = False
    table = None
    cols = None
    insert_lines = 0
    bad = 0
    data = []

    with f.open(encoding="utf-8-sig", errors="replace") as h:
        for line in h:
            s = line.strip()
            if not s:
                continue
            up = s.upper()
            if not in_create and cols is None and up.startswith("CREATE TABLE"):
                in_create = True
            if in_create:
                create_lines.append(s)
                if ";" in s:
                    in_create = False
                    cols = columns_from_create(" ".join(create_lines))
                continue
            if not up.startswith("INSERT INTO"):
                continue
            parsed = parse_insert(s)
            if parsed is None:
                continue
            insert_lines += 1
            table, ins_cols, values_text = parsed
            use_cols = ins_cols if ins_cols else cols
            for r in parse_values(values_text):
                if use_cols and len(r) == len(use_cols):
                    data.append(r)
                else:
                    bad += 1
            if ins_cols:
                cols = ins_cols

    if not insert_lines:
        report.append({"file": f.name, "table": "", "status": "NO INSERTS"})
        print(f"NO INSERTS  {f.name}")
        continue

    pd.DataFrame(data, columns=cols, dtype=object).to_parquet(OUT / f"{table}.parquet", index=False)
    schemas[table] = cols
    ok = (len(data) == insert_lines) and bad == 0
    pub = PUBLISHED.get(table)
    if pub is not None and pub != len(data):
        ok = False
    report.append({
        "file": f.name, "table": table, "columns": len(cols),
        "insert_lines": insert_lines, "rows_parsed": len(data), "bad_rows": bad,
        "published_total": pub if pub is not None else "",
        "status": "OK" if ok else "CHECK",
    })
    flag = "OK   " if ok else "CHECK"
    print(f"{flag} {f.name:<58} {len(data):>9} rows  bad={bad}")

fieldnames = sorted({k for r in report for k in r})
with REPORT.open("w", newline="", encoding="utf-8") as h:
    w = csv.DictWriter(h, fieldnames=fieldnames)
    w.writeheader()
    w.writerows(report)

print()
print("--- COLUMNS BY TABLE ---")
for t, c in schemas.items():
    print(f"{t}: {', '.join(c)}")