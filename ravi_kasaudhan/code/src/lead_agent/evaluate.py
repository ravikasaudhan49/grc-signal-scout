"""Compares the v1 and v2 runs with my hand labels: per-company table, accuracy, and what changed.

Run with `make eval`. The labels are read here only, never by the pipeline.
"""

from lead_agent.config import Settings
from lead_agent.pipeline.inputs import load_labels, load_tiers


def main() -> None:
    settings = Settings()
    labels = load_labels(settings.labels_path)
    v1 = load_tiers(settings.runs_dir / "v1" / "tiers.json")
    v2 = load_tiers(settings.runs_dir / "v2" / "tiers.json")

    print(f"{'company':8} {'my label':13} {'v1':16} {'v2':16}")
    for company_id, label in sorted(labels.items()):
        cells = [mark(run.get(company_id, "-"), label) for run in (v1, v2)]
        print(f"{company_id:8} {label:13} {cells[0]:16} {cells[1]:16}")

    print(f"\nv1 matches {score(v1, labels)}, v2 matches {score(v2, labels)}")
    changed = [c for c in sorted(labels) if v1.get(c) != v2.get(c)]
    worse = [c for c in changed if v1.get(c) == labels[c]]
    print("Changed in v2:", ", ".join(f"{c} {v1.get(c)} -> {v2.get(c)}" for c in changed) or "none")
    print("Worse in v2:", ", ".join(worse) or "none")


def mark(tier: str, label: str) -> str:
    return f"{tier} {'ok' if tier == label else 'MISS'}"


def score(tiers: dict[str, str], labels: dict[str, str]) -> str:
    hits = sum(tiers.get(company_id) == label for company_id, label in labels.items())
    return f"{hits}/{len(labels)}"


if __name__ == "__main__":
    main()
