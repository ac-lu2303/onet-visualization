"""Step 5: export small JSON files for the web app."""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
INTERIM = ROOT / "data" / "interim"
PQ = INTERIM / "parquet"
OUT = ROOT / "web" / "public" / "data"
OUT.mkdir(parents=True, exist_ok=True)

RELEASE = {"version": "31.0", "month": "August 2026", "sql_format": "MySQL"}

MAJOR_GROUPS = {
    "11": "Management", "13": "Business and Financial Operations",
    "15": "Computer and Mathematical", "17": "Architecture and Engineering",
    "19": "Life, Physical, and Social Science", "21": "Community and Social Service",
    "23": "Legal", "25": "Educational Instruction and Library",
    "27": "Arts, Design, Entertainment, Sports, and Media",
    "29": "Healthcare Practitioners and Technical", "31": "Healthcare Support",
    "33": "Protective Service", "35": "Food Preparation and Serving Related",
    "37": "Building and Grounds Cleaning and Maintenance",
    "39": "Personal Care and Service", "41": "Sales and Related",
    "43": "Office and Administrative Support", "45": "Farming, Fishing, and Forestry",
    "47": "Construction and Extraction", "49": "Installation, Maintenance, and Repair",
    "51": "Production", "53": "Transportation and Material Moving",
    "55": "Military Specific",
}

GAP_LABELS = {
    "complete": "Complete: data in all core domains",
    "residual_all_other": "Residual All Other category: job titles only",
    "military": "Military-specific occupation: job titles only",
    "titles_only_other": "Job titles only (other)",
    "extension_no_interests_styles": "Detailed extension: no interest areas or work styles",
    "tasks_without_ratings": "Tasks listed, but no ratings-based domains",
    "no_education_training": "No education or training data",
    "other_partial": "Other partial coverage",
}

NO_RATINGS = {"abilities", "essential_skills", "transferable_skills", "knowledge",
              "education", "training_and_experience", "work_activities",
              "work_context", "task_ratings"}
NO_INTERESTS_STYLES = {"specific_interest_areas", "work_styles"}
NO_EDU_TRAIN = {"education", "training_and_experience"}

report = json.loads((INTERIM / "integrity_report.json").read_text(encoding="utf-8"))
dom = report["coverage"]
all_keys = [d["key"] for d in dom]
core_keys = [d["key"] for d in dom if not d["optional"]]

cov = pd.read_csv(INTERIM / "coverage_baseline.csv", dtype=str)


def gap_group(row):
    missing = set(k for k in core_keys if row[k] != "True")
    if not missing:
        return "complete"
    present = set(core_keys) - missing
    if present == {"job_titles"}:
        if "All Other" in row["title"]:
            return "residual_all_other"
        if row["major_group"] == "55":
            return "military"
        return "titles_only_other"
    if missing == NO_INTERESTS_STYLES:
        return "extension_no_interests_styles"
    if missing == NO_RATINGS:
        return "tasks_without_ratings"
    if missing == NO_EDU_TRAIN:
        return "no_education_training"
    return "other_partial"


cov["gap_group"] = cov.apply(gap_group, axis=1)


def nrows(table):
    p = PQ / f"{table}.parquet"
    return int(len(pd.read_parquet(p))) if p.exists() else 0


def ndistinct(table, col):
    p = PQ / f"{table}.parquet"
    if not p.exists():
        return 0
    return int(pd.read_parquet(p, columns=[col])[col].nunique())


def write(name, obj):
    with (OUT / name).open("w", encoding="utf-8") as h:
        json.dump(obj, h, separators=(",", ":"), ensure_ascii=False)
    print(f"wrote {name:<22} {(OUT / name).stat().st_size:>9} bytes")


# ---------- occupations.json ----------
occupations = []
for _, r in cov.iterrows():
    jz = r["job_zone"] if isinstance(r["job_zone"], str) and r["job_zone"] != "" else None
    occupations.append({
        "code": r["onetsoc_code"], "title": r["title"],
        "major_group": r["major_group"], "job_zone": jz,
        "gap_group": r["gap_group"],
        "core_present": int(r["core_domains_present"]),
    })
write("occupations.json", {
    "major_groups": MAJOR_GROUPS, "gap_labels": GAP_LABELS, "occupations": occupations})

# ---------- coverage.json (one 0/1 string per occupation) ----------
rows = {}
for _, r in cov.iterrows():
    rows[r["onetsoc_code"]] = "".join("1" if r[k] == "True" else "0" for k in all_keys)
write("coverage.json", {"domains": all_keys, "rows": rows})

# ---------- domains.json ----------
nodes = [{"id": "occupation", "label": "ONET-SOC Occupation", "group": "Occupation",
          "kind": "occupation", "rows": len(cov), "in_map": True}]
for d in dom:
    nodes.append({
        "id": d["key"], "label": d["label"], "group": d["group"], "kind": "domain",
        "table": d["table"], "optional": d["optional"], "rows": d["rows"],
        "occupations_with_data": d["occupations_with_data"],
        "occupations_without_data": d["occupations_without_data"],
        "share_with_data": d["share_with_data"],
        "in_map": d["key"] not in ("tasks_to_dwas", "related_occupations"),
    })
nodes.append({"id": "gwa", "label": "General Work Activities", "group": "Work Activity Taxonomy",
              "kind": "taxonomy", "table": "gwas_to_iwas",
              "rows": ndistinct("gwas_to_iwas", "gwa_element_id"), "in_map": True})
nodes.append({"id": "iwa", "label": "Intermediate Work Activities", "group": "Work Activity Taxonomy",
              "kind": "taxonomy", "table": "gwas_to_iwas",
              "rows": ndistinct("gwas_to_iwas", "iwa_element_id"), "in_map": True})
nodes.append({"id": "dwa", "label": "Detailed Work Activities", "group": "Work Activity Taxonomy",
              "kind": "taxonomy", "table": "gwas_to_iwas_to_dwas",
              "rows": ndistinct("gwas_to_iwas_to_dwas", "dwa_element_id"), "in_map": True})
groups = []
for n in nodes:
    if n["group"] not in groups:
        groups.append(n["group"])
write("domains.json", {"groups": groups, "nodes": nodes})

# ---------- edges.json ----------
mapping_keys = {"job_titles", "sample_of_reported_titles"}
edges = []
for d in dom:
    k = d["key"]
    if k in ("tasks_to_dwas", "related_occupations"):
        continue
    kind = "mapping" if k in mapping_keys else "observation"
    edges.append({"source": "occupation", "target": k, "type": kind,
                  "label": "has title" if k in mapping_keys else "has observations",
                  "table": d["table"], "rows": d["rows"]})
edges.append({"source": "occupation", "target": "occupation", "type": "mapping",
              "label": "related to", "table": "related_occupations",
              "rows": nrows("related_occupations")})
edges.append({"source": "task_statements", "target": "dwa", "type": "mapping",
              "label": "maps to", "table": "tasks_to_dwas", "rows": nrows("tasks_to_dwas")})
edges.append({"source": "gwa", "target": "iwa", "type": "hierarchy", "label": "contains",
              "table": "gwas_to_iwas", "rows": nrows("gwas_to_iwas")})
edges.append({"source": "iwa", "target": "dwa", "type": "hierarchy", "label": "contains",
              "table": "gwas_to_iwas_to_dwas", "rows": nrows("gwas_to_iwas_to_dwas")})
edges.append({"source": "specific_interest_areas", "target": "career_interest_types",
              "type": "mapping", "label": "associated with",
              "table": "specific_interest_areas_to_career_interest_types",
             "rows": nrows("specific_interest_areas_to_career_interest_types")})
bridges = [
    ("abilities", "work_activities"), ("abilities", "work_context"),
    ("essential_skills", "work_activities"), ("essential_skills", "work_context"),
    ("transferable_skills", "work_activities"), ("transferable_skills", "work_context"),
    ("work_styles", "work_activities"), ("work_styles", "work_context"),
]
for a, b in bridges:
    t = f"{a}_to_{b}"
    edges.append({"source": a, "target": b, "type": "association",
                  "label": "cross-domain association", "table": t, "rows": nrows(t)})
write("edges.json", {"types": ["observation", "hierarchy", "association", "mapping"], "edges": edges})

# ---------- summary.json ----------
total = len(cov)
counts = cov["gap_group"].value_counts().to_dict()
gap_summary = [{"key": k, "label": GAP_LABELS[k], "count": int(counts.get(k, 0)),
                "share": round(counts.get(k, 0) / total, 4)} for k in GAP_LABELS]
flags = {}
for t in ("abilities", "work_context"):
    p = PQ / f"{t}.parquet"
    if p.exists():
        df = pd.read_parquet(p, columns=["recommend_suppress", "not_relevant"])
        flags[t] = {
            "rows": int(len(df)),
            "recommend_suppress_y": int((df["recommend_suppress"] == "Y").sum()),
            "not_relevant_y": int((df["not_relevant"] == "Y").sum()),
        }
complete = int(counts.get("complete", 0))
write("summary.json", {
    "release": RELEASE, "occupations": total, "core_domains": len(core_keys),
    "complete_occupations": complete, "complete_share": round(complete / total, 4),
    "incomplete_occupations": total - complete, "gap_groups": gap_summary,
    "domain_coverage": dom, "flag_counts": flags,
    "definition": "An occupation counts as having data in a domain if at least one row exists for it."})

# ---------- integrity_report.json ----------
report["release"] = RELEASE
report["gap_groups"] = gap_summary
write("integrity_report.json", report)

print()
print("Occupations by gap group:")
for g in gap_summary:
    print(f'  {g["count"]:>5}  {g["key"]}')
print(f"  {total:>5}  total")