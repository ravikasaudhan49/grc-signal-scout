from datetime import date

from lead_agent.config import Settings
from lead_agent.pipeline.crm import crm_claim, customers_named, match_crm
from lead_agent.pipeline.inputs import load_companies, load_crm
from lead_agent.pipeline.normalise import group_companies, name_aliases, normalise_name
from lead_agent.schemas import Company, CrmAccount, CustomerLink, Entity, Relation

DATA = Settings().data_dir


def account(name: str, domain: str, status: str = "Customer") -> CrmAccount:
    return CrmAccount(
        account_name=name,
        domain=domain,
        status=status,
        employees=100,
        last_activity_date=date(2026, 9, 1),
        notes="",
        quote=f"{name},{domain},{status},100,2026-09-01",
    )


ACME = account("Acme Ltd", "acme.com")
GLOBEX = account("Globex Holdings Inc", "globex.com", status="Prospect")


def relations(company_name: str, entity: Entity) -> list[Relation]:
    return [m.relation for m in match_crm(company_name, entity, [ACME, GLOBEX])]


def test_normalise_name_strips_legal_suffixes_and_brackets():
    assert normalise_name("Synopsys, Inc.") == "synopsys"
    assert normalise_name("Razorpay Software Pvt Ltd") == "razorpay software"
    assert name_aliases("Paytm (One 97 Communications)") == {"paytm", "one 97 communications"}


def test_domain_match_is_self():
    assert relations("Acme", Entity(official_domain="https://www.acme.com/")) == [Relation.SELF]


def test_same_name_different_domain_is_name_only():
    assert relations("Acme", Entity(official_domain="acme.io")) == [Relation.NAME_ONLY]


def test_former_name_parent_and_subsidiary_links():
    assert relations("Newco", Entity(official_domain="newco.com", former_names=["Acme Limited"])) == [
        Relation.FORMER_NAME
    ]
    assert relations("Smallco", Entity(official_domain="small.co", parent="ACME LTD")) == [Relation.PARENT]
    assert relations("Bigco", Entity(official_domain="big.co", subsidiaries=["Acme"])) == [
        Relation.SUBSIDIARY
    ]


def test_agent_claimed_link_by_name_or_domain():
    link = CustomerLink(customer="acme.com", url="https://news.example", quote="...")
    assert relations("Otherco", Entity(official_domain="other.co", customer_link=link)) == [
        Relation.AGENT_CLAIM
    ]


def test_unrelated_company_has_no_match():
    assert relations("Initech", Entity(official_domain="initech.com")) == []


def test_crm_quote_is_the_raw_row_without_notes():
    accounts = {a.account_name: a for a in load_crm(DATA / "crm_accounts.csv")}
    raw_lines = (DATA / "crm_accounts.csv").read_text().splitlines()
    for acc in accounts.values():
        assert acc.quote.endswith(acc.last_activity_date.isoformat())
        assert any(line.startswith(acc.quote) for line in raw_lines)
        if acc.notes:
            assert acc.notes not in acc.quote


def test_crm_claim_points_to_the_account():
    claim = crm_claim("C99", ACME)
    assert claim.url == "crm:Acme Ltd"
    assert claim.event_date == date(2026, 9, 1)
    assert claim.quote == ACME.quote


def test_group_rows_of_the_same_company():
    companies = [
        Company(company_id="C1", name="Acme", country="UK"),
        Company(company_id="C2", name="Acme Ltd", country="UK"),
        Company(company_id="C3", name="Initech", country="US"),
    ]
    groups = group_companies(companies, [ACME])
    assert [[c.company_id for c in g] for g in groups] == [["C1", "C2"], ["C3"]]


def test_real_inputs_load():
    assert len(load_companies(DATA / "companies.csv")) == 10
    assert len(load_crm(DATA / "crm_accounts.csv")) == 13


def test_customers_named_in_text_by_name_or_domain():
    assert customers_named("Globex completed its purchase of Acme last year.", [ACME]) == [ACME]
    assert customers_named("See https://www.acme.com/news for details.", [ACME]) == [ACME]
    assert customers_named("Acmeville council approved the plan.", [ACME]) == []  # whole words only
