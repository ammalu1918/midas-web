"""Copy the old SQLite database into PostgreSQL, once: ``python -m midas_web.import_sqlite FILE``.

Reads MIDAS_WEB_DATABASE_URL, and takes the allow list from MIDAS_WEB_ALLOWED_EMAILS. The SQLite
file is opened read-only. Everything is copied in one transaction, and only into empty tables.
This is the only code that still reads SQLite.
"""

import argparse
import json
import os
import sqlite3
import sys
from collections.abc import Mapping, Sequence
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from typing import Any

import psycopg

from midas_web.store import (
    PriceSeries,
    ReportStore,
    SavedReport,
    StoreError,
    insert_price_series,
    insert_report,
    normalise_email,
)

_NEWEST_SQLITE = 5  # the last schema the SQLite store had
_TABLES = ("reports", "watchlist", "price_series")


class ImportRefused(Exception):
    """Nothing was copied."""


def _report(row: dict[str, Any], version: int) -> SavedReport:
    shortlist, team = row.get("shortlist"), row.get("team")
    if version < 3 and row["kind"] == "weekly":  # all runs were default ones before settings
        shortlist, team = 10, 0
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
        shortlist=shortlist,
        team=None if team is None else bool(team),
        record=None if row.get("record") is None else json.loads(row["record"]),
    )


def _read(source: Path) -> tuple[int, dict[str, list[dict[str, Any]]]]:
    if not source.is_file():
        raise ImportRefused(f"no such file: {source}")
    uri = source.resolve().as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            version = int(db.execute("PRAGMA user_version").fetchone()[0])
            if not 1 <= version <= _NEWEST_SQLITE:
                raise ImportRefused(f"not a midas-web database (schema {version})")
            present = {r[0] for r in db.execute("SELECT name FROM sqlite_master")}
            return version, {
                t: [dict(r) for r in db.execute(f"SELECT * FROM {t}")] if t in present else []
                for t in _TABLES
            }
    except sqlite3.Error as exc:
        raise ImportRefused(f"the SQLite file cannot be read: {exc}") from exc


def copy(source: Path, url: str, emails: Sequence[str]) -> dict[str, int]:
    """Copy everything, or raise and leave PostgreSQL as it was."""
    version, tables = _read(source)
    store = ReportStore(url)
    store.open()  # creates the tables
    store.close()
    with psycopg.connect(url) as db:  # one transaction
        db.execute("LOCK TABLE reports, watchlist, price_series IN EXCLUSIVE MODE")
        for table in _TABLES:
            if db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is not None:
                raise ImportRefused(f"the target already holds data ({table})")
        for row in tables["reports"]:
            insert_report(db, _report(row, version))
        for row in tables["watchlist"]:
            db.execute(
                "INSERT INTO watchlist (owner, symbol, added_at) VALUES (%s, %s, %s)",
                (row["owner"], row["symbol"], datetime.fromisoformat(row["added_at"])),
            )
        for row in tables["price_series"]:
            closes = json.loads(row["closes"])
            insert_price_series(db, PriceSeries(
                symbol=row["symbol"],
                start=date.fromisoformat(row["start"]),
                end=date.fromisoformat(row["end"]),
                fetched_at=datetime.fromisoformat(row["fetched_at"]),
                closes={date.fromisoformat(d): c for d, c in closes.items()},
            ))
        added = 0
        for email in dict.fromkeys(normalise_email(e) for e in emails if e.strip()):
            added += db.execute(
                "INSERT INTO allowed_users (email) VALUES (%s) ON CONFLICT DO NOTHING", (email,)
            ).rowcount
    return {**{t: len(rows) for t, rows in tables.items()}, "allowed users added": added}


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(prog="python -m midas_web.import_sqlite", description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args(argv)
    url = env.get("MIDAS_WEB_DATABASE_URL", "").strip()
    if not url:
        print("MIDAS_WEB_DATABASE_URL is not set", file=sys.stderr)
        return 2
    emails = env.get("MIDAS_WEB_ALLOWED_EMAILS", "").split(",")
    try:
        counts = copy(args.file, url, emails)
    except (ImportRefused, StoreError) as exc:
        print(f"nothing copied: {exc}", file=sys.stderr)
        return 1
    except psycopg.Error as exc:  # its message could quote the connection string
        print(f"nothing copied: database error ({type(exc).__name__})", file=sys.stderr)
        return 1
    for name, n in counts.items():
        print(f"{name}: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
