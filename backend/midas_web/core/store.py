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

from midas_web.trading.ledger import AutoTrade, Entry, Level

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
    # Levels act on prices during the day, and day plans the app buys and sells by itself.
    # A level already set keeps its old start: from the close of its first day.
    """
ALTER TABLE paper_levels ADD COLUMN IF NOT EXISTS seen timestamptz;
UPDATE paper_levels SET seen = (since + time '15:59') AT TIME ZONE 'America/New_York'
    WHERE seen IS NULL;
ALTER TABLE paper_levels ALTER COLUMN seen SET NOT NULL;
CREATE TABLE IF NOT EXISTS paper_auto (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner       text NOT NULL,
    symbol      text NOT NULL,
    day         date NOT NULL,
    rule        text NOT NULL,
    entry_low   double precision NOT NULL CHECK (entry_low > 0),
    entry_high  double precision NOT NULL CHECK (entry_high > 0),
    stop        double precision NOT NULL CHECK (stop > 0),
    target      double precision NOT NULL CHECK (target > 0),
    shares      integer NOT NULL CHECK (shares > 0),
    valid_from  timestamptz NOT NULL,
    valid_until timestamptz NOT NULL,
    time_exit   timestamptz NOT NULL,
    armed       timestamptz NOT NULL,
    status      text NOT NULL DEFAULT 'waiting'
                CHECK (status IN ('waiting', 'bought', 'closed', 'missed', 'refused', 'cancelled')),
    note        text NOT NULL DEFAULT '',
    buy_id      bigint,
    bought_at   timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS paper_auto_open ON paper_auto (owner, symbol)
    WHERE status IN ('waiting', 'bought');
""",
    # Each monthly outlook as it was stated, so it can be scored later. Insert-only.
    """
CREATE TABLE IF NOT EXISTS outlook_records (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    symbol     text NOT NULL,
    as_of      date NOT NULL,
    version    integer NOT NULL,
    method     text NOT NULL,
    horizon    integer NOT NULL,
    bands      jsonb NOT NULL,
    inputs     jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (symbol, as_of, version)
);
CREATE OR REPLACE FUNCTION outlook_records_insert_only() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'outlook_records is insert-only'; END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS outlook_records_rows ON outlook_records;
CREATE TRIGGER outlook_records_rows BEFORE UPDATE OR DELETE ON outlook_records
    FOR EACH ROW EXECUTE FUNCTION outlook_records_insert_only();
""",
    # The scenario text written for an outlook, kept as written. Insert-only.
    """
CREATE TABLE IF NOT EXISTS outlook_scenarios (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    symbol     text NOT NULL,
    as_of      date NOT NULL,
    version    integer NOT NULL,
    body       jsonb NOT NULL,
    unstable   boolean NOT NULL,
    usage      jsonb,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (symbol, as_of, version)
);
CREATE OR REPLACE FUNCTION outlook_scenarios_insert_only() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'outlook_scenarios is insert-only'; END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS outlook_scenarios_rows ON outlook_scenarios;
CREATE TRIGGER outlook_scenarios_rows BEFORE UPDATE OR DELETE ON outlook_scenarios
    FOR EACH ROW EXECUTE FUNCTION outlook_scenarios_insert_only();
""",
    # Every day plan the app has seen and each change of its outcome, in order. Insert-only.
    """
CREATE TABLE IF NOT EXISTS day_plan_log (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    logged_at        timestamptz NOT NULL DEFAULT clock_timestamp(),
    day              date NOT NULL,
    ticker           text NOT NULL,
    rule             text NOT NULL,
    status           text NOT NULL,
    return_          double precision,
    plan             jsonb NOT NULL,
    plan_time        timestamptz,
    first_bar_after  timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS day_plan_log_key ON day_plan_log (day, ticker, rule, id);
CREATE OR REPLACE FUNCTION day_plan_log_insert_only() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'day_plan_log is insert-only'; END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS day_plan_log_rows ON day_plan_log;
CREATE TRIGGER day_plan_log_rows BEFORE UPDATE OR DELETE ON day_plan_log
    FOR EACH ROW EXECUTE FUNCTION day_plan_log_insert_only();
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


_AUTO = (
    "id, symbol, day, rule, entry_low, entry_high, stop, target, shares, valid_from,"
    " valid_until, time_exit, armed, status, note, buy_id, bought_at"
)


def _insert_entry(db: psycopg.Connection[DictRow], owner: str, entry: Entry) -> int:
    row = db.execute(
        "INSERT INTO paper_entries (kind, day, symbol, quantity, price, note, owner)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (entry.kind, entry.day, entry.symbol, entry.quantity, entry.price, entry.note, owner),
    ).fetchone()
    assert row is not None
    return int(row["id"])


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

    def add_paper(
        self, owner: str, new: list[Entry], check: Callable[[list[Entry]], None]
    ) -> None:
        """Add several entries, in order, only if `check` accepts them all together."""
        with self._db() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))", (owner,))
            check([*_paper(db, owner), *new])
            for entry in new:
                _insert_entry(db, owner, entry)
                if entry.kind == "sell":
                    _drop_level(db, owner, entry.symbol)

    def paper_levels(self, owner: str) -> dict[str, Level]:
        with self._db() as db:
            rows = db.execute(
                "SELECT symbol, stop, target, since, seen FROM paper_levels WHERE owner = %s",
                (owner,),
            ).fetchall()
        return {
            r["symbol"]: Level(r["stop"], r["target"], r["since"], r["seen"]) for r in rows
        }

    def set_paper_level(self, owner: str, symbol: str, level: Level | None) -> None:
        with self._db() as db:
            _drop_level(db, owner, symbol)
            if level is not None:
                db.execute(
                    "INSERT INTO paper_levels (owner, symbol, stop, target, since, seen)"
                    " VALUES (%s, %s, %s, %s, %s, %s)",
                    (owner, symbol, level.stop, level.target, level.since, level.seen),
                )

    def sell_at_level(
        self, owner: str, level: Level, sale: Entry, check: Callable[[list[Entry]], None]
    ) -> None:
        """Record the sale and drop the level, once: nothing if the level has since changed."""
        with self._db() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))", (owner,))
            row = db.execute(
                "SELECT stop, target, since, seen FROM paper_levels"
                " WHERE owner = %s AND symbol = %s",
                (owner, sale.symbol),
            ).fetchone()
            if row is None or Level(**row) != level:
                return
            check([*_paper(db, owner), sale])
            _insert_entry(db, owner, sale)
            _drop_level(db, owner, sale.symbol)

    def advance_level(self, owner: str, symbol: str, level: Level, seen: datetime) -> None:
        """The level's prices have been looked at up to ``seen``: nothing if it has changed."""
        with self._db() as db:
            db.execute(
                "UPDATE paper_levels SET seen = %s WHERE owner = %s AND symbol = %s"
                " AND stop IS NOT DISTINCT FROM %s AND target IS NOT DISTINCT FROM %s"
                " AND since = %s AND seen = %s",
                (seen, owner, symbol, level.stop, level.target, level.since, level.seen),
            )

    def paper_owners(self) -> list[str]:
        """Whose levels or auto trades are waiting on prices."""
        with self._db() as db:
            rows = db.execute(
                "SELECT owner FROM paper_levels UNION"
                " SELECT owner FROM paper_auto WHERE status IN ('waiting', 'bought')"
            ).fetchall()
        return sorted(r["owner"] for r in rows)

    def auto_trades(self, owner: str) -> list[AutoTrade]:
        """The open ones and the latest twenty, newest first."""
        with self._db() as db:
            rows = db.execute(
                f"SELECT {_AUTO} FROM paper_auto WHERE owner = %s"
                " AND (status IN ('waiting', 'bought') OR id IN ("
                "SELECT id FROM paper_auto WHERE owner = %s ORDER BY id DESC LIMIT 20))"
                " ORDER BY id DESC",
                (owner, owner),
            ).fetchall()
        return [AutoTrade(**row) for row in rows]

    def add_auto(self, owner: str, trade: AutoTrade) -> bool:
        """False if the symbol already has an open one."""
        with self._db() as db:
            row = db.execute(
                "INSERT INTO paper_auto (owner, symbol, day, rule, entry_low, entry_high, stop,"
                " target, shares, valid_from, valid_until, time_exit, armed)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT DO NOTHING RETURNING id",
                (owner, trade.symbol, trade.day, trade.rule, trade.entry_low, trade.entry_high,
                 trade.stop, trade.target, trade.shares, trade.valid_from, trade.valid_until,
                 trade.time_exit, trade.armed),
            ).fetchone()
        return row is not None

    def end_auto(
        self, owner: str, trade_id: int, was: tuple[str, ...], status: str, note: str
    ) -> bool:
        with self._db() as db:
            row = db.execute(
                "UPDATE paper_auto SET status = %s, note = %s"
                " WHERE owner = %s AND id = %s AND status = ANY(%s) RETURNING id",
                (status, note, owner, trade_id, list(was)),
            ).fetchone()
        return row is not None

    def trade_auto(
        self,
        owner: str,
        trade_id: int,
        entry: Entry,
        bought_at: datetime | None,
        check: Callable[[list[Entry]], None],
        note: str,
    ) -> None:
        """Record a waiting trade's buy (``bought_at`` given) or a bought one's sale, once."""
        buying = bought_at is not None
        was = "waiting" if buying else "bought"
        with self._db() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))", (owner,))
            row = db.execute(
                "SELECT status FROM paper_auto WHERE owner = %s AND id = %s FOR UPDATE",
                (owner, trade_id),
            ).fetchone()
            if row is None or row["status"] != was:
                return
            check([*_paper(db, owner), entry])
            entry_id = _insert_entry(db, owner, entry)
            if buying:
                _drop_level(db, owner, entry.symbol)  # one left from shares no longer held
                db.execute(
                    "UPDATE paper_auto SET status = 'bought', buy_id = %s, bought_at = %s,"
                    " note = %s WHERE id = %s",
                    (entry_id, bought_at, note, trade_id),
                )
            else:
                db.execute(
                    "UPDATE paper_auto SET status = 'closed', note = %s WHERE id = %s",
                    (note, trade_id),
                )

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

    def add_outlooks(self, records: list[dict[str, Any]]) -> None:
        """Stores each outlook once for its symbol, day and method version; never changes one."""
        with self._db() as db:
            for r in records:
                db.execute(
                    "INSERT INTO outlook_records (symbol, as_of, version, method, horizon, bands,"
                    " inputs) VALUES (%s, %s, %s, %s, %s, %s, %s)"
                    " ON CONFLICT (symbol, as_of, version) DO NOTHING",
                    (r["symbol"], r["as_of"], r["version"], r["method"], r["horizon"],
                     json.dumps(r["band"]),
                     json.dumps({k: r[k] for k in ("volatility", "base", "kurtosis", "flags")})),
                )

    def outlook_records(self) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT symbol, as_of, version, method, horizon, bands FROM outlook_records"
                " ORDER BY as_of, symbol"
            ).fetchall()
        return [
            {"symbol": r["symbol"], "as_of": r["as_of"].isoformat(), "version": r["version"],
             "method": r["method"], "horizon": r["horizon"],
             "band": r["bands"] if isinstance(r["bands"], dict) else json.loads(r["bands"])}
            for r in rows
        ]

    def log_day_plans(self, day: date, as_of: datetime | None, plans: list[dict[str, Any]]) -> int:
        """Adds each plan the first time it is seen and again whenever its outcome changes;
        returns how many rows were added. Nothing already logged is touched."""
        with self._db() as db:
            last = {
                (r["ticker"], r["rule"]): (r["status"], r["return_"])
                for r in db.execute(
                    "SELECT DISTINCT ON (ticker, rule) ticker, rule, status, return_"
                    " FROM day_plan_log WHERE day = %s ORDER BY ticker, rule, id DESC", (day,)
                ).fetchall()
            }
            added = 0
            for plan in plans:
                key = (plan["ticker"], plan["rule"])
                now = (plan["status"], plan.get("return"))
                if last.get(key) == now:
                    continue
                db.execute(
                    "INSERT INTO day_plan_log (day, ticker, rule, status, return_, plan, plan_time,"
                    " first_bar_after) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (day, plan["ticker"], plan["rule"], plan["status"], plan.get("return"),
                     json.dumps(plan, default=str), as_of,
                     datetime.fromisoformat(str(plan["valid_from"]))),
                )
                added += 1
        return added

    def day_plan_log(self, day: date) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT logged_at, ticker, rule, status, return_, plan_time, first_bar_after"
                " FROM day_plan_log WHERE day = %s ORDER BY id", (day,)
            ).fetchall()
        return [
            {"logged_at": r["logged_at"].isoformat(), "ticker": r["ticker"], "rule": r["rule"],
             "status": r["status"], "return": r["return_"],
             "plan_time": r["plan_time"].isoformat() if r["plan_time"] else None,
             "first_bar_after": r["first_bar_after"].isoformat()}
            for r in rows
        ]

    def add_scenario(
        self, symbol: str, as_of: date, version: int, body: dict[str, Any], unstable: bool,
        usage: dict[str, Any] | None,
    ) -> bool:
        """Keeps the first scenario text for a name, day and method version; True when stored."""
        with self._db() as db:
            row = db.execute(
                "INSERT INTO outlook_scenarios (symbol, as_of, version, body, unstable, usage)"
                " VALUES (%s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (symbol, as_of, version) DO NOTHING RETURNING id",
                (symbol, as_of, version, json.dumps(body), unstable,
                 json.dumps(usage) if usage else None),
            ).fetchone()
        return row is not None

    def latest_scenarios(self) -> dict[str, dict[str, Any]]:
        """Each name's newest scenario text, with the day it was written for."""
        with self._db() as db:
            rows = db.execute(
                "SELECT DISTINCT ON (symbol) symbol, as_of, body, unstable FROM outlook_scenarios"
                " ORDER BY symbol, as_of DESC, id DESC"
            ).fetchall()
        return {
            r["symbol"]: {
                "as_of": r["as_of"].isoformat(), "unstable": bool(r["unstable"]),
                "body": r["body"] if isinstance(r["body"], dict) else json.loads(r["body"]),
            }
            for r in rows
        }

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
