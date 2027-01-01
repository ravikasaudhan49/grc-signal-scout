"""Compares two runs with my hand labels: a table, the accuracy, and what changed between them.

`make eval` compares v1 and v2; `python -m lead_agent.evaluate v2 dev` compares any two runs.
The labels are read here and for the Eval tab only, never by the pipeline.
"""

import sys

from lead_agent.config import Settings
from lead_agent.pipeline.inputs import load_labels, load_tiers


def main() -> None:
    before, after = sys.argv[1:] or ("v1", "v2")
    settings = Settings()
    labels = load_labels(settings.labels_path)
    old, new = (load_tiers(settings.runs_dir / run / "tiers.json") for run in (before, after))

    print(f"{'company':8} {'my label':13} {before:16} {after:16}")
    for company_id, label in sorted(labels.items()):
        cells = [mark(tiers.get(company_id, "-"), label) for tiers in (old, new)]
        print(f"{company_id:8} {label:13} {cells[0]:16} {cells[1]:16}")

    print(f"\n{before} matches {score(old, labels)}, {after} matches {score(new, labels)}")
    changed = [c for c in sorted(labels) if old.get(c) != new.get(c)]
    worse = [c for c in changed if old.get(c) == labels[c]]
    print(f"Changed in {after}:", ", ".join(f"{c} {old.get(c)} -> {new.get(c)}" for c in changed) or "none")
    print(f"Worse in {after}:", ", ".join(worse) or "none")


def mark(tier: str, label: str) -> str:
    return f"{tier} {'ok' if tier == label else 'MISS'}"


def score(tiers: dict[str, str], labels: dict[str, str]) -> str:
    hits = sum(tiers.get(company_id) == label for company_id, label in labels.items())
    return f"{hits}/{len(labels)}"


if __name__ == "__main__":
    main()
