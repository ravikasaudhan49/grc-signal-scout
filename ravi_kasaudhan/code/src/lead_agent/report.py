"""Fills the results template. The template is loaded and its rows written; it is never rebuilt."""

from pathlib import Path

from openpyxl import load_workbook

from lead_agent.config import Settings
from lead_agent.pipeline.runner import Research
from lead_agent.pipeline.tiering import Decision
from lead_agent.schemas import Claim

EXAMPLE_ROW = 2


def write_results(
    outcomes: list[tuple[Research, Decision]],
    my_labels: dict[str, str],
    v1_tiers: dict[str, str],
    settings: Settings,
    path: Path,
) -> None:
    workbook = load_workbook(settings.data_dir / "results_template.xlsx")
    for sheet in workbook:
        sheet.delete_rows(EXAMPLE_ROW)

    claim_ids: dict[tuple[str, str, str], str] = {}
    rows: dict[str, list[list]] = {"Leads": [], "Claims": [], "Eval": [], "Trace": []}
    for research, decision in outcomes:
        lead_id = research.companies[0].company_id
        ids = []
        for claim in decision.claims:
            key = (lead_id, claim.url, claim.quote)  # a claim is shared only within one company
            if key not in claim_ids:
                claim_ids[key] = f"CL{len(claim_ids) + 1:02d}"
                rows["Claims"].append(claim_row(claim_ids[key], lead_id, claim))
            ids.append(claim_ids[key])

        trace = research.trace
        for company in research.companies:
            cid = company.company_id
            rows["Leads"].append([cid, decision.tier.value, ", ".join(ids), decision.reason])
            rows["Eval"].append([cid, my_labels.get(cid, ""), v1_tiers.get(cid, ""), decision.tier.value])
            rows["Trace"].append(
                [
                    cid,
                    trace.searches,
                    trace.pages_read,
                    trace.tokens,
                    round(settings.cost_usd(trace.input_tokens, trace.output_tokens), 4),
                    trace.seconds,
                    trace.errors,
                    " ".join(trace.urls_read),
                ]
            )

    for name, sheet_rows in rows.items():
        for row in sorted(sheet_rows, key=lambda row: row[0]):
            workbook[name].append(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def claim_row(claim_id: str, company_id: str, claim: Claim) -> list:
    date = claim.event_date.isoformat() if claim.event_date else ""
    return [claim_id, company_id, claim.claim, date, claim.url, claim.quote]
