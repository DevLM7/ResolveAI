from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

import psycopg
from jsonschema import Draft202012Validator
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ContentBlock, Tool
from psycopg.rows import dict_row
from pydantic import BaseModel

from app.config import Settings, database_params
from app.guardrails import input_refusal, normalize, redact_pii
from app.schemas import (
    Category,
    Asset,
    EmployeeDetails,
    EmployeeID,
    LeaveBalance,
    LeaveEntry,
    LeaveType,
    Priority,
    Subject,
    Ticket,
    TicketTopic,
    TightText,
    Workspace,
)

PROFILE = """SELECT employee_id, department, work_location, display_name, job_title, manager, joined_on
             FROM employees WHERE employee_id = %s"""
BALANCES = """SELECT leave_type, entitlement, used, entitlement - used AS remaining
              FROM leave_balances WHERE employee_id = %s"""
TICKET_FIELDS = "ticket_id, category, status, created_at, subject, priority, topic"

class HelpdeskMCP(FastMCP):
    async def list_tools(self) -> list[Tool]:
        tools = await super().list_tools()
        for tool in tools:
            tool.inputSchema = {**tool.inputSchema, "additionalProperties": False}
        return tools

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> Sequence[ContentBlock] | dict[str, Any]:
        tool = next((item for item in await self.list_tools() if item.name == name), None)
        if tool is None or not Draft202012Validator(tool.inputSchema).is_valid(arguments):
            raise ToolError("Invalid helpdesk tool or arguments.")
        return await super().call_tool(name, arguments)


mcp = HelpdeskMCP("ResolveAI helpdesk", log_level="WARNING")


class BalanceResult(BaseModel):
    balances: list[LeaveBalance]


class EmployeeResult(BaseModel):
    employee: EmployeeDetails | None


def authorize(employee_id: str) -> None:
    if employee_id != Settings().employee_id:
        raise ToolError("Access denied for this employee.")


@mcp.tool()
def get_leave_balance(employee_id: EmployeeID, leave_type: LeaveType | None = None) -> BalanceResult:
    """Read annual, casual, or sick leave for the active demo employee."""
    authorize(employee_id)
    try:
        with psycopg.connect(**database_params("mcp"), row_factory=dict_row) as conn:
            rows = conn.execute(
                BALANCES + " AND (%s::text IS NULL OR leave_type = %s) ORDER BY leave_type",
                (employee_id, leave_type, leave_type),
            ).fetchall()
    except psycopg.Error:
        raise ToolError("Leave balances are temporarily unavailable.") from None
    return BalanceResult(balances=[LeaveBalance.model_validate(row) for row in rows])


@mcp.tool()
def get_employee_details(employee_id: EmployeeID) -> EmployeeResult:
    """Read the active demo employee's department and work location."""
    authorize(employee_id)
    try:
        with psycopg.connect(**database_params("mcp"), row_factory=dict_row) as conn:
            row = conn.execute(PROFILE, (employee_id,)).fetchone()
    except psycopg.Error:
        raise ToolError("Employee details are temporarily unavailable.") from None
    return EmployeeResult(employee=EmployeeDetails.model_validate(row) if row else None)


@mcp.tool()
def get_workspace(employee_id: EmployeeID) -> Workspace:
    """Read the active demo employee's profile, leave history, assigned assets and support tickets."""
    authorize(employee_id)
    args = (employee_id,)
    try:
        with psycopg.connect(**database_params("mcp"), row_factory=dict_row) as conn:
            profile = conn.execute(PROFILE, args).fetchone()
            balances = conn.execute(BALANCES + " ORDER BY leave_type", args).fetchall()
            leave = conn.execute(
                """SELECT leave_type, start_on, days, status FROM leave_history
                   WHERE employee_id = %s ORDER BY start_on DESC""", args
            ).fetchall()
            assets = conn.execute(
                """SELECT asset_tag, name, device_type, assigned_on FROM employee_assets
                   WHERE employee_id = %s ORDER BY device_type, name""", args
            ).fetchall()
            tickets = conn.execute(
                f"""SELECT {TICKET_FIELDS} FROM support_tickets
                    WHERE employee_id = %s ORDER BY created_at DESC LIMIT 100""", args
            ).fetchall()
    except psycopg.Error:
        raise ToolError("Workspace records are temporarily unavailable.") from None
    return Workspace(
        employee=EmployeeDetails.model_validate(profile) if profile else None,
        balances=[LeaveBalance.model_validate(row) for row in balances],
        leave_history=[LeaveEntry.model_validate(row) for row in leave],
        assets=[Asset.model_validate(row) for row in assets],
        tickets=[Ticket.model_validate(row) for row in tickets],
    )


@mcp.tool()
def create_ticket(
    category: Category, subject: Subject, description: TightText,
    priority: Priority = "medium", topic: TicketTopic = "General", ticket_id: UUID | None = None,
) -> Ticket:
    """Open an HR or IT support ticket for the active demo employee."""
    employee_id = Settings().employee_id
    subject, description = normalize(subject), normalize(description)
    if any(not value or input_refusal(value, employee_id) for value in (subject, description)):
        raise ToolError("Invalid ticket content.")
    ticket_id = ticket_id or uuid4()
    if category == "HR":
        topic = "General"
    subject, description = redact_pii(subject)[:100], redact_pii(description)[:2000]
    try:
        with psycopg.connect(**database_params("mcp"), row_factory=dict_row) as conn:
            row = conn.execute(
                f"""INSERT INTO support_tickets (ticket_id, employee_id, category, subject, description, priority, topic)
                    VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (ticket_id) DO NOTHING
                    RETURNING {TICKET_FIELDS}""",
                (ticket_id, employee_id, category, subject, description, priority, topic),
            ).fetchone()
            if row is None:
                row = conn.execute(
                    f"""SELECT {TICKET_FIELDS} FROM support_tickets
                        WHERE ticket_id = %s AND employee_id = %s""", (ticket_id, employee_id)
                ).fetchone()
            if row is None:
                raise ToolError("Ticket creation is temporarily unavailable.")
            return Ticket.model_validate(row)
    except psycopg.Error:
        raise ToolError("Ticket creation is temporarily unavailable.") from None


if __name__ == "__main__":
    mcp.run(transport="stdio")
