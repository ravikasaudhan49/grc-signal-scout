"""What every part of a run shares, passed around as one object."""

from dataclasses import dataclass

from lead_agent.clients.fetcher import Fetcher
from lead_agent.clients.llm import LLMClient
from lead_agent.clients.search import SearchClient
from lead_agent.config import Settings
from lead_agent.schemas import CrmAccount, CrmStatus
from lead_agent.tracing import RunLog


@dataclass(frozen=True)
class Clients:
    llm: LLMClient
    search: SearchClient
    fetcher: Fetcher


@dataclass(frozen=True)
class RunContext:
    settings: Settings
    clients: Clients
    accounts: list[CrmAccount]
    log: RunLog

    @property
    def customers(self) -> list[CrmAccount]:
        return [account for account in self.accounts if account.status == CrmStatus.CUSTOMER]
