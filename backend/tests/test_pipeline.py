"""Whole runs, offline: which companies are researched, merged and disqualified."""

import pytest
from fakes import ACME_TEXT, ACME_URL, account, call, event, run_context

from app.pipeline.runner import Pipeline
from app.schemas import Company, Tier

ACME = Company(company_id="C1", name="Acme", country="UK")
ACME_TWIN = Company(company_id="C2", name="Acme Payments", country="UK")
IDENTIFIED = [[call("record_entity", official_domain="acme.com")]]
FINED = [[call("read_page", url=ACME_URL)], [call("record_evidence", events=[event()])]]


async def run(context, *groups):
    return await Pipeline(context).run([list(group) for group in groups])


async def test_an_existing_customer_is_not_researched_further(tmp_path):
    context = run_context(tmp_path, IDENTIFIED, accounts=[account("Acme Ltd", "acme.com")])
    [result] = await run(context, [ACME])

    assert result.tier == Tier.DISQUALIFIED
    assert len(context.clients.llm.chats) == 1 and result.searches == 2


async def test_rows_with_the_same_website_are_merged_and_researched_once(tmp_path):
    context = run_context(tmp_path, IDENTIFIED, IDENTIFIED, FINED)
    [result] = await run(context, [ACME], [ACME_TWIN])

    assert result.company_ids == ["C1", "C2"]
    assert '"company": "C2", "event": "same_company", "name": "Acme"' in context.log.path.read_text()
    assert len(context.clients.llm.chats) == 3  # two identities, one signals step
    assert result.tier == Tier.WARM  # one less-known source
    assert result.searches == 2 + 2 + 3


async def test_a_company_never_uses_more_than_ten_searches(tmp_path):
    def many(**area):
        return [call("web_search", query=f"Acme {n}", **area) for n in range(20)]

    identity = [many(), *IDENTIFIED]
    signals = [many(area="ma"), [call("record_evidence", events=[])]]
    [one_row] = await run(run_context(tmp_path, identity, signals), [ACME])
    [two_rows] = await run(run_context(tmp_path, identity, identity, signals), [ACME], [ACME_TWIN])
    assert one_row.searches == two_rows.searches == 10


async def test_a_verified_link_to_a_customer_disqualifies(tmp_path):
    text = ACME_TEXT + "In 2019 Globex Inc completed its purchase of the whole of Acme Ltd."
    link = {"customer": "Globex Inc", "url": ACME_URL, "quote": text[-67:]}
    script = [
        [call("read_page", url=ACME_URL)],
        [call("record_entity", official_domain="acme.com", parent="Globex", customer_link=link)],
    ]
    globex = account("Globex Inc", "globex.com")
    context = run_context(tmp_path, script, accounts=[globex], pages={ACME_URL: text})
    [result] = await run(context, [ACME])

    assert result.tier == Tier.DISQUALIFIED
    assert [claim.url for claim in result.claims] == ["crm:Globex Inc", ACME_URL]


async def test_buying_a_customer_disqualifies_even_if_found_as_an_event(tmp_path):
    text = ACME_TEXT + "Acme Ltd has completed its acquisition of Globex Inc for two billion pounds."
    deal = event(quote=text[-76:], event_kind="acquisition_completed")
    signals = [[call("read_page", url=ACME_URL)], [call("record_evidence", events=[deal])]]
    globex = account("Globex Inc", "globex.com")
    context = run_context(tmp_path, IDENTIFIED, signals, accounts=[globex], pages={ACME_URL: text})
    [result] = await run(context, [ACME])
    assert result.tier == Tier.DISQUALIFIED and "acquisition" in result.reason


async def test_a_failed_step_is_reported_and_never_cold(tmp_path):
    context = run_context(tmp_path, IDENTIFIED, accounts=[account("Acme Ltd", "acme.com", "Prospect")])
    new_chat = context.clients.llm.new_chat

    def fails_in_step_2(*args):
        if context.clients.llm.chats:
            raise RuntimeError("model is down")
        return new_chat(*args)

    context.clients.llm.new_chat = fails_in_step_2
    [result] = await run(context, [ACME])
    assert result.tier == Tier.NEEDS_REVIEW


async def test_a_bug_in_one_company_stops_the_whole_run(tmp_path):
    context = run_context(tmp_path, IDENTIFIED, IDENTIFIED)
    pipeline = Pipeline(context)
    pipeline.conclude = lambda *_: 1 / 0
    with pytest.raises(ExceptionGroup):
        await pipeline.run([[ACME]])
