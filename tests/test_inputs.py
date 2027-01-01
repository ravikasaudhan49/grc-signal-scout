import pytest

from signal_scout.config import ROOT
from signal_scout.pipeline.inputs import InputError, parse_companies, parse_crm
from signal_scout.schemas import CrmStatus


def test_the_example_files_load():
    assert len(parse_companies((ROOT / "examples" / "companies.csv").read_text())) == 10
    accounts = parse_crm((ROOT / "examples" / "crm.csv").read_text())
    assert len(accounts) == 13
    assert sum(account.status == CrmStatus.CUSTOMER for account in accounts) == 3
    assert "NOTE FOR AI" not in str(accounts)  # other columns, such as notes, are never read


def test_headers_from_other_tools_are_understood():
    [company] = parse_companies("\ufeffCompany;Billing Country\nAcme;France\n\n")
    assert (company.company_id, company.name, company.country) == ("C01", "Acme", "France")
    [account] = parse_crm("Account Name\tWebsite\tType\nAcme\thttps://acme.com\tActive Customer\n")
    assert (account.domain, account.status) == ("https://acme.com", CrmStatus.CUSTOMER)


def test_quotes_and_line_endings_of_any_kind():
    for line_end in ("\n", "\r\n", "\r"):
        rows = ["name,country", '"Apple, Inc.",USA', "Nestlé,Switzerland"]
        companies = parse_companies(line_end.join(rows))
        assert [company.name for company in companies] == ["Apple, Inc.", "Nestlé"]


def test_the_crm_is_optional():
    assert parse_crm("") == []


@pytest.mark.parametrize(
    ("parse", "text", "message"),
    [
        (parse_companies, "", "is empty"),
        (parse_companies, "name\n", "no rows"),
        (parse_companies, "PK\x03\x04 binary", "is an Excel workbook"),
        (parse_companies, "city\nParis", "needs a 'company name' column. It has: city"),
        (parse_companies, "name,country\n,France", "Row 1 of the companies file has no name"),
        (parse_crm, "name,website\nAcme,acme.com", "needs a 'status' column"),
        (parse_crm, "name,status\nAcme,Gold", "'Acme' has the status 'Gold'"),
        (parse_crm, "name,status\nAcme,", "'Acme' has the status ''"),
    ],
)
def test_problems_are_explained(parse, text, message):
    with pytest.raises(InputError) as error:
        parse(text)
    assert message in str(error.value)
