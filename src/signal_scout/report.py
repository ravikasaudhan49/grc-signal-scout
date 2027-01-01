"""The results as an Excel workbook: leads, the evidence behind them, and what the research took."""

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from signal_scout.schemas import Claim, ClaimKind, Company, Result, Tier

TIER_COLOURS = {
    Tier.HOT: "F9D5CC",
    Tier.WARM: "FBE7BD",
    Tier.COLD: "D5E3F3",
    Tier.NEEDS_REVIEW: "E4DAF4",
    Tier.DISQUALIFIED: "E3E5E8",
}


def build_workbook(companies: list[Company], results: list[Result]) -> bytes:
    names = {company.company_id: company for company in companies}
    leads, evidence, research = [], [], []
    for result in results:
        for company in (names[company_id] for company_id in result.company_ids):
            leads.append([company.name, company.country, result.tier, result.reason, result.website])
        first = names[result.company_ids[0]].name
        evidence += [[first, c.claim, c.event_date, source(c), c.quote] for c in result.claims]
        cost = round(result.cost_usd, 3)
        research.append([first, result.searches, result.pages_read, cost, result.seconds])

    workbook = Workbook()
    workbook.remove(workbook.active)
    add_sheet(
        workbook, "Leads", {"Company": 26, "Country": 18, "Tier": 14, "Reason": 90, "Website": 24}, leads
    )
    columns = {"Company": 26, "What happened": 60, "Date": 12, "Source": 50, "Exact quote": 90}
    add_sheet(workbook, "Evidence", columns, evidence)
    columns = {"Company": 26, "Searches": 10, "Pages read": 11, "Cost (USD)": 11, "Seconds": 10}
    add_sheet(workbook, "Research", columns, research)

    for row in workbook["Leads"].iter_rows(min_row=2, min_col=3, max_col=3):
        row[0].fill = PatternFill("solid", fgColor=TIER_COLOURS[Tier(row[0].value)])
    file = io.BytesIO()
    workbook.save(file)
    return file.getvalue()


def add_sheet(workbook: Workbook, title: str, columns: dict[str, int], rows: list[list]) -> None:
    """`columns` maps each header to its width."""
    sheet = workbook.create_sheet(title)
    sheet.append(list(columns))
    sheet.freeze_panes = "A2"
    for number, width in enumerate(columns.values(), start=1):
        sheet.cell(1, number).font = Font(bold=True)
        sheet.column_dimensions[get_column_letter(number)].width = width
    for row in rows:
        sheet.append(row)
        for cell in sheet[sheet.max_row]:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if isinstance(cell.value, str):
                cell.data_type = "s"  # text from the web that starts with "=" must not become a formula


def source(claim: Claim) -> str:
    return "Your CRM" if claim.kind == ClaimKind.CRM else claim.url
