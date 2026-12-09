# Repository map and ATM2 facts

## Files in the ATM2-Helper project
| Path | Purpose |
|---|---|
| `ui/server.py` | HTTP server, routes, background jobs (localhost only, CSRF header, host check) |
| `ui/atm.py` | Settings, `.env` parsing, ATM2 REST client |
| `ui/atmtree.py` | Cached flat ATM2 tree (`ui/cache/tree.json`), projects, folders, project detection, excluded folders |
| `ui/planner.py` | Scan, propose (filters), create payload, duplicate names |
| `ui/excel_reader.py`, `ui/read_excel_com.ps1` | Workbook reading (openpyxl; Excel COM for protected files) |
| `ui/rag.py` | Retrieval index (project-aware BM25) |
| `ui/chat.py`, `ui/assistant.py`, `ui/llm.py` | Question and suggestion routing, per-test-case suggestions, LLM client |
| `ui/static/` | Front-end: `index.html`, `app.js`, `chat.js`, `theme.css` |
| `tests/`, `TEST-REPORT.md` | Automated suites and the latest report |
| `docs/` | Slide outline, handout, deck |

## ATM2 facts
- REST with the user's Bearer JWT. Space 108 is ESE BIOS SQA.
- Create a plan: `POST /spaces/108/TestPlans/CreateTestPlanUsingJSON` (FolderId, optional SubFolderPath, which creates missing folders; needs TestPlanAdmin).
- Whole-space structure: `GET /spaces/108/SpaceComponentTree/CoverageMapTestPlanTreeFlat?hideClosedCMTP=false` (about 16 s). The folder-tree call on the superset folder times out, so do not use it.
- Plan details: `GET /spaces/108/TestPlans/ExportTestPlanDetailsInJSONFormat/{id}`; it works only for plans in the same space.
- Superset folder 66744 "Standalone Test Plans" holds the project folders; 812955 GeneratedTP is where generated test plans go and is excluded from history.

## Extending
- Add tests with `@test(area, title)` in `tests/` and keep them free of real ATM2 writes and real settings (use the fakes in `tests/fixtures.py`).
- Keep user and model text out of `innerHTML`; build DOM nodes. The UI tests check for script injection.
- After backend changes run the backend suite; after UI changes run the browser suite.
