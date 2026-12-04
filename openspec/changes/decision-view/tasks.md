<!-- sdlc-track: major -->
## 1. Decision view
- [x] 1.1 Read, validate and save `report-data` (`backend/midas_web/{a2a_client,jobs,store}.py`, tests). Proves: Unusable record.
- [x] 1.2 Ranking and week-over-week changes API (`backend/midas_web/{reports,decisions}.py`, tests). Proves: Ranked, What changed, No earlier week.
- [x] 1.3 Ranked list, badges and changes in the frontend (`frontend/src/**`, tests). Proves: Missing news, Older report.
- [x] 1.4 Stock page and API (`backend/midas_web/decisions.py`, `frontend/src/**`, tests). Proves: Stock history, Another user's ticker report.
## 2. After news corroboration
- [ ] 2.1 Show unconfirmed headlines (`backend/midas_web/**`, `frontend/src/**`, tests). Proves: Unconfirmed news.
