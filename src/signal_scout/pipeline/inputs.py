"""Reads the two uploaded files. Column names are matched loosely, and every problem is explained in words
the user can act on."""

import csv
import io

from signal_scout.pipeline.normalise import plain_words
from signal_scout.schemas import Company, CrmAccount, CrmStatus

# Our name for each column, and the headers we accept for it ("Account Name" and "account_name" are equal).
# Any other column, such as the CRM's notes, is ignored.
COMPANY_COLUMNS = {
    "name": ["company name", "company", "name", "account name"],
    "country": ["country", "billing country", "region"],
}
CRM_COLUMNS = {
    "name": ["account name", "account", "company name", "company", "name"],
    "status": ["status", "account status", "type", "account type", "lifecycle stage"],
    "domain": ["domain", "website", "company domain name", "url"],
    "last_activity": ["last activity date", "last activity", "last contacted"],
}
STATUSES = {
    "customer": CrmStatus.CUSTOMER,
    "client": CrmStatus.CUSTOMER,
    "active customer": CrmStatus.CUSTOMER,
    "churned": CrmStatus.CHURNED,
    "former customer": CrmStatus.CHURNED,
    "prospect": CrmStatus.PROSPECT,
    "lead": CrmStatus.PROSPECT,
    "opportunity": CrmStatus.PROSPECT,
}


class InputError(Exception):
    """A problem with an uploaded file, in words for the user."""


def parse_companies(text: str) -> list[Company]:
    rows = read_table(text, "companies", COMPANY_COLUMNS, required=["name"])
    if not rows:
        raise InputError("The companies file has no rows under its header.")
    return [
        Company(company_id=f"C{number:02d}", name=row["name"], country=row["country"])
        for number, row in enumerate(rows, start=1)
    ]


def parse_crm(text: str) -> list[CrmAccount]:
    """The CRM is optional: no text means no accounts."""
    if not text.strip():
        return []
    rows = read_table(text, "CRM", CRM_COLUMNS, required=["name", "status"])
    return [CrmAccount(**{**row, "status": parse_status(row)}) for row in rows]


def parse_status(row: dict[str, str]) -> CrmStatus:
    """An unknown status is never guessed: treating a customer as a prospect is the costly mistake."""
    status = STATUSES.get(plain_words(row["status"]))
    if status is None:
        raise InputError(
            f"CRM account {row['name']!r} has the status {row['status']!r}. "
            "Please use Customer, Prospect or Churned."
        )
    return status


def read_table(
    text: str, file: str, columns: dict[str, list[str]], required: list[str]
) -> list[dict[str, str]]:
    """The rows as {our column name: value}. A missing optional column is an empty text."""
    lines = text.lstrip("\ufeff").strip()
    if not lines:
        raise InputError(f"The {file} file is empty.")
    if lines.startswith("PK"):  # how every .xlsx file begins
        raise InputError(f"The {file} file is an Excel workbook. Please save it as CSV first.")
    delimiter = max(",;\t", key=lines.splitlines()[0].count)
    try:
        header, *rows = csv.reader(io.StringIO(lines, newline=None), delimiter=delimiter)
    except csv.Error as error:
        raise InputError(f"The {file} file is not a valid CSV: {error}.") from error
    found = [plain_words(cell) for cell in header]

    places = {}
    for column, accepted in columns.items():
        place = next((found.index(name) for name in accepted if name in found), None)
        if place is None and column in required:
            raise InputError(f"The {file} file needs a {accepted[0]!r} column. It has: {', '.join(header)}.")
        places[column] = place

    table = [
        {column: cell(row, place) for column, place in places.items()}
        for row in rows
        if any(value.strip() for value in row)
    ]
    for number, row in enumerate(table, start=1):
        if not row["name"]:
            raise InputError(f"Row {number} of the {file} file has no name.")
    return table


def cell(row: list[str], place: int | None) -> str:
    return row[place].strip() if place is not None and place < len(row) else ""
