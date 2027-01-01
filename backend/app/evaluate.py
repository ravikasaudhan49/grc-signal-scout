"""Compares a run of the example companies with their hand labels. Use it after changing a prompt or a rule:

make evaluate                        # the latest run
make evaluate RUN=20270101-130000
make evaluate RUN=example            # the built-in example run
"""

import csv
import sys

from app.api.runs import Runs
from app.config import ROOT


def main() -> None:
    runs = Runs()
    wanted = sys.argv[1:] or [run["id"] for run in runs.all()]
    if not wanted:
        sys.exit("There are no runs yet. Start one with the files in examples/ first.")
    run_id = wanted[0]
    tiers = {c: result.tier for result in runs.results(run_id) for c in result.company_ids}
    names = {company.company_id: company.name for company in runs.companies(run_id)}
    with (ROOT / "examples" / "labels.csv").open(encoding="utf-8", newline="") as file:
        labels = {row["company_id"]: row["my_label"] for row in csv.DictReader(file)}

    for company_id, label in labels.items():
        tier = tiers.get(company_id, "-")
        differs = "" if tier == label else "differs"
        print(f"{names.get(company_id, company_id):26} {label:13} {tier:13} {differs}")
    print(f"\n{sum(tiers.get(c) == label for c, label in labels.items())} of {len(labels)} match")


if __name__ == "__main__":
    main()
