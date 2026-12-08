"""PostgreSQL storage for the allow list, saved reports, watchlists and cached prices (ADR 0003)."""

import json
import logging
import os
import socket
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import psycopg
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from midas_web.ledger import Entry, Level

log = logging.getLogger(__name__)

# One script per schema version, applied in order. Never edit a released one: append.
_MIGRATIONS = (
    """
CREATE TABLE allowed_users (
    email    text PRIMARY KEY CHECK (email = lower(email)),
    added_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE reports (
    id           text PRIMARY KEY,
    kind         text NOT NULL CHECK (kind IN ('weekly', 'ticker')),
    owner        text NOT NULL,
    symbol       text,
    as_of        date,
    created_at   timestamptz NOT NULL,
    completed_at timestamptz NOT NULL,
    markdown     text NOT NULL,
    orders       text,
    shortlist    integer,
    team         boolean,
    record       text
);
CREATE INDEX reports_completed ON reports (completed_at DESC);
CREATE TABLE watchlist (
    owner    text NOT NULL,
    symbol   text NOT NULL,
    added_at timestamptz NOT NULL,
    PRIMARY KEY (owner, symbol)
);
CREATE TABLE price_series (
    symbol     text PRIMARY KEY,
    start_date date NOT NULL,
    end_date   date NOT NULL,
    fetched_at timestamptz NOT NULL,
    closes     text NOT NULL
);
""",
    # Reports saved before there were modes were all balanced ones.
    "ALTER TABLE reports ADD COLUMN mode text NOT NULL DEFAULT 'balanced';",
    # Reports saved before a model could be chosen were made with the agent's own models.
    "ALTER TABLE reports ADD COLUMN model text NOT NULL DEFAULT '';",
    "ALTER TABLE reports ADD COLUMN analyst_model text NOT NULL DEFAULT '';",
    # The Administrator role (off for everyone already listed) and the insert-only Access audit.
    # Idempotent, so a rollback that only removes the version row can be deployed again.
    """
ALTER TABLE allowed_users ADD COLUMN IF NOT EXISTS is_admin boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS access_audit (
    id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at     timestamptz NOT NULL DEFAULT clock_timestamp(),
    actor  text NOT NULL,
    action text NOT NULL CHECK (action IN ('add', 'remove', 'grant_admin', 'revoke_admin')),
    target text NOT NULL
);
CREATE OR REPLACE FUNCTION access_audit_insert_only() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'access_audit is insert-only'; END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS access_audit_rows ON access_audit;
CREATE TRIGGER access_audit_rows BEFORE UPDATE OR DELETE ON access_audit
    FOR EACH ROW EXECUTE FUNCTION access_audit_insert_only();
DROP TRIGGER IF EXISTS access_audit_truncate ON access_audit;
CREATE TRIGGER access_audit_truncate BEFORE TRUNCATE ON access_audit
    FOR EACH STATEMENT EXECUTE FUNCTION access_audit_insert_only();
""",
    # Each person's own pretend trades.
    """
CREATE TABLE IF NOT EXISTS paper_entries (
    id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner    text NOT NULL,
    kind     text NOT NULL CHECK (kind IN ('deposit', 'withdraw', 'buy', 'sell')),
    day      date NOT NULL,
    symbol   text,
    quantity double precision NOT NULL CHECK (quantity > 0),
    price    double precision NOT NULL CHECK (price > 0)
);
CREATE INDEX IF NOT EXISTS paper_entries_owner ON paper_entries (owner);
""",
    # Stop-loss and target prices on pretend holdings, and why the app made a sale.
    """
ALTER TABLE paper_entries ADD COLUMN IF NOT EXISTS note text NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS paper_levels (
    owner  text NOT NULL,
    symbol text NOT NULL,
    stop   double precision CHECK (stop > 0),
    target double precision CHECK (target > 0),
    since  date NOT NULL,
    PRIMARY KEY (owner, symbol)
);
""",
)
SCHEMA_VERSION = len(_MIGRATIONS)
_VISIBLE = "(kind = 'weekly' OR owner = %s)"
_SCHEMA_LOCK = 7_260_001  # advisory lock held while the schema is checked or changed
_ACCESS_LOCK = 7_260_002  # advisory lock held by every change to the allow list or its roles
CONNECT_SECONDS = 5
# How long a request waits for a connection before the database counts as unavailable.
WAIT_SECONDS = 3.0
POOL_SIZE = 5
# A server that stops answering is cut off after this long, so no request hangs on it.
QUERY_SECONDS = 10.0
# Much shorter for the question asked before a pooled connection is handed out.
CHECK_SECONDS = 2.0
# Longest pause the pool lets build up between attempts to reconnect after an outage.
RECONNECT_SECONDS = 10.0


class StoreError(Exception):
    """The database cannot be used."""


class StoreUnavailable(StoreError):
    """The database cannot be reached just now."""


class AccessError(StoreError):
    """A change to the allow list was refused. `code` is one of INVALID_EMAIL, ALREADY_ON_LIST,
    NOT_FOUND, SELF_CHANGE or LAST_ADMIN."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@contextmanager
def _deadline(db: psycopg.Connection[Any], seconds: float | None = None) -> Iterator[None]:
    """Cut the connection if the work inside takes too long. libpq has no limit of its own on
    waiting for an answer, and a frozen server or dead network would otherwise hold the caller."""
    descriptor = os.dup(db.fileno())

    def sever() -> None:
        with socket.socket(fileno=os.dup(descriptor)) as line:
            line.shutdown(socket.SHUT_RDWR)

    timer = threading.Timer(QUERY_SECONDS if seconds is None else seconds, sever)
    timer.daemon = True
    timer.start()
    try:
        yield
    finally:
        timer.cancel()
        timer.join()  # it must not use the descriptor after this closes it
        os.close(descriptor)


def normalise_email(email: str) -> str:
    return email.strip().lower()


MAX_EMAIL_LENGTH = 254  # RFC 5321; also keeps the index row within PostgreSQL's btree limit


def is_storable(text: str) -> bool:
    """Whether PostgreSQL text can hold it: no NUL and no lone surrogate (not UTF-8 encodable)."""
    if "\x00" in text:
        return False
    try:
        text.encode()
    except UnicodeEncodeError:
        return False
    return True


def is_email(email: str) -> bool:
    """Whether a normalised string can be an address on the allow list."""
    name, at, domain = email.partition("@")
    return (
        bool(name and at and domain)
        and "@" not in domain
        and len(email) <= MAX_EMAIL_LENGTH
        and is_storable(email)
        and not any(c.isspace() or c in ",<>" for c in email)
    )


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
    # How a weekly run ranked and called its names; ticker reports are balanced.
    mode: str = "balanced"
    # The models the run named; empty: the agent's own.
    model: str = ""
    analyst_model: str = ""


@dataclass(frozen=True)
class AllowedUser:
    """One entry on the allow list and whether it holds the Administrator role."""

    email: str
    is_admin: bool


@dataclass(frozen=True)
class AuditEntry:
    """One change to the allow list: who made it, what it was, who it concerned, and when."""

    id: int
    actor: str
    action: str
    target: str
    at: datetime


@dataclass(frozen=True)
class PriceSeries:
    """Daily closes fetched together for one symbol over start..end."""

    symbol: str
    start: date
    end: date
    fetched_at: datetime
    closes: dict[date, float]


def _paper(db: psycopg.Connection[DictRow], owner: str) -> list[Entry]:
    rows = db.execute(
        "SELECT id, kind, day, symbol, quantity, price, note FROM paper_entries WHERE owner = %s",
        (owner,),
    ).fetchall()
    return [Entry(**row) for row in rows]


def _drop_level(db: psycopg.Connection[DictRow], owner: str, symbol: str | None) -> None:
    db.execute("DELETE FROM paper_levels WHERE owner = %s AND symbol = %s", (owner, symbol))


class ReportStore:
    """Connections come from a small pool, so any thread may call it.

    Errors raised here never carry the connection string, which holds the password."""

    def __init__(self, url: str) -> None:
        self._url = url
        self._pool: ConnectionPool[psycopg.Connection[DictRow]] | None = None
        self._lock = threading.Lock()

    def open(self) -> None:
        """Create or check the schema and start the pool. Safe to call again."""
        with self._lock:
            if self._pool is not None:
                return
            self._migrate()
            pool: ConnectionPool[psycopg.Connection[DictRow]] = ConnectionPool(
                self._url,
                connection_class=psycopg.Connection[DictRow],
                kwargs={"row_factory": dict_row, "connect_timeout": CONNECT_SECONDS},
                configure=_use_utc,
                check=self._check,
                reconnect_timeout=RECONNECT_SECONDS,
                min_size=1,
                max_size=POOL_SIZE,
                timeout=WAIT_SECONDS,
                open=False,
            )
            pool.open()
            self._pool = pool

    def _check(self, db: psycopg.Connection[DictRow]) -> None:
        """Asked before a pooled connection is handed out. One that no longer answers usually
        means the server restarted, so the others are replaced too."""
        try:
            with _deadline(db, CHECK_SECONDS):
                ConnectionPool.check_connection(db)
        except Exception:
            if self._pool is not None:
                self._pool.drain()
            raise

    def _migrate(self) -> None:
        try:
            with psycopg.connect(self._url, connect_timeout=CONNECT_SECONDS) as db, _deadline(db):
                db.execute("SELECT pg_advisory_xact_lock(%s)", (_SCHEMA_LOCK,))
                db.execute("CREATE TABLE IF NOT EXISTS schema_version (version integer PRIMARY KEY)")
                row = db.execute("SELECT coalesce(max(version), 0) FROM schema_version").fetchone()
                version = 0 if row is None else int(row[0])
                if version > SCHEMA_VERSION:
                    raise StoreError(
                        f"Database schema {version} is newer than this version supports"
                    )
                for number, script in enumerate(_MIGRATIONS[version:], start=version + 1):
                    db.execute(script)
                    db.execute("INSERT INTO schema_version VALUES (%s)", (number,))
                db.commit()
        except psycopg.OperationalError:
            raise StoreUnavailable(
                "Cannot reach the database: check that PostgreSQL is running and that"
                " MIDAS_WEB_DATABASE_URL is right"
            ) from None
        except psycopg.Error as exc:
            raise StoreError(f"The database cannot be used ({type(exc).__name__})") from None

    def close(self) -> None:
        with self._lock:
            if self._pool is not None:
                self._pool.close()
                self._pool = None

    @contextmanager
    def _db(self) -> Iterator[psycopg.Connection[DictRow]]:
        """One transaction: committed on success, rolled back on error."""
        self.open()
        assert self._pool is not None
        try:
            with self._pool.connection() as db, _deadline(db):
                yield db
                db.commit()  # inside the time limit
        except (psycopg.OperationalError, PoolTimeout) as exc:
            raise StoreUnavailable("The database is unavailable") from exc

    def role(self, email: str) -> bool | None:
        """None if the address is not on the allow list, else whether it is an Administrator."""
        if not is_storable(email):
            return None
        with self._db() as db:
            row = db.execute(
                "SELECT is_admin FROM allowed_users WHERE email = %s", (normalise_email(email),)
            ).fetchone()
        return None if row is None else bool(row["is_admin"])

    def is_allowed(self, email: str) -> bool:
        return self.role(email) is not None

    def users(self) -> list[AllowedUser]:
        with self._db() as db:
            rows = db.execute("SELECT email, is_admin FROM allowed_users ORDER BY email").fetchall()
        return [AllowedUser(str(row["email"]), bool(row["is_admin"])) for row in rows]

    def add_user(self, email: str, *, is_admin: bool = False, actor: str) -> AllowedUser:
        """Put a person on the allow list and record it. Refused if the address is invalid or
        already listed."""
        target = normalise_email(email)
        with self._db() as db:
            _lock_access(db)
            if not is_email(target):
                raise AccessError("INVALID_EMAIL", "That is not an email address.")
            if _entry(db, target) is not None:
                raise AccessError("ALREADY_ON_LIST", "already on the list")
            db.execute(
                "INSERT INTO allowed_users (email, is_admin) VALUES (%s, %s)", (target, is_admin)
            )
            _record(db, actor, "add", target)
        return AllowedUser(target, is_admin)

    def remove_user(self, email: str, *, actor: str) -> AllowedUser:
        """Take a person off the allow list and record it. Returns the removed entry. Their
        reports and watchlist are kept."""
        target = normalise_email(email)
        with self._db() as db:
            _lock_access(db)
            _refuse_own_change(actor, target)
            held = _existing(db, target)
            _refuse_last_admin(db, held)
            db.execute("DELETE FROM allowed_users WHERE email = %s", (target,))
            _record(db, actor, "remove", target)
        return held

    def set_admin(self, email: str, is_admin: bool, *, actor: str) -> tuple[AllowedUser, bool]:
        """Grant or revoke the Administrator role. Returns the entry and whether it changed;
        setting the value already held changes and records nothing."""
        target = normalise_email(email)
        with self._db() as db:
            _lock_access(db)
            if not is_admin:
                _refuse_own_change(actor, target)
            held = _existing(db, target)
            if not is_admin:
                _refuse_last_admin(db, held)
            if held.is_admin == is_admin:
                return held, False
            db.execute("UPDATE allowed_users SET is_admin = %s WHERE email = %s", (is_admin, target))
            _record(db, actor, "grant_admin" if is_admin else "revoke_admin", target)
        return AllowedUser(target, is_admin), True

    def allowed(self) -> list[str]:
        with self._db() as db:
            rows = db.execute("SELECT email FROM allowed_users ORDER BY email").fetchall()
        return [str(row["email"]) for row in rows]

    def save(self, report: SavedReport) -> None:
        """Insert once; saving the same id again changes nothing."""
        with self._db() as db:
            insert_report(db, report)

    def list_visible(self, user: str) -> list[SavedReport]:
        """Weekly reports and the user's own ticker reports, newest first."""
        with self._db() as db:
            rows = db.execute(
                f"SELECT * FROM reports WHERE {_VISIBLE} ORDER BY completed_at DESC, id",
                (user,),
            ).fetchall()
        return [_report(row) for row in rows]

    def get_visible(self, report_id: str, user: str) -> SavedReport | None:
        if "\x00" in report_id:  # PostgreSQL cannot compare it, and no id holds one
            return None
        with self._db() as db:
            row = db.execute(
                f"SELECT * FROM reports WHERE id = %s AND {_VISIBLE}", (report_id, user)
            ).fetchone()
        return None if row is None else _report(row)

    def find_weekly(
        self, week: date, shortlist: int, team: bool, mode: str = "balanced",
        model: str = "", analyst_model: str = "",
    ) -> SavedReport | None:
        """The first saved weekly report for the week and settings."""
        with self._db() as db:
            row = db.execute(
                "SELECT * FROM reports WHERE kind = 'weekly' AND as_of = %s AND shortlist = %s"
                " AND team = %s AND mode = %s AND model = %s AND analyst_model = %s"
                " ORDER BY completed_at, id LIMIT 1",
                (week, shortlist, team, mode, model, analyst_model),
            ).fetchone()
        return None if row is None else _report(row)

    def previous_weekly(
        self, week: date, shortlist: int, team: bool, mode: str = "balanced",
        model: str = "", analyst_model: str = "",
    ) -> SavedReport | None:
        """The first saved report of the latest week before this one with the same settings."""
        with self._db() as db:
            row = db.execute(
                "SELECT * FROM reports WHERE kind = 'weekly' AND as_of < %s AND shortlist = %s"
                " AND team = %s AND mode = %s AND model = %s AND analyst_model = %s"
                " ORDER BY as_of DESC, completed_at, id LIMIT 1",
                (week, shortlist, team, mode, model, analyst_model),
            ).fetchone()
        return None if row is None else _report(row)

    def delete_own_ticker(self, report_id: str, user: str) -> None:
        if "\x00" in report_id:
            return
        with self._db() as db:
            db.execute(
                "DELETE FROM reports WHERE id = %s AND kind = 'ticker' AND owner = %s",
                (report_id, user),
            )

    def paper_entries(self, owner: str) -> list[Entry]:
        with self._db() as db:
            return _paper(db, owner)

    def change_paper(
        self,
        owner: str,
        entry_id: int | None,
        new: Entry | None,
        check: Callable[[list[Entry]], None],
    ) -> bool:
        """Add, replace or delete one entry if `check` accepts the result. False: no such entry."""
        with self._db() as db:
            # One change at a time per owner, or two could both spend the same cash.
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))", (owner,))
            held = _paper(db, owner)
            if entry_id is not None and all(e.id != entry_id for e in held):
                return False
            after = [e for e in held if e.id != entry_id]
            check(after if new is None else [*after, new])
            if new is None:
                db.execute("DELETE FROM paper_entries WHERE id = %s", (entry_id,))
                return True
            values = (new.kind, new.day, new.symbol, new.quantity, new.price)
            if entry_id is None:
                db.execute(
                    "INSERT INTO paper_entries (kind, day, symbol, quantity, price, owner)"
                    " VALUES (%s, %s, %s, %s, %s, %s)",
                    (*values, owner),
                )
                if new.kind == "sell":  # selling it yourself ends the automatic sale
                    _drop_level(db, owner, new.symbol)
            else:
                db.execute(
                    "UPDATE paper_entries SET kind = %s, day = %s, symbol = %s, quantity = %s,"
                    " price = %s WHERE id = %s",
                    (*values, entry_id),
                )
        return True

    def paper_levels(self, owner: str) -> dict[str, Level]:
        with self._db() as db:
            rows = db.execute(
                "SELECT symbol, stop, target, since FROM paper_levels WHERE owner = %s", (owner,)
            ).fetchall()
        return {r["symbol"]: Level(r["stop"], r["target"], r["since"]) for r in rows}

    def set_paper_level(self, owner: str, symbol: str, level: Level | None) -> None:
        with self._db() as db:
            _drop_level(db, owner, symbol)
            if level is not None:
                db.execute(
                    "INSERT INTO paper_levels (owner, symbol, stop, target, since)"
                    " VALUES (%s, %s, %s, %s, %s)",
                    (owner, symbol, level.stop, level.target, level.since),
                )

    def sell_at_level(
        self, owner: str, level: Level, sale: Entry, check: Callable[[list[Entry]], None]
    ) -> None:
        """Record the sale and drop the level, once: nothing if the level has since changed."""
        with self._db() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))", (owner,))
            row = db.execute(
                "SELECT stop, target, since FROM paper_levels WHERE owner = %s AND symbol = %s",
                (owner, sale.symbol),
            ).fetchone()
            if row is None or Level(**row) != level:
                return
            check([*_paper(db, owner), sale])
            db.execute(
                "INSERT INTO paper_entries (kind, day, symbol, quantity, price, note, owner)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (sale.kind, sale.day, sale.symbol, sale.quantity, sale.price, sale.note, owner),
            )
            _drop_level(db, owner, sale.symbol)

    def watchlist(self, owner: str) -> list[tuple[str, SavedReport | None]]:
        """The owner's symbols in the order added, each with their latest ticker report."""
        with self._db() as db:
            symbols = db.execute(
                "SELECT symbol FROM watchlist WHERE owner = %s ORDER BY added_at, symbol", (owner,)
            ).fetchall()
            found = []
            for entry in symbols:
                row = db.execute(
                    "SELECT * FROM reports WHERE kind = 'ticker' AND owner = %s AND symbol = %s"
                    " ORDER BY completed_at DESC LIMIT 1",
                    (owner, entry["symbol"]),
                ).fetchone()
                found.append((str(entry["symbol"]), None if row is None else _report(row)))
        return found

    def watch(self, owner: str, symbol: str, added_at: datetime, limit: int) -> bool:
        """Add a symbol. False if the list is full and does not already hold it."""
        with self._db() as db:
            # One change to an owner's list at a time, or two could both pass the limit.
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (owner,))
            db.execute(
                "INSERT INTO watchlist (owner, symbol, added_at)"
                " SELECT %s::text, %s::text, %s::timestamptz"
                " WHERE (SELECT count(*) FROM watchlist WHERE owner = %s) < %s"
                " ON CONFLICT DO NOTHING",
                (owner, symbol, added_at, owner, limit),
            )
            held = db.execute(
                "SELECT 1 FROM watchlist WHERE owner = %s AND symbol = %s", (owner, symbol)
            ).fetchone()
        return held is not None

    def unwatch(self, owner: str, symbol: str) -> None:
        if "\x00" in symbol:
            return
        with self._db() as db:
            db.execute("DELETE FROM watchlist WHERE owner = %s AND symbol = %s", (owner, symbol))

    def recent_audit(self, limit: int = 50) -> list[AuditEntry]:
        """The newest Access audit entries, newest first (the id settles equal times)."""
        with self._db() as db:
            rows = db.execute(
                "SELECT id, actor, action, target, at FROM access_audit"
                " ORDER BY at DESC, id DESC LIMIT %s",
                (limit,),
            ).fetchall()
        return [
            AuditEntry(
                int(row["id"]), str(row["actor"]), str(row["action"]), str(row["target"]), row["at"]
            )
            for row in rows
        ]

    def price_series(self, symbol: str) -> PriceSeries | None:
        if "\x00" in symbol:
            return None
        with self._db() as db:
            row = db.execute("SELECT * FROM price_series WHERE symbol = %s", (symbol,)).fetchone()
        if row is None:
            return None
        return PriceSeries(
            symbol=row["symbol"],
            start=row["start_date"],
            end=row["end_date"],
            fetched_at=row["fetched_at"],
            closes={date.fromisoformat(d): c for d, c in json.loads(row["closes"]).items()},
        )

    def save_price_series(self, series: PriceSeries) -> None:
        """Replaces the symbol's whole series: closes from different fetches are never mixed."""
        with self._db() as db:
            insert_price_series(db, series)


def _lock_access(db: psycopg.Connection[DictRow]) -> None:
    """Serialise changes to the allow list until the transaction ends, so a count of
    Administrators cannot go stale before the change it guards is made."""
    db.execute("SELECT pg_advisory_xact_lock(%s)", (_ACCESS_LOCK,))


def _entry(db: psycopg.Connection[DictRow], email: str) -> AllowedUser | None:
    if not is_storable(email):  # PostgreSQL text cannot hold it, so no entry does
        return None
    row = db.execute("SELECT is_admin FROM allowed_users WHERE email = %s", (email,)).fetchone()
    return None if row is None else AllowedUser(email, bool(row["is_admin"]))


def _existing(db: psycopg.Connection[DictRow], email: str) -> AllowedUser:
    held = _entry(db, email)
    if held is None:
        raise AccessError("NOT_FOUND", "not on the list")
    return held


def _refuse_own_change(actor: str, target: str) -> None:
    """The page's signed-in person may not remove or demote themselves. "cli" holds no '@'."""
    if normalise_email(actor) == target:
        raise AccessError(
            "SELF_CHANGE", "You cannot remove yourself or revoke your own administrator role."
        )


def _refuse_last_admin(db: psycopg.Connection[DictRow], held: AllowedUser) -> None:
    """Refuse taking the only Administrator off the Administrators (none to one is fine)."""
    if not held.is_admin:
        return
    row = db.execute("SELECT count(*) AS n FROM allowed_users WHERE is_admin").fetchone()
    if row is not None and row["n"] == 1:
        raise AccessError("LAST_ADMIN", "There must be at least one administrator.")


def _record(db: psycopg.Connection[DictRow], actor: str, action: str, target: str) -> None:
    db.execute(
        "INSERT INTO access_audit (actor, action, target) VALUES (%s, %s, %s)",
        (normalise_email(actor), action, target),
    )


def _use_utc(db: psycopg.Connection[DictRow]) -> None:
    with _deadline(db, CHECK_SECONDS):
        db.execute("SET TIME ZONE 'UTC'")
        db.commit()


def insert_report(db: psycopg.Connection[Any], report: SavedReport) -> None:
    db.execute(
        "INSERT INTO reports (id, kind, owner, symbol, as_of, created_at, completed_at,"
        " markdown, orders, shortlist, team, record, mode, model, analyst_model)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (id) DO NOTHING",
        (
            report.id,
            report.kind,
            report.owner,
            report.symbol,
            report.as_of,
            report.created_at,
            report.completed_at,
            report.markdown.replace("\x00", ""),  # PostgreSQL text cannot hold NUL
            None if report.orders is None else json.dumps(report.orders),
            report.shortlist,
            report.team,
            None if report.record is None else json.dumps(report.record),
            report.mode,
            report.model,
            report.analyst_model,
        ),
    )


def insert_price_series(db: psycopg.Connection[Any], series: PriceSeries) -> None:
    closes = {d.isoformat(): c for d, c in series.closes.items()}
    db.execute(
        "INSERT INTO price_series (symbol, start_date, end_date, fetched_at, closes)"
        " VALUES (%s, %s, %s, %s, %s) ON CONFLICT (symbol) DO UPDATE SET"
        " start_date = excluded.start_date, end_date = excluded.end_date,"
        " fetched_at = excluded.fetched_at, closes = excluded.closes",
        (series.symbol, series.start, series.end, series.fetched_at, json.dumps(closes)),
    )


def _report(row: DictRow) -> SavedReport:
    return SavedReport(
        id=row["id"],
        kind=row["kind"],
        owner=row["owner"],
        symbol=row["symbol"],
        as_of=row["as_of"],
        created_at=row["created_at"],
        completed_at=row["completed_at"],
        markdown=row["markdown"],
        orders=None if row["orders"] is None else json.loads(row["orders"]),
        shortlist=row["shortlist"],
        team=row["team"],
        record=None if row["record"] is None else json.loads(row["record"]),
        mode=row["mode"],
        model=row["model"],
        analyst_model=row["analyst_model"],
    )
