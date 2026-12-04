"""SQLite storage for saved reports, watchlists and cached prices (ADR 0002).

The file holds users' emails and symbols, so it is created readable by its owner only.
"""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

# One script per schema version, applied in order. Never edit a released one: append.
_MIGRATIONS = (
    """
CREATE TABLE reports (
    id           TEXT PRIMARY KEY,
    kind         TEXT NOT NULL CHECK (kind IN ('weekly', 'ticker')),
    owner        TEXT NOT NULL,
    symbol       TEXT,
    as_of        TEXT,
    created_at   TEXT NOT NULL,
    completed_at TEXT NOT NULL,
    markdown     TEXT NOT NULL,
    orders       TEXT
);
CREATE INDEX reports_completed ON reports (completed_at DESC);
""",
    """
CREATE TABLE watchlist (
    owner    TEXT NOT NULL,
    symbol   TEXT NOT NULL,
    added_at TEXT NOT NULL,
    PRIMARY KEY (owner, symbol)
);
""",
    # Weekly reports saved before settings existed were all default runs.
    """
ALTER TABLE reports ADD COLUMN shortlist INTEGER;
ALTER TABLE reports ADD COLUMN team INTEGER;
UPDATE reports SET shortlist = 10, team = 0 WHERE kind = 'weekly';
""",
    """
CREATE TABLE price_series (
    symbol     TEXT PRIMARY KEY,
    start      TEXT NOT NULL,
    end        TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    closes     TEXT NOT NULL
);
""",
    "ALTER TABLE reports ADD COLUMN record TEXT;",
)
SCHEMA_VERSION = len(_MIGRATIONS)
_VISIBLE = "(kind = 'weekly' OR owner = ?)"


class StoreError(Exception):
    """The database cannot be used."""


@dataclass(frozen=True)
class SavedReport:
    id: str
    kind: str
    owner: str
    symbol: str | None
    as_of: date | None
    created_at: datetime
    completed_at: datetime
    markdown: str
    # None when the agent sent no usable order data; [] when the run made no orders.
    orders: list[dict[str, Any]] | None
    # Weekly settings; None for ticker reports.
    shortlist: int | None = None
    team: bool | None = None
    # The validated report-data record; None for reports without a usable one.
    record: dict[str, Any] | None = None


@dataclass(frozen=True)
class PriceSeries:
    """Daily closes fetched together for one symbol over start..end."""

    symbol: str
    start: date
    end: date
    fetched_at: datetime
    closes: dict[date, float]


class ReportStore:
    """One short-lived connection per operation, so any thread may call it."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._ready = False

    def open(self) -> None:
        """Create or check the schema. Safe to call again."""
        if self._ready:
            return
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.close(os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600))
        with closing(sqlite3.connect(self.path)) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise StoreError(
                    f"Database schema {version} is newer than this version supports"
                )
            for number, script in enumerate(_MIGRATIONS[version:], start=version + 1):
                db.executescript(f"BEGIN;{script}PRAGMA user_version = {number};COMMIT;")
        self._ready = True

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        self.open()
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            with db:
                yield db

    def save(self, report: SavedReport) -> None:
        """Insert once; saving the same id again changes nothing."""
        with self._db() as db:
            db.execute(
                "INSERT OR IGNORE INTO reports (id, kind, owner, symbol, as_of, created_at,"
                " completed_at, markdown, orders, shortlist, team, record)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    report.id,
                    report.kind,
                    report.owner,
                    report.symbol,
                    report.as_of.isoformat() if report.as_of else None,
                    report.created_at.isoformat(),
                    report.completed_at.isoformat(),
                    report.markdown,
                    None if report.orders is None else json.dumps(report.orders),
                    report.shortlist,
                    report.team,
                    None if report.record is None else json.dumps(report.record),
                ),
            )

    def list_visible(self, user: str) -> list[SavedReport]:
        """Weekly reports and the user's own ticker reports, newest first."""
        with self._db() as db:
            rows = db.execute(
                f"SELECT * FROM reports WHERE {_VISIBLE} ORDER BY completed_at DESC, id",
                (user,),
            ).fetchall()
        return [_report(row) for row in rows]

    def get_visible(self, report_id: str, user: str) -> SavedReport | None:
        with self._db() as db:
            row = db.execute(
                f"SELECT * FROM reports WHERE id = ? AND {_VISIBLE}", (report_id, user)
            ).fetchone()
        return None if row is None else _report(row)

    def find_weekly(self, week: date, shortlist: int, team: bool) -> SavedReport | None:
        """The first saved weekly report for the week and settings."""
        with self._db() as db:
            row = db.execute(
                "SELECT * FROM reports WHERE kind = 'weekly' AND as_of = ? AND shortlist = ?"
                " AND team = ? ORDER BY completed_at, id LIMIT 1",
                (week.isoformat(), shortlist, team),
            ).fetchone()
        return None if row is None else _report(row)

    def previous_weekly(self, week: date, shortlist: int, team: bool) -> SavedReport | None:
        """The first saved report of the latest week before this one with the same settings."""
        with self._db() as db:
            row = db.execute(
                "SELECT * FROM reports WHERE kind = 'weekly' AND as_of < ? AND shortlist = ?"
                " AND team = ? ORDER BY as_of DESC, completed_at, id LIMIT 1",
                (week.isoformat(), shortlist, team),
            ).fetchone()
        return None if row is None else _report(row)

    def delete_own_ticker(self, report_id: str, user: str) -> None:
        with self._db() as db:
            db.execute(
                "DELETE FROM reports WHERE id = ? AND kind = 'ticker' AND owner = ?",
                (report_id, user),
            )

    def watchlist(self, owner: str) -> list[tuple[str, SavedReport | None]]:
        """The owner's symbols in the order added, each with their latest ticker report."""
        with self._db() as db:
            symbols = db.execute(
                "SELECT symbol FROM watchlist WHERE owner = ? ORDER BY added_at, symbol", (owner,)
            ).fetchall()
            found = []
            for (symbol,) in symbols:
                row = db.execute(
                    "SELECT * FROM reports WHERE kind = 'ticker' AND owner = ? AND symbol = ?"
                    " ORDER BY completed_at DESC LIMIT 1",
                    (owner, symbol),
                ).fetchone()
                found.append((str(symbol), None if row is None else _report(row)))
        return found

    def watch(self, owner: str, symbol: str, added_at: datetime, limit: int) -> bool:
        """Add a symbol. False if the list is full and does not already hold it."""
        with self._db() as db:
            # One statement, so concurrent requests cannot pass the limit together.
            db.execute(
                "INSERT OR IGNORE INTO watchlist SELECT ?, ?, ?"
                " WHERE (SELECT COUNT(*) FROM watchlist WHERE owner = ?) < ?",
                (owner, symbol, added_at.isoformat(), owner, limit),
            )
            held = db.execute(
                "SELECT 1 FROM watchlist WHERE owner = ? AND symbol = ?", (owner, symbol)
            ).fetchone()
        return held is not None

    def unwatch(self, owner: str, symbol: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM watchlist WHERE owner = ? AND symbol = ?", (owner, symbol))

    def price_series(self, symbol: str) -> PriceSeries | None:
        with self._db() as db:
            row = db.execute("SELECT * FROM price_series WHERE symbol = ?", (symbol,)).fetchone()
        if row is None:
            return None
        return PriceSeries(
            symbol=row["symbol"],
            start=date.fromisoformat(row["start"]),
            end=date.fromisoformat(row["end"]),
            fetched_at=datetime.fromisoformat(row["fetched_at"]),
            closes={date.fromisoformat(d): c for d, c in json.loads(row["closes"]).items()},
        )

    def save_price_series(self, series: PriceSeries) -> None:
        """Replaces the symbol's whole series: closes from different fetches are never mixed."""
        closes = {d.isoformat(): c for d, c in series.closes.items()}
        with self._db() as db:
            db.execute(
                "INSERT OR REPLACE INTO price_series VALUES (?, ?, ?, ?, ?)",
                (
                    series.symbol,
                    series.start.isoformat(),
                    series.end.isoformat(),
                    series.fetched_at.isoformat(),
                    json.dumps(closes),
                ),
            )


def _report(row: sqlite3.Row) -> SavedReport:
    return SavedReport(
        id=row["id"],
        kind=row["kind"],
        owner=row["owner"],
        symbol=row["symbol"],
        as_of=date.fromisoformat(row["as_of"]) if row["as_of"] else None,
        created_at=datetime.fromisoformat(row["created_at"]),
        completed_at=datetime.fromisoformat(row["completed_at"]),
        markdown=row["markdown"],
        orders=None if row["orders"] is None else json.loads(row["orders"]),
        shortlist=row["shortlist"],
        team=None if row["team"] is None else bool(row["team"]),
        record=None if row["record"] is None else json.loads(row["record"]),
    )
