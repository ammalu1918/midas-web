<!-- sdlc-track: major -->
## 1. PostgreSQL store
- [x] 1.1 Local PostgreSQL and test fixtures (`docker-compose.yml`, `backend/tests/conftest.py`, dependencies). Proves: toolchain only.
- [x] 1.2 Port the store and its migrations (`backend/midas_web/{store,config,main}.py`, tests). Proves: Survives restart, Database unreachable at startup, Newer schema, Watchlist limit under concurrency.
- [x] 1.3 Stored allow list and management command (`backend/midas_web/{api,auth,users,store,config}.py`, tests). Proves: Added while running, Removed while signed in, Empty list, Database lost while running.
- [x] 1.4 Import command (`backend/midas_web/core/import_sqlite.py`, tests). Proves: Data copied, Target not empty.
- [x] 1.5 README, `.env.example`, ADR 0003 superseding ADR 0002.
- [x] 1.6 Switch the running app: back up the SQLite file, import, compare counts. (done: the app has run on PostgreSQL since)
