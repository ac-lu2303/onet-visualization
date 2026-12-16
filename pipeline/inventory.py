"""Step 1: inventory the raw O*NET SQL files without loading them into memory."""
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "interim"
OUT.mkdir(parents=True, exist_ok=True)

create_re = re.compile(r"^\s*CREATE\s+TABLE\s+`?\[?(\w+)", re.I)
insert_re = re.compile(r"^\s*INSERT\s+INTO\s+`?\[?(\w+)", re.I)

rows = []
for f in sorted(RAW.glob("*.sql")):
    table = None
    inserts = 0
    unterminated = 0      # INSERT lines that don't end in ';' (possible multi-line)
    multi_row = 0         # lines containing '),(' (possible multi-row inserts)
    insert_tables = set()
    sample = ""

    with f.open(encoding="utf-8-sig", errors="replace") as h:
        for line in h:
            s = line.strip()
            if not s:
                continue
            m = create_re.match(s)
            if m and table is None:
                table = m.group(1).lower()
                continue
            m = insert_re.match(s)
            if m:
                inserts += 1
                insert_tables.add(m.group(1).lower())
                if not s.endswith(";"):
                    unterminated += 1
                if "),(" in s or "), (" in s:
                    multi_row += 1
                if not sample:
                    sample = s[:160]

    rows.append({
        "file": f.name,
        "size_mb": round(f.stat().st_size / 1_048_576, 2),
        "create_table": table,
        "insert_tables": ";".join(sorted(insert_tables)),
        "insert_lines": inserts,
        "unterminated_inserts": unterminated,
        "multi_row_lines": multi_row,
        "sample": sample,
    })

with (OUT / "inventory.csv").open("w", newline="", encoding="utf-8") as h:
    w = csv.DictWriter(h, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

print(f"{len(rows)} files found (expected 45)\n")
for r in rows:
    flag = ""
    if r["unterminated_inserts"] or r["multi_row_lines"]:
        flag = "  <-- check format"
    print(f'{r["file"]:<58} {r["size_mb"]:>8} MB  {r["insert_lines"]:>9} inserts{flag}')