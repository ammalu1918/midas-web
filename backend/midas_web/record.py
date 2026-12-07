"""The agent's ``report-data`` record: what is accepted from it, and the shape kept.

The record is untrusted. Anything outside these types and limits makes the whole record unusable,
and the report is then kept without it: a partial list of names would mislead.
"""

import json
import logging
import re
from datetime import date
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
)

log = logging.getLogger(__name__)

TICKER = re.compile(r"[A-Za-z0-9.\-]{1,12}")
MAX_NAMES = 50
MAX_CITATIONS = 100
MAX_HEADLINES = 200
# Screen names the sector cap passed over: at most the index.
MAX_EXCLUDED = 600
# Room for the most names a weekly run can have, each listing many unconfirmed headlines.
MAX_RECORD_CHARS = 4_000_000


Short = Annotated[str, Field(max_length=500)]
Long = Annotated[str, Field(max_length=20_000)]
Ticker = Annotated[str, Field(pattern=f"^{TICKER.pattern}$")]
Number = Annotated[float, Field(ge=-1e15, le=1e15)]
Price = Annotated[float, Field(ge=0, le=1e12)]
Rank = Annotated[int, Field(ge=1, le=100_000)]


class _Strict(BaseModel):
    # Fields added by a newer agent are ignored and not kept.
    model_config = ConfigDict(strict=True, allow_inf_nan=False, extra="ignore")


def _web_link(url: str) -> str:
    """The link if it is a plain http or https one, else nothing: the headline is still shown."""
    if any(c.isspace() or not c.isprintable() for c in url):
        return ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    return url if parts.scheme in ("http", "https") and parts.netloc else ""


class Headline(_Strict):
    """One the agent withheld from its models: a serious claim without a second publisher."""

    title: Annotated[str, Field(max_length=2000)]
    publisher: Short = ""
    url: Annotated[str, Field(max_length=4000), AfterValidator(_web_link)] = ""
    available_at: date
    claims: list[Short] = Field(default_factory=list, max_length=20)


class News(_Strict):
    status: Literal["used", "none", "not_used", "unknown"]
    count: int = Field(default=0, ge=0, le=100_000)
    latest: date | None = None
    unconfirmed: list[Headline] = Field(default_factory=list, max_length=MAX_HEADLINES)
    unconfirmed_omitted: int = Field(default=0, ge=0, le=1_000_000)
    # Why no headlines were used; absent from agents older than this field.
    reason: Literal["disabled", "no_items", "fetch_failure"] | None = None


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


Mode = Literal["balanced", "momentum", "long_term_value"]


class Plan(_Strict):
    """The agent's rules-based plan for a Buy of a rule-based mode."""

    buy_date: date
    review_date: date
    stop: Price | None  # None: earnings-yield screen plans have no price stop
    exit_reasons: list[Short] = Field(max_length=10)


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
    # Absent from agents and reports older than these fields.
    screen_rank: Rank | None = None
    sector: Short | None = None
    stop_distance: Number | None = None
    low_evidence: Short | None = None
    plan: Plan | None = None
    # The thesis score is the median of these runs; absent from agents older than repeated runs.
    scores: list[Number] = Field(default_factory=list, max_length=20)
    spread: Number | None = None
    near_threshold: bool = False
    unstable: bool = False


class Excluded(_Strict):
    """A screened name that was not researched."""

    ticker: Ticker
    sector: Short
    screen_rank: Rank
    reason: Short


Count = Annotated[int, Field(ge=0, le=10**12)]


class Usage(_Strict):
    """What the agent's run asked of the model."""

    model: Short
    calls: Count
    input_tokens: Count
    cache_write_tokens: Count
    cache_read_tokens: Count
    output_tokens: Count
    cost_usd: Annotated[float, Field(ge=0, le=1e9)] | None  # list-price estimate


class Record(_Strict):
    version: Literal[1]
    as_of: date
    team: bool
    shortlist: int | None = Field(ge=1, le=100)
    names: list[Name] = Field(max_length=MAX_NAMES)
    excluded: list[Excluded] = Field(default_factory=list, max_length=MAX_EXCLUDED)
    mode: Mode = "balanced"
    validated: bool | None = None  # False: the mode has no passing backtest
    usage: Usage | None = None  # absent from agents and reports that do not count
    unsupported: list[Ticker] = Field(default_factory=list, max_length=MAX_EXCLUDED)

    @field_validator("names")
    @classmethod
    def _each_name_once(cls, names: list[Name]) -> list[Name]:
        if len({n.ticker.upper() for n in names}) != len(names):
            raise ValueError("a ticker is listed twice")
        return names


def parse_record(raw: Any) -> dict[str, Any] | None:
    """The record as plain JSON data, or None if it cannot be used."""
    try:
        # Validated as JSON text, where strict mode still reads dates from strings.
        text = json.dumps(raw, ensure_ascii=False)
        # A lone surrogate is valid in JSON but cannot be stored or sent on.
        text = text.encode("utf-8", "replace").decode("utf-8")
        if len(text) > MAX_RECORD_CHARS:
            log.warning("Unusable report-data record: %d characters", len(text))
            return None
        record = Record.model_validate_json(text)
        return record.model_dump(mode="json")
    except ValidationError as err:
        # Where and what kind only: the values are the agent's and may be large.
        found = [(".".join(map(str, e["loc"])), e["type"]) for e in err.errors()[:5]]
        log.warning("Unusable report-data record: %s", found)
        return None
    except (ValueError, TypeError, RecursionError) as err:
        log.warning("Unusable report-data record: %s", type(err).__name__)
        return None
