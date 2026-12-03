"""SQLite storage for saved reports (ADR 0002).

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

SCHEMA_VERSION = 1
_SCHEMA = """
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
"""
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
            if version == 0:
                db.executescript(
                    f"BEGIN;{_SCHEMA}PRAGMA user_version = {SCHEMA_VERSION};COMMIT;"
                )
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
                "INSERT OR IGNORE INTO reports VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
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

    def delete_own_ticker(self, report_id: str, user: str) -> None:
        with self._db() as db:
            db.execute(
                "DELETE FROM reports WHERE id = ? AND kind = 'ticker' AND owner = ?",
                (report_id, user),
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
    )
