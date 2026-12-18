from typing import Literal

from pydantic import BaseModel, Field


class Account(BaseModel):
    tenant_id: str
    name: str
    plan: str
    region: str
    storage_used_gib: int
    storage_limit_gib: int


class Status(BaseModel):
    service_id: str
    region: str
    status: str
    incident_id: str | None
    description: str


class TicketDraft(BaseModel, extra="forbid", str_strip_whitespace=True):
    service_id: Literal["upload", "auth", "search"]
    subject: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=4000)
    priority: Literal["P1", "P2", "P3"]


class Ticket(TicketDraft, extra="ignore"):
    ticket_id: str
    user_id: str
    tenant_id: str
    status: str
