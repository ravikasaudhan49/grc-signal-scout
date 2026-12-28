"""Data shapes shared across the pipeline."""

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field


class Tier(StrEnum):
    HOT = "Hot"
    WARM = "Warm"
    COLD = "Cold"
    DISQUALIFIED = "Disqualified"
    NEEDS_REVIEW = "Needs review"


class CrmStatus(StrEnum):
    CUSTOMER = "Customer"
    CHURNED = "Churned"
    PROSPECT = "Prospect"


class SignalType(StrEnum):
    REGULATORY = "regulatory"
    HIRING = "hiring"
    MA = "ma"


class EventKind(StrEnum):
    """What happened. Code, not the agent, decides its area and whether it is strong (EVENT_KINDS)."""

    ENFORCEMENT = "enforcement"
    LICENCE_GRANTED = "licence_granted"
    INVESTIGATION = "investigation"
    SENIOR_COMPLIANCE_HIRE = "senior_compliance_hire"
    COMPLIANCE_HIRING = "compliance_hiring"
    ACQUISITION_COMPLETED = "acquisition_completed"
    DEAL_ANNOUNCED = "deal_announced"
    DIVESTITURE = "divestiture"


class ClaimKind(StrEnum):
    SIGNAL = "signal"  # verified, inside the 12-month window: can raise a tier
    CONTEXT = "context"  # verified, older than the window: citable, never raises a tier
    UNDATED = "undated"  # verified except the date: blocks Cold
    LINK = "link"  # verified rename / parent / subsidiary link
    CRM = "crm"  # a fact from the CRM export


class Relation(StrEnum):
    """How a CRM account relates to the company being researched."""

    SELF = "self"
    FORMER_NAME = "former_name"
    PARENT = "parent"
    SUBSIDIARY = "subsidiary"
    ACQUISITION = "acquisition"  # a verified completed acquisition between the company and the customer
    AGENT_CLAIM = "agent_claim"  # the agent says they are linked, nothing else confirms it yet
    NAME_ONLY = "name_only"  # same name, but the domain disagrees or is unknown


class Company(BaseModel):
    company_id: str
    name: str
    country: str


class CrmAccount(BaseModel):
    account_name: str
    domain: str
    status: CrmStatus
    employees: int
    last_activity_date: date
    notes: str
    quote: str  # the raw CSV row up to last_activity_date; never includes notes


class CrmMatch(BaseModel):
    account: CrmAccount
    relation: Relation


class Purpose(StrEnum):
    """Why a search was made. Code uses it to check that every signal area was searched."""

    IDENTITY = "identity"
    REGULATORY = "regulatory"
    HIRING = "hiring"
    MA = "ma"


class SearchResult(BaseModel):
    title: str
    url: str
    snippet: str


class Page(BaseModel):
    url: str
    text: str = ""
    published_date: str | None = None
    error: str | None = None


class CustomerLink(BaseModel):
    """Evidence that the company is linked to one of our customers (unverified until checked)."""

    customer: str = Field(description="Name of the customer, as given in a note_from_code")
    url: str = Field(description="URL of a page you read that states the link")
    quote: str = Field(description="Exact quote from that page stating the link, at least 8 words")
    event_date: date | None = Field(
        None, description="When the link happened (rename, acquisition); null if the page does not say"
    )


class Entity(BaseModel):
    """What the agent found out about a company's identity (unverified until checked)."""

    official_domain: str | None = Field(None, description="Official website domain, e.g. example.com")
    legal_names: list[str] = Field([], description="Current legal or registered names")
    former_names: list[str] = Field([], description="Names the company used before a rename")
    parent: str | None = Field(None, description="Parent company that owns it, if any")
    subsidiaries: list[str] = Field([], description="Notable companies it owns")
    ambiguous: bool = Field(False, description="True only if you still cannot tell which company is meant")
    customer_link: CustomerLink | None = Field(
        None, description="Only if the company is linked to one of our customers: the evidence for it"
    )


class Evidence(BaseModel):
    """One event the agent found on a page. A candidate until code verifies it."""

    url: str = Field(description="URL of the page you read with read_page")
    quote: str = Field(
        description="Exact quote from the page, at least 8 words, copied character for character"
    )
    event_date: date | None = Field(
        None, description="When the event happened (not the article date); null if unknown"
    )
    event_kind: EventKind
    summary: str = Field(description="One plain sentence saying what happened")


class Claim(BaseModel):
    company_id: str
    kind: ClaimKind
    claim: str
    event_date: date | None
    url: str
    quote: str
    event_kind: EventKind | None = None


class Link(BaseModel):
    """A verified link from the company to a customer account (rename, parent or subsidiary)."""

    match: CrmMatch
    claim: Claim


class Identity(BaseModel):
    """Who the company is, checked by code after the agent's identity step."""

    entity: Entity | None = None
    matches: list[CrmMatch] = []
    link: Link | None = None
