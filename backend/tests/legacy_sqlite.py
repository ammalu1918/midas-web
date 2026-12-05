"""The schemas the SQLite store created, kept to test the import: one script per version."""

SCRIPTS = (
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
""",
    """
CREATE TABLE watchlist (
    owner    TEXT NOT NULL,
    symbol   TEXT NOT NULL,
    added_at TEXT NOT NULL,
    PRIMARY KEY (owner, symbol)
);
""",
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
