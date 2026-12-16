"""Step 4: validate the parsed tables and compute the coverage baseline."""
import json
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PQ = ROOT / "data" / "interim" / "parquet"
OUT = ROOT / "data" / "interim"

# Domain list: key, label, group (ONET content model), table, optional?
DOMAINS = [
    ("abilities", "Abilities", "Worker Characteristics", "abilities", False),
    ("career_interest_types", "Career Interest Types", "Worker Characteristics", "career_interest_types", False),
    ("specific_interest_areas", "Specific Interest Areas", "Worker Characteristics", "specific_interest_areas", False),
    ("work_styles", "Work Styles", "Worker Characteristics", "work_styles", False),
    ("software_skills", "Software Skills", "Worker Requirements", "software_skills", False),
    ("essential_skills", "Essential Skills", "Worker Requirements", "essential_skills", False),
    ("transferable_skills", "Transferable Skills", "Worker Requirements", "transferable_skills", False),
    ("knowledge", "Knowledge", "Worker Requirements", "knowledge", False),
    ("education", "Education", "Worker Requirements", "education", False),
    ("training_and_experience", "Training and Experience", "Experience Requirements", "training_and_experience", False),
    ("job_zones", "Job Zone", "Experience Requirements", "job_zones", False),
    ("work_activities", "Work Activities", "Occupational Requirements", "work_activities", False),
    ("work_context", "Work Context", "Occupational Requirements", "work_context", False),
    ("task_statements", "Task Statements", "Occupation-Specific Information", "task_statements", False),
    ("task_ratings", "Task Ratings", "Occupation-Specific Information", "task_ratings", False),
    ("tasks_to_dwas", "Task-to-DWA Mappings", "Occupation-Specific Information", "tasks_to_dwas", False),
    ("job_titles", "Job Titles", "Occupation-Specific Information", "job_titles", False),
    ("related_occupations", "Related Occupations", "Occupation-Specific Information", "related_occupations", False),
    ("emerging_tasks", "Emerging Tasks", "Occupation-Specific Information", "emerging_tasks", True),
    ("sample_of_reported_titles", "Sample of Reported Titles", "Occupation-Specific Information", "sample_of_reported_titles", True),
]

tables = {}
for p in sorted(PQ.iterdir()):
    if p.suffix == ".parquet":
        tables[p.stem] = pd.read_parquet(p)
print(f"{len(tables)} tables loaded from {PQ}")

occ_df = tables["occupation_data"]
occ = set(occ_df["onetsoc_code"])

checks = []


def add(name, ok, detail):
    checks.append({"check": name, "status": "PASS" if ok else "REVIEW", "detail": detail})
    print(f'{"PASS  " if ok else "REVIEW"} {name}: {detail}')


# ---------- 1. Primary key on the occupation master ----------
dups = int(occ_df["onetsoc_code"].duplicated().sum())
add("occupation_data primary key unique", dups == 0,
    f"{len(occ_df)} rows, {len(occ)} unique codes, {dups} duplicates")

# ---------- 2. Occupation codes point to the master ----------
for name, df in tables.items():
    for col in ("onetsoc_code", "related_onetsoc_code"):
        if col in df.columns and name != "occupation_data":
            vals = set(df[col].dropna())
            orphans = vals - occ
            add(f"{name}.{col} in occupation_data", len(orphans) == 0,
                f"{len(vals)} distinct codes, {len(orphans)} not in master")

# ---------- 3. Element ids point to the content model (or the work-activity hierarchy) ----------
known = set(tables["content_model_reference"]["element_id"])
if "gwas_to_iwas" in tables:
    known |= set(tables["gwas_to_iwas"]["iwa_element_id"])
if "gwas_to_iwas_to_dwas" in tables:
    known |= set(tables["gwas_to_iwas_to_dwas"]["dwa_element_id"])
for name, df in tables.items():
    if name == "content_model_reference":
        continue
    for col in df.columns:
        if col == "element_id" or col.endswith("_element_id"):
            vals = set(df[col].dropna())
            orphans = vals - known
            add(f"{name}.{col} known element", len(orphans) == 0,
                f"{len(vals)} distinct ids, {len(orphans)} unknown" +
                (f" e.g. {sorted(orphans)[:3]}" if orphans else ""))

# ---------- 4. Scale ids point to scales_reference ----------
if "scales_reference" in tables:
    scales = set(tables["scales_reference"]["scale_id"])
    for name, df in tables.items():
        if "scale_id" in df.columns and name != "scales_reference":
            vals = set(df["scale_id"].dropna())
            add(f"{name}.scale_id in scales_reference", len(vals - scales) == 0,
                f"{len(vals)} distinct scale ids, {len(vals - scales)} unknown")

# ---------- 5. Task links ----------
if "task_statements" in tables:
    task_ids = set(tables["task_statements"]["task_id"])
    for name in ("task_ratings", "tasks_to_dwas"):
        if name in tables:
            vals = set(tables[name]["task_id"].dropna())
            add(f"{name}.task_id in task_statements", len(vals - task_ids) == 0,
                f"{len(vals)} distinct tasks, {len(vals - task_ids)} not in task_statements")
    if "emerging_tasks" in tables:
        vals = set(tables["emerging_tasks"]["original_task_id"].dropna())
        add("emerging_tasks.original_task_id in task_statements", len(vals - task_ids) == 0,
            f"{len(vals)} linked ids, {len(vals - task_ids)} not in task_statements")
    if "tasks_to_dwas" in tables:
        mapped = set(tables["tasks_to_dwas"]["task_id"])
        add("every task statement has a DWA mapping", len(task_ids - mapped) == 0,
            f"{len(task_ids)} tasks, {len(task_ids - mapped)} without a DWA mapping")

# ---------- 6. Work-activity hierarchy consistency ----------
if "gwas_to_iwas" in tables and "gwas_to_iwas_to_dwas" in tables:
    pairs_a = set(zip(tables["gwas_to_iwas"]["gwa_element_id"], tables["gwas_to_iwas"]["iwa_element_id"]))
    d = tables["gwas_to_iwas_to_dwas"]
    pairs_b = set(zip(d["gwa_element_id"], d["iwa_element_id"]))
    add("DWA table (GWA, IWA) pairs exist in GWA-to-IWA table", len(pairs_b - pairs_a) == 0,
        f"{len(pairs_b)} pairs, {len(pairs_b - pairs_a)} missing from the GWA-to-IWA table")
    add("DWA ids unique in hierarchy table", int(d["dwa_element_id"].duplicated().sum()) == 0,
        f"{len(d)} rows, {int(d['dwa_element_id'].duplicated().sum())} duplicate dwa ids")

# ---------- 7. Fully duplicated rows ----------
for name, df in tables.items():
    n = int(df.duplicated().sum())
    if n:
        add(f"{name} has no fully duplicated rows", False, f"{n} duplicated rows")
add("duplicate-row scan completed", True, f"{len(tables)} tables scanned")

# ---------- 8. Flag columns (informational) ----------
for name in ("abilities", "work_context"):
    if name in tables:
        for col in ("recommend_suppress", "not_relevant"):
            if col in tables[name].columns:
                counts = tables[name][col].value_counts(dropna=False).to_dict()
                print(f"INFO   {name}.{col} values: {counts}")

# ---------- Coverage ----------
print()
print("=== COVERAGE BASELINE ===")
all_codes = sorted(occ)
cov = pd.DataFrame(index=all_codes)
cov.index.name = "onetsoc_code"
summary = []
for key, label, group, table, optional in DOMAINS:
    if table not in tables:
        print(f"SKIP   {label}: table {table} not found")
        continue
    df = tables[table]
    present = set(df["onetsoc_code"].dropna()) & occ
    cov[key] = [c in present for c in all_codes]
    summary.append({
        "key": key, "label": label, "group": group, "table": table, "optional": optional,
        "rows": int(len(df)), "occupations_with_data": len(present),
        "occupations_without_data": len(occ) - len(present),
        "share_with_data": round(len(present) / len(occ), 4),
    })

print(f'{"Domain":<30} {"Rows":>9} {"With":>6} {"Without":>8} {"Share":>7}')
for s in summary:
    tag = " (optional)" if s["optional"] else ""
    print(f'{s["label"]:<30} {s["rows"]:>9} {s["occupations_with_data"]:>6} '
          f'{s["occupations_without_data"]:>8} {s["share_with_data"]:>7.1%}{tag}')

core_keys = [s["key"] for s in summary if not s["optional"]]
cov["core_domains_present"] = cov[core_keys].sum(axis=1)
cov["core_domains_total"] = len(core_keys)

print()
print(f"Core domains: {len(core_keys)}")
dist = cov["core_domains_present"].value_counts().sort_index(ascending=False)
print("Occupations by number of core domains present:")
for k, v in dist.items():
    print(f"  {int(k):>2} of {len(core_keys)}: {int(v)} occupations")

patterns = Counter()
for code in all_codes:
    missing = tuple(k for k in core_keys if not cov.at[code, k])
    patterns[missing] += 1
print()
print("Most common missing-domain patterns (core domains only):")
for missing, n in patterns.most_common(8):
    label = "none missing" if not missing else ", ".join(missing)
    print(f"  {n:>5} occupations: {label}")

# Save coverage with title, major group and job zone
jz = tables.get("job_zones")
jz_map = dict(zip(jz["onetsoc_code"], jz["job_zone"])) if jz is not None else {}
title_map = dict(zip(occ_df["onetsoc_code"], occ_df["title"]))
cov_out = cov.reset_index()
cov_out.insert(1, "title", cov_out["onetsoc_code"].map(title_map))
cov_out.insert(2, "major_group", cov_out["onetsoc_code"].str[:2])
cov_out.insert(3, "job_zone", cov_out["onetsoc_code"].map(jz_map))
cov_out.to_csv(OUT / "coverage_baseline.csv", index=False)

report = {
    "occupations_in_master": len(occ),
    "tables_loaded": len(tables),
    "checks": checks,
    "coverage": summary,
    "core_domain_distribution": {str(int(k)): int(v) for k, v in dist.items()},
}
with (OUT / "integrity_report.json").open("w", encoding="utf-8") as h:
    json.dump(report, h, indent=2)

review = [c for c in checks if c["status"] == "REVIEW"]
print()
print(f"{len(checks)} checks run: {len(checks) - len(review)} PASS, {len(review)} REVIEW")
print(f"Saved: {OUT / 'coverage_baseline.csv'}")
print(f"Saved: {OUT / 'integrity_report.json'}")