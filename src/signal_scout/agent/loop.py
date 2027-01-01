"""The research agent: the LLM picks the next tool, code runs it, until the step's answer is recorded.

The two steps are separate conversations. Step 2 starts from a few lines on who the company is, written
by code, so nothing step 1 read is sent again.
"""

from signal_scout.agent.tools import IdentitySearch, IdentityTools, SignalSearch, SignalTools, Toolbox
from signal_scout.context import RunContext
from signal_scout.pipeline.normalise import entity_domain
from signal_scout.pipeline.tiering import STRONG_KINDS
from signal_scout.prompts import load_prompt
from signal_scout.schemas import Company, Entity, SignalType

# Run by code before each step, the same for every company, so the basics never depend on the agent.
# Renames, parents and subsidiaries are how a company links to a customer of ours.
IDENTITY_QUERIES = [
    "{name} formerly known as renamed",
    "{name} parent company subsidiaries acquisitions",
]
SIGNAL_QUERIES = {
    SignalType.REGULATORY: "{name} {country} regulator fine penalty enforcement action",
    SignalType.HIRING: "{name} appoints chief compliance officer head of risk",
    SignalType.MA: "{name} acquisition merger acquires",
}


async def identify(context: RunContext, company: Company, domain_hint: str, toolbox: IdentityTools) -> None:
    """Step 1. The result is `toolbox.entity`."""
    searches = [IdentitySearch(query=query.format(name=company.name)) for query in IDENTITY_QUERIES]
    prompt = load_prompt(
        "identity",
        name=company.name,
        country=company.country or "unknown",
        domain_hint=domain_hint,
        results=await toolbox.search_first(searches),
    )
    await run_step(context, prompt, toolbox, context.settings.thinking_identity)


async def find_signals(context: RunContext, company: Company, entity: Entity, toolbox: SignalTools) -> None:
    """Step 2. The result is `toolbox.claims`."""
    domain = entity_domain(entity)
    name = f"{company.name} ({domain})" if domain else company.name  # tells it from its namesakes
    searches = [
        SignalSearch(query=query.format(name=name, country=company.country), area=area)
        for area, query in SIGNAL_QUERIES.items()
    ]
    prompt = load_prompt(
        "signals",
        name=company.name,
        country=company.country or "unknown",
        domain=domain or "unknown",
        former_names=", ".join(entity.former_names) or "none",
        parent=entity.parent or "none",
        subsidiaries=", ".join(entity.subsidiaries) or "none",
        window_start=context.settings.window_start,
        run_date=context.settings.run_date,
        strong_kinds=", ".join(STRONG_KINDS),
        results=await toolbox.search_first(searches),
    )
    await run_step(context, prompt, toolbox, context.settings.thinking_signals)


async def run_step(context: RunContext, prompt: str, toolbox: Toolbox, thinking: str) -> None:
    """One conversation, from the prompt until the agent records its answer or hits a limit."""
    settings, log, trace = context.settings, context.log, toolbox.trace
    system = load_prompt("system", run_date=settings.run_date)
    chat = context.clients.llm.new_chat(system, toolbox.tools, thinking)

    text, results = prompt, []
    for turns_left in reversed(range(settings.max_turns_per_step)):
        log.write(trace.company_id, "thinking")
        reply = await chat.send(text, results)
        trace.add_reply(reply)
        if reply.text:
            log.write(trace.company_id, "agent_says", text=reply.text[:500])

        results = await toolbox.run(reply.tool_calls)
        if toolbox.done:
            return
        if trace.tokens >= settings.max_tokens:
            break
        text = ""
        if not results or turns_left == 1:  # it stopped calling tools, or must record its answer now
            text = load_prompt("continue", turns_left=turns_left, record_tool=toolbox.record_tool)
    log.write(trace.company_id, "stopped", reason="turn or token limit")
