import pandas as pd

c = pd.read_csv("data/interim/coverage_baseline.csv")
skip = ["onetsoc_code", "title", "major_group", "job_zone", "core_domains_present",
        "core_domains_total", "emerging_tasks", "sample_of_reported_titles"]
domains = [col for col in c.columns if col not in skip]
c["missing"] = c[domains].apply(lambda r: ", ".join(d for d in domains if not r[d]), axis=1)

for pattern, sub in c.groupby("missing"):
    if pattern == "":
        continue
    other = int(sub["title"].str.contains("All Other").sum())
    print(f"--- {len(sub)} occupations, {other} with 'All Other' in the title ---")
    print("Missing:", pattern[:160])
    print(sub[["onetsoc_code", "title"]].head(10).to_string(index=False))
    print()