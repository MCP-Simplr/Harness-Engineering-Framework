"""Models for charging the signed-in customer through mcp-simplr."""
from enum import Enum

from pydantic import BaseModel


class ChargeStatus(str, Enum):
    PAID = "paid"
    NEEDS_FUNDS = "needs_funds"  # nothing was charged: show the user `message` and `link`
    NOT_CHARGED = "not_charged"  # nothing was charged, and there is no link to show
    UNCONFIRMED = "unconfirmed"  # the customer may have been charged: never start a new charge without asking them


class ChargeResult(BaseModel):
    """What a paid tool tells the AI client. `message` is always our own plain text, never mcp-simplr's body."""

    status: ChargeStatus
    message: str
    link: str | None = None  # mcp-simplr's page for the customer (info_url or topup_url), only with needs_funds
