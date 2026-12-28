from datetime import date

from lead_agent.pipeline.tiering import EVENT_KINDS, decide_tier
from lead_agent.prompts import load_prompt
from lead_agent.schemas import (
    Claim,
    ClaimKind,
    CrmAccount,
    CrmMatch,
    Entity,
    EventKind,
    Identity,
    Link,
    Relation,
    Tier,
)


def account(status: str, name: str = "Acme Ltd") -> CrmAccount:
    return CrmAccount(
        account_name=name,
        domain="acme.com",
        status=status,
        employees=10,
        last_activity_date=date(2026, 9, 1),
        notes="",
        quote=f"{name},acme.com,{status},10,2026-09-01",
    )


def claim(
    kind: ClaimKind,
    event_kind: str = "enforcement",
    day: date | None = date(2026, 5, 1),
    site: str = "news.example",
):
    return Claim(
        company_id="C1",
        kind=kind,
        claim="Something happened.",
        event_date=day,
        url=f"https://{site}/{event_kind}",
        quote="eight words or more copied from the page here",
        event_kind=event_kind,
    )


ENTITY = Entity(official_domain="acme.com")


def identity(*matches: CrmMatch, **changes) -> Identity:
    return Identity(entity=ENTITY, matches=list(matches), **changes)


def tier(identity_: Identity, claims: list[Claim], open_issue: str | None = None) -> Tier:
    return decide_tier("C1", identity_, claims, open_issue).tier


SIGNAL, CONTEXT, UNDATED = ClaimKind.SIGNAL, ClaimKind.CONTEXT, ClaimKind.UNDATED


def test_customer_is_disqualified_whatever_the_signals():
    decision = decide_tier(
        "C1", identity(CrmMatch(account=account("Customer"), relation=Relation.SELF)), [claim(SIGNAL)], None
    )
    assert decision.tier == Tier.DISQUALIFIED
    assert [c.url for c in decision.claims] == ["crm:Acme Ltd"]


def test_verified_link_to_a_customer_disqualifies_and_cites_both():
    match = CrmMatch(account=account("Customer", "Globex Inc"), relation=Relation.PARENT)
    link = Link(match=match, claim=claim(ClaimKind.LINK, day=date(2019, 1, 1)))
    decision = decide_tier("C1", identity(match, link=link), [], None)
    assert decision.tier == Tier.DISQUALIFIED and len(decision.claims) == 2


def test_unverified_customer_link_or_unclear_identity_needs_review():
    match = CrmMatch(account=account("Customer", "Globex Inc"), relation=Relation.PARENT)
    assert tier(identity(match), [claim(SIGNAL)]) == Tier.NEEDS_REVIEW
    assert tier(Identity(), [claim(SIGNAL)]) == Tier.NEEDS_REVIEW
    assert tier(Identity(entity=Entity(ambiguous=True)), [claim(SIGNAL)]) == Tier.NEEDS_REVIEW


def test_strong_signal_needs_a_trusted_source_or_a_second_site_for_hot():
    assert tier(identity(), [claim(SIGNAL, "enforcement", site="www.gov.uk")]) == Tier.HOT  # bare gov.uk
    assert tier(identity(), [claim(SIGNAL, "enforcement", site="www.rbi.org.in")]) == Tier.HOT  # regulator
    assert tier(identity(), [claim(SIGNAL, "enforcement")]) == Tier.WARM  # one unknown page could be wrong
    assert tier(identity(), [claim(SIGNAL, "enforcement", site="www.acme.com")]) == Tier.HOT
    second_site = claim(SIGNAL, "enforcement", day=date(2026, 5, 3), site="other.example")
    assert tier(identity(), [claim(SIGNAL, "enforcement"), second_site]) == Tier.HOT
    assert (
        tier(identity(), [claim(SIGNAL, "enforcement", site="www.sec.gov")]) == Tier.HOT
    )  # government source
    assert (
        tier(identity(), [claim(SIGNAL, "enforcement", site="www.reuters.com")]) == Tier.HOT
    )  # trusted news
    assert (
        tier(identity(), [claim(SIGNAL, "enforcement", site="m.economictimes.com")]) == Tier.HOT
    )  # subdomain
    assert tier(identity(), [claim(SIGNAL, "enforcement", site="notreuters.com")]) == Tier.WARM
    much_later = claim(SIGNAL, "enforcement", day=date(2026, 8, 1), site="other.example")
    assert tier(identity(), [claim(SIGNAL, "enforcement"), much_later]) == Tier.WARM


def test_hot_warm_rules():
    assert tier(identity(), [claim(SIGNAL, "deal_announced"), claim(SIGNAL, "investigation")]) == Tier.HOT
    assert tier(identity(), [claim(SIGNAL, "deal_announced"), claim(SIGNAL, "divestiture")]) == Tier.WARM
    assert tier(identity(), [claim(SIGNAL, "compliance_hiring")]) == Tier.WARM


def test_old_or_undated_events_never_raise_a_tier():
    prospect = identity(CrmMatch(account=account("Prospect"), relation=Relation.SELF))
    assert tier(prospect, [claim(CONTEXT, day=date(2024, 1, 1))]) == Tier.COLD
    assert tier(prospect, [claim(UNDATED, day=None)]) == Tier.NEEDS_REVIEW


def test_cold_needs_complete_research_and_a_citation():
    prospect = identity(CrmMatch(account=account("Prospect"), relation=Relation.SELF))
    cold = decide_tier("C1", prospect, [claim(CONTEXT, day=date(2024, 1, 1))], None)
    assert cold.tier == Tier.COLD and {c.kind for c in cold.claims} == {ClaimKind.CRM, CONTEXT}
    assert tier(prospect, [], open_issue="not every signal area was searched") == Tier.NEEDS_REVIEW
    assert tier(identity(), []) == Tier.NEEDS_REVIEW  # nothing to cite


def test_churned_customer_is_a_prospect_with_a_win_back_note():
    churned = identity(CrmMatch(account=account("Churned"), relation=Relation.SELF))
    decision = decide_tier("C1", churned, [claim(SIGNAL, site="acme.com")], None)
    assert decision.tier == Tier.HOT
    assert "win-back" in decision.reason and "crm:Acme Ltd" in [c.url for c in decision.claims]


def test_every_event_kind_has_an_area_a_strength_and_a_meaning_in_the_prompt():
    prompt = load_prompt(
        "signals",
        name="",
        country="",
        domain="",
        former_names="",
        parent="",
        subsidiaries="",
        window_start="",
        run_date="",
        baseline_results="",
    )
    assert set(EVENT_KINDS) == set(EventKind)
    for kind in EventKind:
        assert f"- {kind}: " in prompt


def test_a_verified_acquisition_of_a_customer_disqualifies():
    from lead_agent.pipeline.runner import acquired_customer

    deal = claim(ClaimKind.CONTEXT, "acquisition_completed", day=date(2025, 5, 18))
    deal = deal.model_copy(
        update={"quote": "Acme Corp has completed its acquisition of Globex Holdings Inc today."}
    )
    globex = account("Customer", name="Globex Holdings Inc").model_copy(update={"domain": "globex.com"})
    link = acquired_customer([deal], [globex], "Acme")

    assert link.match.account.account_name == "Globex Holdings Inc"
    assert tier(identity(link=link), [claim(SIGNAL)]) == Tier.DISQUALIFIED
    assert acquired_customer([claim(SIGNAL, "deal_announced")], [globex], "Acme") is None
