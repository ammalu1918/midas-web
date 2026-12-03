<!-- sdlc-track: minor -->
## 1. Dashboard layout
- [x] 1.1 Layout, styles and sign-in page (`frontend/src/components/Shell.tsx`, `frontend/src/pages/{Login,Weekly,Ticker}.tsx`, `frontend/src/styles.css`). Proves: Signed-in page.
- [x] 1.2 Top bar ticker search (`frontend/src/App.tsx`, `frontend/src/components/Shell.tsx`, `frontend/src/pages/Ticker.tsx`, `frontend/src/search.test.tsx`). Proves: Searching a symbol, Empty search, Searching the same symbol again, Searching while a report runs.
- [x] 1.3 Stop tracking `frontend/dist`.

## 2. More options
- [x] 2.1 Report tables, copy, download, print and section buttons (`frontend/src/components/Report.tsx`, `frontend/package.json`). Proves: Report with tables and sections, Copying and printing.
- [x] 2.2 Theme choice, collapsible menu, elapsed time (`frontend/src/components/{Shell,Progress}.tsx`, `frontend/src/preferences.ts`, `frontend/src/styles.css`). Proves: Choosing a theme, Collapsing the menu.
- [x] 2.3 Recent symbols (`frontend/src/pages/Ticker.tsx`, `frontend/src/options.test.tsx`). Proves: Reusing a recent symbol, Separate users and clearing.
