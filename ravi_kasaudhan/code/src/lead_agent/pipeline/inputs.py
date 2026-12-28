"""Loading the input CSV files, my hand labels, and the tiers of an earlier run."""

import csv
import json
from pathlib import Path

from lead_agent.schemas import Company, CrmAccount


def load_companies(path: Path) -> list[Company]:
    with path.open(encoding="utf-8", newline="") as file:
        return [
            Company(company_id=row["company_id"], name=row["company_name"], country=row["country"])
            for row in csv.DictReader(file)
        ]


def load_crm(path: Path) -> list[CrmAccount]:
    """Parses each row and keeps its raw text (minus notes) as the quote for CRM claims."""
    lines = path.read_text(encoding="utf-8").splitlines()
    header = next(csv.reader(lines[:1]))
    accounts = []
    for line in lines[1:]:
        if not line.strip():
            continue
        row = dict(zip(header, next(csv.reader([line])), strict=True))
        accounts.append(
            CrmAccount(
                account_name=row["account_name"],
                domain=row["domain"],
                status=row["status"],
                employees=row["employees"],
                last_activity_date=row["last_activity_date"],
                notes=row["notes"],
                quote=row_up_to(line, row["last_activity_date"]),
            )
        )
    return accounts


def row_up_to(line: str, field: str) -> str:
    """The raw line cut right after `field`, so the quote stays an exact copy of the CRM row."""
    return line[: line.index(field) + len(field)]


def load_labels(path: Path) -> dict[str, str]:
    """My hand labels (company_id -> tier). Read only for the Eval tab, never by the pipeline."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as file:
        return {row["company_id"]: row["my_label"] for row in csv.DictReader(file)}


def load_tiers(path: Path) -> dict[str, str]:
    """A run's tiers (company_id -> tier) from its tiers.json, or {} if that run does not exist."""
    return json.loads(path.read_text()) if path.exists() else {}
