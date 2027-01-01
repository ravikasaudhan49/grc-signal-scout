from fakes import account

from app.pipeline.crm import crm_claim, customers_named, match_crm
from app.pipeline.normalise import group_companies, mentions, name_aliases, normalise_name
from app.schemas import Company, CustomerLink, Entity, Relation

ACME = account("Acme Ltd", "acme.com")
GLOBEX = account("Globex Holdings Inc", "globex.com", status="Prospect")


def relations(company_name: str, entity: Entity) -> list[Relation]:
    return [m.relation for m in match_crm(company_name, entity, [ACME, GLOBEX])]


def test_normalise_name_strips_legal_suffixes_and_brackets():
    assert normalise_name("Synopsys, Inc.") == "synopsys"
    assert normalise_name("Razorpay Software Pvt Ltd") == "razorpay software"
    assert name_aliases("Paytm (One 97 Communications)") == {"paytm", "one 97 communications"}


def test_names_match_with_or_without_accents_and_in_any_alphabet():
    assert normalise_name("Nestlé S.A.") == normalise_name("NESTLE SA") == "nestle"
    assert mentions("Citroen was fined today.", "Citroën")
    assert mentions("JP Morgan was fined today.", "J.P. Morgan")
    japanese = [
        Company(company_id="C1", name="トヨタ", country=""),
        Company(company_id="C2", name="ソニー", country=""),
    ]
    assert len(group_companies(japanese, [])) == 2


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


def test_crm_claim_points_to_the_account():
    claim = crm_claim("C99", ACME)
    assert claim.url == "crm:Acme Ltd"
    assert claim.quote == "Acme Ltd, acme.com, Customer"


def test_an_account_without_a_website_matches_by_name_only():
    no_site = account("Initech", "")
    assert match_crm("Acme", Entity(official_domain=None), [no_site]) == []
    assert customers_named("Any page at all.", [no_site]) == []
    assert customers_named("Initech opened an office.", [no_site]) == [no_site]


def test_group_rows_of_the_same_company():
    companies = [
        Company(company_id="C1", name="Acme", country="UK"),
        Company(company_id="C2", name="Acme Ltd", country="UK"),
        Company(company_id="C3", name="Initech", country="US"),
    ]
    groups = group_companies(companies, [ACME])
    assert [[c.company_id for c in g] for g in groups] == [["C1", "C2"], ["C3"]]


def test_customers_named_in_text_by_name_or_domain():
    assert customers_named("Globex completed its purchase of Acme last year.", [ACME]) == [ACME]
    assert customers_named("See https://www.acme.com/news for details.", [ACME]) == [ACME]
    assert customers_named("Acmeville council approved the plan.", [ACME]) == []  # whole words only
