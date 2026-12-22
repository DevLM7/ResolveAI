from collections.abc import Sequence
from typing import Annotated, Any

import psycopg
from jsonschema import Draft202012Validator
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ContentBlock, Tool
from psycopg.rows import dict_row
from pydantic import BaseModel, StringConstraints

from app.config import Settings, database_params
from app.guardrails import input_refusal, normalize, redact_pii
from app.schemas import (
    Category,
    EmployeeDetails,
    EmployeeID,
    LeaveBalance,
    LeaveType,
    Ticket,
    TightText,
)

Subject = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=100)]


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
                """SELECT leave_type, entitlement, used, entitlement - used AS remaining
                   FROM leave_balances WHERE employee_id = %s
                   AND (%s::text IS NULL OR leave_type = %s) ORDER BY leave_type""",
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
            row = conn.execute(
                "SELECT employee_id, department, work_location FROM employees WHERE employee_id = %s",
                (employee_id,),
            ).fetchone()
    except psycopg.Error:
        raise ToolError("Employee details are temporarily unavailable.") from None
    return EmployeeResult(employee=EmployeeDetails.model_validate(row) if row else None)


@mcp.tool()
def create_ticket(category: Category, subject: Subject, description: TightText) -> Ticket:
    """Open an HR or IT support ticket for the active demo employee."""
    employee_id = Settings().employee_id
    subject, description = normalize(subject), normalize(description)
    if any(not value or input_refusal(value, employee_id) for value in (subject, description)):
        raise ToolError("Invalid ticket content.")
    try:
        with psycopg.connect(**database_params("mcp"), row_factory=dict_row) as conn:
            row = conn.execute(
                """INSERT INTO support_tickets (employee_id, category, subject, description)
                   VALUES (%s, %s, %s, %s) RETURNING ticket_id, category, status, created_at""",
                (employee_id, category, redact_pii(subject)[:100], redact_pii(description)[:2000]),
            ).fetchone()
            ticket = Ticket.model_validate(row)
    except psycopg.Error:
        raise ToolError("Ticket creation is temporarily unavailable.") from None
    return ticket


if __name__ == "__main__":
    mcp.run(transport="stdio")
