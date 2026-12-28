"""Command line: lead-agent --run v2 [--companies C01,C08] [--run-date 2026-12-10]"""

import argparse
import asyncio
import json
import shutil
from datetime import date, datetime
from pathlib import Path

from lead_agent.cache import Cache
from lead_agent.config import Settings
from lead_agent.factory import build_fetcher, build_llm, build_search
from lead_agent.pipeline.inputs import load_companies, load_crm, load_labels, load_tiers
from lead_agent.pipeline.normalise import group_companies
from lead_agent.pipeline.runner import Clients, Research, decide, merge_same_company, research_all
from lead_agent.pipeline.tiering import Decision
from lead_agent.report import write_results
from lead_agent.tracing import RunLog


def main() -> None:
    parser = argparse.ArgumentParser(description="Research companies and tier them as sales leads.")
    parser.add_argument("--run", default="dev", help="run name; output goes to runs/<run>/ (v2 is the final)")
    parser.add_argument("--companies", help="comma-separated company ids, e.g. C01,C08 (default: all)")
    parser.add_argument("--run-date", type=date.fromisoformat, help="YYYY-MM-DD (default: 2026-12-10)")
    args = parser.parse_args()

    settings = Settings(run_date=args.run_date) if args.run_date else Settings()
    asyncio.run(run(settings, args.run, args.companies))


async def run(settings: Settings, run_name: str, company_ids: str | None) -> None:
    companies = load_companies(settings.data_dir / "companies.csv")
    accounts = load_crm(settings.data_dir / "crm_accounts.csv")
    if company_ids:
        wanted = set(company_ids.split(","))
        companies = [c for c in companies if c.company_id in wanted]

    cache = Cache(settings.cache_dir)
    clients = Clients(build_llm(settings, cache), build_search(settings, cache), build_fetcher(cache))
    out_dir = new_run_folder(settings.runs_dir, run_name)
    log = RunLog(out_dir / "log.jsonl")
    try:
        results = await research_all(group_companies(companies, accounts), accounts, clients, settings, log)
    finally:
        await clients.fetcher.close()

    outcomes = [(research, decide(research, log)) for research in merge_same_company(results)]
    tiers = {c.company_id: decision.tier.value for research, decision in outcomes for c in research.companies}
    (out_dir / "tiers.json").write_text(json.dumps(dict(sorted(tiers.items())), indent=2))

    v1_tiers = load_tiers(settings.runs_dir / "v1" / "tiers.json")
    write_results(outcomes, load_labels(settings.labels_path), v1_tiers, settings, out_dir / "results.xlsx")
    if run_name == "v2" and not company_ids:  # only the final full run becomes the deliverable
        shutil.copy(out_dir / "results.xlsx", settings.results_path)
    print(f"Results: {out_dir / 'results.xlsx'}")
    print_summary(outcomes)


def new_run_folder(runs_dir: Path, name: str) -> Path:
    """A folder for this run. Earlier runs are never overwritten: a reused name gets a timestamp."""
    folder = runs_dir / name
    if folder.exists():
        folder = runs_dir / f"{name}-{datetime.now():%Y%m%d-%H%M%S}"
    return folder


def print_summary(outcomes: list[tuple[Research, Decision]]) -> None:
    for research, decision in sorted(outcomes, key=lambda o: o[0].companies[0].company_id):
        ids = ",".join(c.company_id for c in research.companies)
        trace = research.trace
        print(
            f"{ids:8} {decision.tier.value:13} claims={len(decision.claims):<2} "
            f"tokens={trace.tokens:<7} errors={trace.errors:<2} {decision.reason[:90]}"
        )


if __name__ == "__main__":
    main()
