"""Turns log events into the short updates the browser shows. The full detail stays in the log file."""

from typing import Any
from urllib.parse import urlsplit

Event = dict[str, Any]


def for_browser(event: Event) -> Event | None:
    """None for events a user does not need to see."""
    company = event["company"]
    match event:
        case {"event": "thinking"}:
            return {"type": "thinking", "company": company}
        case {"event": "end", "cost_usd": cost}:
            return {"type": "cost", "company": company, "cost_usd": cost}
        case {"event": "result"}:
            return {**event, "type": "result"}
        case {"event": "finished", "status": status}:
            return {"type": "finished", "status": status, "time": event["time"], "error": event.get("error")}
    if activity := describe(event):
        text, detail = activity
        return {"type": "activity", "company": company, "text": text, "detail": detail}
    return None


def describe(event: Event) -> tuple[str, str] | None:
    """What the agent is doing, in plain words, and on what."""
    match event:
        case {"event": "start", "step": "identity"}:
            return "Finding out who this company is", ""
        case {"event": "start", "step": "signals"}:
            return "Looking for events in the last 12 months", ""
        case {"event": "tool_call", "tool": "web_search", "args": {"query": query}}:
            return "Searching the web", query
        case {"event": "tool_call", "tool": "read_page", "args": {"url": url}}:
            return "Reading a page", short_url(url)
        case {"event": "tool_call", "tool": "record_entity", "args": args}:
            return "Identified the company", args.get("official_domain") or ""
        case {"event": "same_company", "name": name}:
            return "Researched together with", name
        case {"event": "tool_call", "tool": "record_evidence", "args": {"events": events}}:
            count = len(events)
            return f"Checking {count} finding{'' if count == 1 else 's'} against the pages", ""
        case {"event": "tool_result", "tool": "read_page", "output": output} if output.startswith("error"):
            return "Could not open that page", output[output.rfind("(") + 1 :].rstrip(")")
        case {"event": "claim_rejected", "reason": reason}:
            return "Rejected a finding", reason
        case {"event": "date_questioned", "url": url}:
            return "Double-checking a date", short_url(url)
        case {"event": "unsafe_claim_dropped"}:
            return "Blocked suspicious text", event["phrase"]
        case {"event": "stopped"}:
            return "Reached its limit", event["reason"]
        case {"event": "failed", "error": error}:
            return "This step failed", error
    return None


def short_url(url: str) -> str:
    """'https://www.example.com/news/2026/fine?id=1' -> 'example.com/news/2026/fine'."""
    parts = urlsplit(url)
    return parts.netloc.removeprefix("www.") + parts.path.rstrip("/")
