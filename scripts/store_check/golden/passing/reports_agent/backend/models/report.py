"""What write_report returns."""
from pydantic import BaseModel, Field


class Report(BaseModel):
    """A finished report."""

    title: str = Field(description="The report's title.")
    body: str = Field(description="The finished report, in Markdown.")
