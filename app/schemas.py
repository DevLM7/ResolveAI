from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.config import EMPLOYEE_ID_PATTERN

EmployeeID = Annotated[str, StringConstraints(strict=True, pattern=f"^{EMPLOYEE_ID_PATTERN}$")]
LeaveType = Literal["annual", "sick", "casual"]
Category = Literal["HR", "IT"]
Priority = Literal["low", "medium", "high"]
TicketTopic = Literal["General", "Hardware", "Network", "Software", "Accounts"]
Subject = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=100)]
TightText = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=2000)
]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: TightText


class Citation(BaseModel):
    chunk_id: str
    title: str
    section: str
    source: str


class LeaveBalance(BaseModel):
    leave_type: LeaveType
    entitlement: float
    used: float
    remaining: float


class EmployeeDetails(BaseModel):
    employee_id: EmployeeID
    department: str
    work_location: str
    display_name: str | None = None
    job_title: str | None = None
    manager: str | None = None
    joined_on: date | None = None


class Asset(BaseModel):
    asset_tag: str
    name: str
    device_type: str
    assigned_on: date


class LeaveEntry(BaseModel):
    leave_type: LeaveType
    start_on: date
    days: float
    status: Literal["approved", "pending", "declined"]


class TicketDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: UUID
    category: Category
    subject: Subject
    description: TightText
    priority: Priority = "medium"
    topic: TicketTopic = "General"


class Ticket(BaseModel):
    ticket_id: UUID
    category: Category
    status: Literal["open", "in_progress", "closed"]
    created_at: datetime
    subject: str | None = None
    priority: Priority = "medium"
    topic: TicketTopic = "General"


class Workspace(BaseModel):
    employee: EmployeeDetails | None
    balances: list[LeaveBalance]
    leave_history: list[LeaveEntry]
    assets: list[Asset]
    tickets: list[Ticket]


class ChatResponse(BaseModel):
    answer: str
    category: Literal["policy", "employee", "ticket", "ticket_draft", "clarification", "refusal", "insufficient", "error"]
    citations: list[Citation] = []
    leave_balances: list[LeaveBalance] = []
    ticket: Ticket | None = None
    ticket_draft: TicketDraft | None = None
    offer_ticket: TicketDraft | None = None
    assets: list[Asset] = []
