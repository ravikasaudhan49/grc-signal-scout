"""Data shapes shared across the pipeline. Field descriptions are also what the agent sees in its tools."""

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
    LINK = "link"  # verified link to a customer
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
    name: str
    domain: str
    status: CrmStatus
    last_activity: str = ""  # as written in the CRM; only shown, never used to decide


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
    """The agent's evidence that the company is linked to one of our customers."""

    customer: str = Field(description="The customer, as named in the note_from_code")
    url: str = Field(description="A page you read that states the link")
    quote: str = Field(description="Exact sentence from that page stating the link, 8+ words")
    event_date: date | None = Field(None, description="When the rename or acquisition happened, if stated")


class Entity(BaseModel):
    """Who the company is, according to the agent."""

    official_domain: str | None = Field(None, description="Official website domain, e.g. example.com")
    legal_names: list[str] = Field([], description="Current legal or registered names")
    former_names: list[str] = Field([], description="Names used before a rename")
    parent: str | None = Field(None, description="Company that owns it")
    subsidiaries: list[str] = Field([], description="Notable companies it owns")
    ambiguous: bool = Field(False, description="True only if you cannot tell which company is meant")
    customer_link: CustomerLink | None = Field(None, description="Only if it is linked to a customer of ours")


class Evidence(BaseModel):
    """One event the agent found on a page. A candidate until code verifies it."""

    url: str = Field(description="The page you read")
    quote: str = Field(description="Exact sentence from that page stating the event, 8+ words")
    event_date: date | None = Field(None, description="When it happened; null if the page does not say")
    event_kind: EventKind
    summary: str = Field(description="One plain sentence: what happened")


class Claim(BaseModel):
    """A fact that passed every check and may be cited in the results."""

    company_id: str
    kind: ClaimKind
    claim: str
    event_date: date | None
    url: str
    quote: str
    event_kind: EventKind | None = None


class CrmMatch(BaseModel):
    """A CRM account related to the company. An indirect relation needs proof from a web page."""

    account: CrmAccount
    relation: Relation
    proof: Claim | None = None

    @property
    def is_certain(self) -> bool:
        return self.relation == Relation.SELF or self.proof is not None


class Result(BaseModel):
    """What we conclude about one company, and what it took. This is what the user sees."""

    company_ids: list[str]  # several when input rows turned out to be one company
    website: str | None
    tier: Tier
    reason: str
    claims: list[Claim]
    searches: int
    pages_read: int
    cost_usd: float
    seconds: float


class Identity(BaseModel):
    """Who the company is, checked by code after the agent's identity step."""

    entity: Entity | None = None
    matches: list[CrmMatch] = []
