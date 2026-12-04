# Design

## Decisions
1. **Untrusted input:** the record is validated on arrival (types, ranges, sizes). If it is unusable,
   the report is still saved without it. Links are shown only for `http` and `https`.
2. **Ranking:** by score, highest first; skipped names last with their reason.
3. **Previous week:** the first saved report of the latest earlier week with the same settings.
4. **Stock page** (`/stocks/:symbol`): built from the weekly reports and the user's own ticker reports,
   under the same visibility rules as history.
5. **Badges:** "No news found", "News not used", "News status unknown", "Skipped", "Unconfirmed news".

## Risks
- A ranked list reads more like advice than a long report does. The page keeps the existing
  not-advice wording, and sharing it more widely should be checked first.

## Rollback
Revert the merge. The added column can stay, but the older code refuses a newer schema version, so
also run `sqlite3 <database> 'PRAGMA user_version = 4'` before starting it, and drop the column before
upgrading again.

## Delivery order
midas `structured-results`, then this, then midas `news-corroboration` (task 2.1 waits for it).
