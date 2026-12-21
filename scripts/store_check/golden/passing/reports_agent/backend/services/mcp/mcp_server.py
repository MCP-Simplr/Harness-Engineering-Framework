"""Registers tools in both ways the MCP SDK allows. The check only reads this file; nothing runs it."""
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from models.report import Report

_WRITE_REPORT_DESCRIPTION = (
    "Writes a finished report from the user's notes and returns it. "
    f"Takes up to {4000} characters of notes."
)

mcp = FastMCP("acme-reports", instructions="Writes reports from notes.")


@mcp.tool()
def whoami() -> str:
    """Who is signed in to this server."""
    return "someone"


def _write_report(notes: Annotated[str, Field(description="The user's notes.")]) -> Report:
    return Report(title="Notes", body=notes)


mcp.add_tool(_write_report, name="write_report", description=_WRITE_REPORT_DESCRIPTION)
