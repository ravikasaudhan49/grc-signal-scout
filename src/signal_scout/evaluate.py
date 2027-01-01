"""Compares a run of the example companies with their hand labels. Use it after changing a prompt or a rule:

python -m signal_scout.evaluate            # the latest run
python -m signal_scout.evaluate 20270101-130000
"""

import csv
import sys

from signal_scout.config import ROOT
from signal_scout.web.runs import Runs


def main() -> None:
    runs = Runs()
    run_id = sys.argv[1] if len(sys.argv) > 1 else runs.all()[0]["id"]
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
