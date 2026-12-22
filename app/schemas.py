from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.config import EMPLOYEE_ID_PATTERN

EmployeeID = Annotated[str, StringConstraints(strict=True, pattern=f"^{EMPLOYEE_ID_PATTERN}$")]
LeaveType = Literal["annual", "sick", "casual"]
Category = Literal["HR", "IT"]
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


class Ticket(BaseModel):
    ticket_id: UUID
    category: Category
    status: Literal["open", "closed"]
    created_at: datetime


class ChatResponse(BaseModel):
    answer: str
    category: Literal["policy", "employee", "ticket", "clarification", "refusal", "insufficient", "error"]
    citations: list[Citation] = []
    leave_balances: list[LeaveBalance] = []
    ticket: Ticket | None = None
