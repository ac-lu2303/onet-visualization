import pandas as pd

c = pd.read_csv("data/interim/coverage_baseline.csv")
skip = ["onetsoc_code", "title", "major_group", "job_zone", "core_domains_present",
        "core_domains_total", "emerging_tasks", "sample_of_reported_titles"]
domains = [col for col in c.columns if col not in skip]
c["missing"] = c[domains].apply(lambda r: ", ".join(d for d in domains if not r[d]), axis=1)

g93 = c[c["core_domains_present"] == 1]
rest = g93[~g93["title"].str.contains("All Other")]
print(f"=== {len(rest)} of the {len(g93)} 'only job titles' occupations without 'All Other' ===")
print(rest[["onetsoc_code", "title"]].to_string(index=False))

g32 = c[c["missing"] == "specific_interest_areas, work_styles"]
ext = g32[~g32["onetsoc_code"].str.endswith(".00")]
print()
print(f"=== {len(g32)} occupations missing only interest areas and work styles ===")
print(f"Codes that do NOT end in .00: {len(ext)}")
print(f"Codes that end in .00: {len(g32) - len(ext)}")
print(g32[g32["onetsoc_code"].str.endswith(".00")][["onetsoc_code", "title"]].to_string(index=False))

g12 = c[c["core_domains_present"] == 9]
print()
print(f"=== {len(g12)} occupations with tasks but no ratings ===")
print(g12[["onetsoc_code", "title"]].to_string(index=False))

print()
print("Codes ending in .00 across all occupations:", int(c["onetsoc_code"].str.endswith(".00").sum()))