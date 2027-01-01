"""Fills the results template. The template is loaded and its rows written; it is never rebuilt."""

from pathlib import Path

from openpyxl import load_workbook

from lead_agent.config import Settings
from lead_agent.pipeline.runner import Research
from lead_agent.pipeline.tiering import Decision
from lead_agent.schemas import Claim
from lead_agent.tracing import Trace

EXAMPLE_ROW = 2


def write_results(
    outcomes: list[tuple[Research, Decision]],
    my_labels: dict[str, str],
    v1_tiers: dict[str, str],
    settings: Settings,
    path: Path,
) -> None:
    leads, claims, evals, traces = [], [], [], []
    for research, decision in outcomes:
        claim_ids = []
        for claim in decision.claims:
            claim_ids.append(f"CL{len(claims) + 1:02d}")
            claims.append(claim_row(claim_ids[-1], claim))
        for company in research.companies:  # rows of one company share its tier, claims and trace
            company_id, tier = company.company_id, decision.tier.value
            leads.append([company_id, tier, ", ".join(claim_ids), decision.reason])
            evals.append([company_id, my_labels.get(company_id, ""), v1_tiers.get(company_id, ""), tier])
            traces.append(trace_row(company_id, research.trace, settings))

    workbook = load_workbook(settings.data_dir / "results_template.xlsx")
    for sheet, rows in {"Leads": leads, "Claims": claims, "Eval": evals, "Trace": traces}.items():
        workbook[sheet].delete_rows(EXAMPLE_ROW)
        for row in sorted(rows):
            workbook[sheet].append(row)
    workbook.save(path)


def claim_row(claim_id: str, claim: Claim) -> list:
    date = claim.event_date.isoformat() if claim.event_date else ""
    return [claim_id, claim.company_id, claim.claim, date, claim.url, claim.quote]


def trace_row(company_id: str, trace: Trace, settings: Settings) -> list:
    cost = settings.cost_usd(trace.input_tokens, trace.cached_tokens, trace.output_tokens)
    return [
        company_id,
        trace.searches,
        trace.pages_read,
        trace.tokens,
        round(cost, 4),
        round(trace.seconds, 1),
        trace.errors,
        " ".join(trace.urls_read),
    ]
