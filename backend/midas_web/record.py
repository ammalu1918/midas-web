"""The agent's ``report-data`` record: what is accepted from it, and the shape kept.

The record is untrusted. Anything outside these types and limits makes the whole record unusable,
and the report is then kept without it: a partial list of names would mislead.
"""

import json
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

MAX_NAMES = 50
MAX_CITATIONS = 100
MAX_RECORD_CHARS = 1_000_000


Short = Annotated[str, Field(max_length=200)]
Long = Annotated[str, Field(max_length=20_000)]
Ticker = Annotated[str, Field(pattern=r"^[A-Za-z0-9.\-]{1,12}$")]
Number = Annotated[float, Field(ge=-1e15, le=1e15)]
Price = Annotated[float, Field(ge=0, le=1e12)]


class _Strict(BaseModel):
    # Fields added by a newer agent are ignored and not kept.
    model_config = ConfigDict(strict=True, allow_inf_nan=False, extra="ignore")


class News(_Strict):
    status: Literal["used", "none", "not_used", "unknown"]
    count: int = Field(default=0, ge=0, le=100_000)
    latest: date | None = None


class Data(_Strict):
    news: News
    prices_latest: date | None = None
    financials_latest: date | None = None


class Citation(_Strict):
    source_id: Short
    metric: Short
    value: Number | None
    period_date: date | None
    available_at: date


class Name(_Strict):
    ticker: Ticker
    status: Literal["researched", "skipped"]
    skip_reason: Long | None = None
    action: Literal["Buy", "Hold", "Sell"] | None = None
    score: Number | None = None
    weight: float = Field(default=0.0, ge=0, le=1)
    price: Price | None = None
    price_date: date | None = None
    stop_loss: Price | None = None
    target: Price | None = None
    reason: Long | None = None
    bull_case: Long | None = None
    bear_case: Long | None = None
    citations: list[Citation] = Field(default_factory=list, max_length=MAX_CITATIONS)
    data: Data


class Record(_Strict):
    version: Literal[1]
    as_of: date
    team: bool
    shortlist: int | None = Field(ge=1, le=100)
    names: list[Name] = Field(max_length=MAX_NAMES)


def parse_record(raw: Any) -> dict[str, Any] | None:
    """The record as plain JSON data, or None if it cannot be used."""
    try:
        # Validated as JSON text, where strict mode still reads dates from strings.
        text = json.dumps(raw, ensure_ascii=False)
        # A lone surrogate is valid in JSON but cannot be stored or sent on.
        text = text.encode("utf-8", "replace").decode("utf-8")
        if len(text) > MAX_RECORD_CHARS:
            return None
        record = Record.model_validate_json(text)
        return record.model_dump(mode="json")
    except (ValidationError, ValueError, TypeError, RecursionError):
        return None
