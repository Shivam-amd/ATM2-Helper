# ATM2 Helper - Test Report

Generated 2026-10-23 12:01 on Windows 11, Python 3.14.3.

## 1. Summary

**470 tests executed: 470 passed, 0 failed, 0 skipped.**  14 defects/improvements were found by the tests or while designing them; all are fixed and covered by regression tests.

| Suite | Tests | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| Backend + HTTP API (in-process server, fake ATM2/LLM) | 364 | 364 | 0 | 0 |
| Browser UI (real front-end, fake-backed server) | 96 | 96 | 0 | 0 |
| Live read-only (real server 8765, ATM2, LLM) | 10 | 10 | 0 | 0 |

By test type: functional 79, integration 10, io 151, robustness 100, security 50, ui 80.

## 2. What was tested and how

* **Backend unit tests** call the Python modules directly (settings, ATM2 client, LLM client, Excel reader, ATM2 tree, scanner/planner, retrieval, assistant).
* **HTTP/API tests** start the real request handler on a local port and send real HTTP requests (valid, invalid, hostile and concurrent).
* **UI tests** run in a real browser: the real front-end is loaded in a frame and driven like a user (typing, clicking, uploading an .xlsx file, keyboard), then the screen is checked.
* **Input/output tests** are table-driven: one result per input/output pair (project detection, request routing, Excel filters, header parsing, answer formatting, invalid settings).
* **Live checks** call the running application, the real ATM2 server and the real LLM gateway with read-only requests only.

**Safety:** the automated suites replace the ATM2 API and the LLM with deterministic fakes and redirect settings, caches, uploads and logs to a temporary folder, so they never create or change anything in ATM2 and never touch your real settings. The live checks do not create, change or delete anything.

**Test data:** a synthetic ATM2 with 3 projects (Turin, Venice, Stones-Genoa), 11 plans in 8 folders (completed, closed, in-progress, drafted and failing plans), 5 configurations and 5 test cases; an Excel scoping sheet with 4 rows; hostile files and inputs (XSS text, traversal paths, corrupt workbooks).

## 3. Results by area

| Area | What | Tests | Pass | Fail | Skip |
|---|---|---:|---:|---:|---:|
| BE-SET | Backend - settings, .env parsing, token handling | 36 | 36 | 0 | 0 |
| BE-API | Backend - ATM2 REST client (errors, auth header, input guards) | 17 | 17 | 0 | 0 |
| BE-LLM | Backend - LLM gateway client and JSON extraction | 21 | 21 | 0 | 0 |
| BE-XLS | Backend - Excel scoping-sheet reader | 16 | 16 | 0 | 0 |
| BE-TRE | Backend - ATM2 structure tree and project detection | 30 | 30 | 0 | 0 |
| BE-EXC | Backend - generated-plans folder (GeneratedTP) excluded from history | 12 | 12 | 0 | 0 |
| BE-PLN | Backend - scan, propose, Excel filters, create payload | 50 | 50 | 0 | 0 |
| BE-RAG | Backend - retrieval index (project-aware) | 29 | 29 | 0 | 0 |
| BE-CHT | Backend - assistant routing, answers, suggestions | 49 | 49 | 0 | 0 |
| API-X | HTTP API - extra edge cases | 10 | 10 | 0 | 0 |
| API | HTTP API - routes, security headers, validation, jobs, concurrency | 94 | 94 | 0 | 0 |
| UI-LOAD | UI - page load, settings display, scope picker | 11 | 11 | 0 | 0 |
| UI-SET | UI - settings and connection | 7 | 7 | 0 | 0 |
| UI-UP | UI - upload, selection, filters | 14 | 14 | 0 | 0 |
| UI-SCP | UI - project/folder scope and scanning | 6 | 6 | 0 | 0 |
| UI-REV | UI - review, preview, create | 15 | 15 | 0 | 0 |
| UI-CHT | UI - assistant dock and chat | 20 | 20 | 0 | 0 |
| UI-FMT | UI - answer formatting (input -> rendered output) | 16 | 16 | 0 | 0 |
| UI-A11Y | UI - accessibility | 4 | 4 | 0 | 0 |
| UI-ROB | UI - robustness (narrow screens, server down, JS errors) | 3 | 3 | 0 | 0 |
| LIVE | Live read-only checks against the real server, ATM2 and LLM | 10 | 10 | 0 | 0 |
| **Total** | | **470** | **470** | **0** | **0** |

## 4. Open failures

None. Every executed test passes after the fixes below.

## 5. Defects found and fixed

| # | Severity | Area | Problem | Found by | Fix |
|---|---|---|---|---|---|
| 1 | Change | History scope | Requested change: the target folder where this tool creates plans (GeneratedTP, 812955) is a child of the superset, so its test plans were counted as history (listed as a project, scanned with the whole superset, newest-plan choice, search index). | BE-EXC-01..12 | The configured target folder is excluded everywhere: project and folder lists, plan counts, scans, the newest-plan choice, the assistant's catalog and retrieval, and any plan of it already in the cache. On the real data this removed 6 plans and 1 project (15 projects, 30,083 plans). |
| 2 | High | Excel reader | The header row was recognised case-insensitively (for example 'Test case ID'), but rows were then read using the exact name 'Test Case ID', so every row was silently dropped and the sheet looked empty. | BE-XLS-04 | Header names 'Test Case' / 'Test Case ID' are stored in their canonical spelling whatever the sheet uses. |
| 3 | Medium | Settings | Saving only some settings (for example only the owner) replaced settings.json with just those fields, resetting the folder IDs, base URL and others to defaults. Invalid-input requests also cascaded into later requests. | BE-SET-36, API-X-10, API-28, API-29, API-38 | New values are merged into what was saved before; validation still happens first. |
| 4 | Medium | Security / settings | The new sub-folder name accepted '../x', 'a/../b', '/abs', 'a//b' and 'trailing/' and sent it to ATM2 as SubFolderPath. | BE-SET-31..35, API-27 | Strict validation: names of letters, digits, space, _ - . separated by single '/', no '.' or '..' segments, max 100 characters. |
| 5 | Medium | Retrieval | In small scopes (a project with only a few documents) the 'ignore words that appear in more than 20% of documents' optimisation removed every query word, so questions such as 'DDR Training Retry Count' or 'Quicklook plans' retrieved nothing relevant. | BE-RAG-08, BE-RAG-09, BE-RAG-10, BE-RAG-12, BE-CHT-23 | The optimisation is applied only to indexes with 500+ documents (where it is needed for speed). |
| 6 | Medium | Assistant | A question with nothing relevant (gibberish, '???') still sent a request to the slow LLM, which can take minutes, with irrelevant context. | BE-CHT-29, API-X-04 | The assistant answers immediately 'I could not find anything...' when nothing but the project card matches and no project was named. Follow-up questions in a conversation still go to the model. |
| 7 | Medium | Create | Two plans with the same name in one request were both created: the list of existing names was read once and not updated after each creation. An empty plan name was also forwarded to ATM2. | API-73, API-X-07, API-X-08, UI-REV-15 | A created name is added to the duplicate check; empty names are rejected with 'Plan name is required'; names are trimmed. |
| 8 | Medium | HTTP API | Malformed input returned HTTP 500 instead of 400: 'rows' that is not a list of objects, chat 'history' entries that are not objects. | API-63, API-81 | Request shapes are validated and answered with 400 and a message. |
| 9 | Low | LLM client | A model reply with prose containing braces before the JSON ('Use {x}: {...}') was rejected as malformed. | BE-LLM-06 | When the first attempt fails, each '{' after the prose is tried. |
| 10 | Low | ATM2 tree | project_of_folder() returned the top ancestor's name for a folder that is not below the superset folder. | BE-TRE-11 | Returns an empty project unless the superset folder is an ancestor. |
| 11 | Low | HTTP API | Oversized JSON bodies were refused without reading them (the browser could see a connection reset instead of the message); a browser that aborted a request caused a stack trace on the console. | API-34 (hardening) | The body is drained before the error is sent; aborted connections are ignored quietly. |
| 12 | Low | HTTP API | The in-memory job registry grew without limit during a long session. | API-X-09 | Only the newest 200 jobs are kept (running jobs are never dropped). |
| 13 | Low | UI | The folder list had an entry with a blank label (the project folder itself); the scope info said 'scanning takes about 0 min'. | UI-LOAD-07, UI-LOAD-08 | The duplicate project entry is hidden; estimates under a minute read 'less than a minute'. |
| 14 | Low | UI accessibility | The folder drop-down had no accessible name (it shared a label with the filter box), found in the browser's accessibility snapshot. | UI-A11Y-02 | aria-label added; the test now uses the browser's own label association. |

## 6. Known limits and observations (not defects, not changed)

* The LLM gateway is slow (1-5 minutes for some answers). Instant answers are only possible for questions that need no model; the faster-answer options (answer structured questions without the model, streaming, a faster model) are not implemented.
* Plan details (configurations, status, owner) exist only for folders that were scanned in step 3; other plans are known by name and folder only, and the assistant says so.
* Scanning reads about 1.5 plans per second; scanning a whole large project (about 10,000 plans) would take around two hours, so choose a release folder.
* Project detection can tie between 'Turin' and 'Turin-PI_Auto-trigger'; both are preferred in that case.
* Label-protected workbooks are read through Excel (COM). That path was tested with a stub only; opening a real protected workbook needs Excel installed and takes a few minutes.
* A free-text 'AI inference' note in a suggestion cannot be verified by the tool; the UI labels it 'please check'.
* The UI tests run in the browser inside the editor; other browsers (Edge, Firefox, Safari) were not exercised.
* Creating plans against the real ATM2 was deliberately not tested automatically (no writes to production). The create flow is covered with a fake ATM2, and the real request body is previewed only.
* A single indented bullet on its own line is shown as a top-level bullet (the 'run-on bullets' repair treats single-line answers specially). Not changed: model answers have a headline line first.

## 7. How to re-run

```
python tests\run_all.py --out final          # backend + HTTP API (about 10 s)
python tests\run_all.py --live-only --out live   # read-only checks against the running app (needs VPN; LLM test takes ~2 min)
python tests\ui_server.py                    # then open http://127.0.0.1:8798/_uitest.html in a browser (about 2-3 min)
python tests\make_report.py                  # rebuild this report
```

## 8. Appendix - every test

| ID | Type | Result | Test |
|---|---|---|---|
| BE-SET-01 | functional | PASS | .env parser handles comments, quotes, spaces, '=' inside values and bad lines |
| BE-SET-02 | functional | PASS | .env missing returns an empty dict |
| BE-SET-03 | io | PASS | jwt_info decodes userId and exp |
| BE-SET-04 | io | PASS | jwt_info falls back to 'sub' |
| BE-SET-05 | io | PASS | jwt_info tolerates malformed token '' |
| BE-SET-06 | io | PASS | jwt_info tolerates malformed token 'abc' |
| BE-SET-07 | io | PASS | jwt_info tolerates malformed token 'a.b.c' |
| BE-SET-08 | io | PASS | jwt_info tolerates malformed token 'a.!!!.c' |
| BE-SET-09 | io | PASS | jwt_info tolerates malformed token 'a..c' |
| BE-SET-10 | io | PASS | jwt_info tolerates malformed token 'x.eyJ4Ijox.y' |
| BE-SET-11 | functional | PASS | get_settings combines env, settings file and defaults |
| BE-SET-12 | io | PASS | owner defaults to the token user when blank |
| BE-SET-13 | robustness | PASS | unknown keys in settings.json are ignored |
| BE-SET-14 | io | PASS | base URL trailing slash is removed |
| BE-SET-15 | robustness | PASS | corrupt settings.json falls back to defaults instead of crashing |
| BE-SET-16 | security | PASS | public_settings never contains the token |
| BE-SET-17 | security | PASS | token typed in the UI is kept in memory only (not written to settings.json) |
| BE-SET-18 | functional | PASS | save_settings persists valid values |
| BE-SET-19 | io | PASS | save_settings rejects spaceId='10a' |
| BE-SET-20 | io | PASS | save_settings rejects sourceFolderId='' |
| BE-SET-21 | io | PASS | save_settings rejects targetFolderId='-5' |
| BE-SET-22 | io | PASS | save_settings rejects supersetFolderId='1 2' |
| BE-SET-23 | io | PASS | save_settings rejects sourceFolderId='12.5' |
| BE-SET-24 | io | PASS | save_settings rejects baseUrl='atm/atmserve' |
| BE-SET-25 | io | PASS | save_settings rejects baseUrl='ftp://x' |
| BE-SET-26 | io | PASS | save_settings rejects baseUrl='https://a b' |
| BE-SET-27 | security | PASS | save_settings rejects subFolder='a;b' |
| BE-SET-28 | security | PASS | save_settings rejects subFolder='a<b>' |
| BE-SET-29 | security | PASS | save_settings rejects subFolder='xxxxxxxxxxxx' |
| BE-SET-30 | security | PASS | save_settings rejects subFolder='a\nb' |
| BE-SET-31 | security | PASS | save_settings rejects unsafe sub-folder path '../escape' |
| BE-SET-32 | security | PASS | save_settings rejects unsafe sub-folder path 'a/../b' |
| BE-SET-33 | security | PASS | save_settings rejects unsafe sub-folder path '/absolute' |
| BE-SET-34 | security | PASS | save_settings rejects unsafe sub-folder path 'a//b' |
| BE-SET-35 | security | PASS | save_settings rejects unsafe sub-folder path 'trailing/' |
| BE-SET-36 | robustness | PASS | saving only some fields keeps the other saved settings |
| BE-API-01 | robustness | PASS | api() without a token raises a clear 401 error |
| BE-API-02 | functional | PASS | api() sends Bearer token, JSON body and parses the JSON reply |
| BE-API-03 | io | PASS | api() returns None for an empty body |
| BE-API-04 | robustness | PASS | api() maps HTTP 401 to AtmError (message capped) |
| BE-API-05 | robustness | PASS | api() maps HTTP 403 to AtmError (message capped) |
| BE-API-06 | robustness | PASS | api() maps HTTP 404 to AtmError (message capped) |
| BE-API-07 | robustness | PASS | api() maps HTTP 500 to AtmError (message capped) |
| BE-API-08 | robustness | PASS | api() maps network failures to AtmError(0) with a VPN hint |
| BE-API-09 | robustness | PASS | api() maps a timeout to AtmError(0) |
| BE-API-10 | security | PASS | folder_tree() refuses non-numeric id 'abc' (path injection) |
| BE-API-11 | security | PASS | folder_tree() refuses non-numeric id '1/../2' (path injection) |
| BE-API-12 | security | PASS | folder_tree() refuses non-numeric id '1;drop' (path injection) |
| BE-API-13 | security | PASS | folder_tree() refuses non-numeric id '' (path injection) |
| BE-API-14 | security | PASS | export_plan() refuses non-numeric id 'abc' (path injection) |
| BE-API-15 | security | PASS | export_plan() refuses non-numeric id '1/../2' (path injection) |
| BE-API-16 | security | PASS | export_plan() refuses non-numeric id '1;drop' (path injection) |
| BE-API-17 | security | PASS | export_plan() refuses non-numeric id '' (path injection) |
| BE-LLM-01 | io | PASS | extract_json: plain object |
| BE-LLM-02 | io | PASS | extract_json: ```json fenced``` |
| BE-LLM-03 | io | PASS | extract_json: fenced without language |
| BE-LLM-04 | io | PASS | extract_json: prose around the JSON |
| BE-LLM-05 | io | PASS | extract_json: nested objects |
| BE-LLM-06 | io | PASS | extract_json: braces in prose before the JSON |
| BE-LLM-07 | io | PASS | extract_json: unicode and escaped newlines |
| BE-LLM-08 | robustness | PASS | extract_json rejects 'no json here' |
| BE-LLM-09 | robustness | PASS | extract_json rejects '' |
| BE-LLM-10 | robustness | PASS | extract_json rejects '{broken: json}' |
| BE-LLM-11 | robustness | PASS | extract_json rejects '{"a": 1' |
| BE-LLM-12 | robustness | PASS | extract_json rejects '][' |
| BE-LLM-13 | security | PASS | status() reports configured/model/host but never the key |
| BE-LLM-14 | robustness | PASS | status() reports not configured when .env lacks LLM settings |
| BE-LLM-15 | functional | PASS | chat() sends model, key header and returns the content |
| BE-LLM-16 | robustness | PASS | chat() reports an out-of-tokens reply clearly |
| BE-LLM-17 | robustness | PASS | chat() reports an empty reply |
| BE-LLM-18 | robustness | PASS | chat() retries 429 then succeeds |
| BE-LLM-19 | robustness | PASS | chat() does not retry a 400 error |
| BE-LLM-20 | robustness | PASS | chat() gives up after the retries on a 503 |
| BE-LLM-21 | robustness | PASS | chat() maps a network error to a VPN hint |
| BE-XLS-01 | functional | PASS | reads test cases from a normal workbook |
| BE-XLS-02 | io | PASS | finds the header row below a preamble |
| BE-XLS-03 | io | PASS | a header beyond row 15 is not found |
| BE-XLS-04 | io | PASS | header matching ignores case and extra spaces |
| BE-XLS-05 | io | PASS | rows without a test case id are skipped |
| BE-XLS-06 | io | PASS | non-numeric ids are dropped |
| BE-XLS-07 | io | PASS | float-looking ids such as 412001.0 are normalised |
| BE-XLS-08 | io | PASS | cell text is trimmed |
| BE-XLS-09 | io | PASS | blank header cells get generated column names |
| BE-XLS-10 | io | PASS | uses the first sheet that has the right header |
| BE-XLS-11 | robustness | PASS | workbook without the required columns is rejected with a clear message |
| BE-XLS-12 | robustness | PASS | unicode and long text survive |
| BE-XLS-13 | integration | PASS | a label-protected (OLE) workbook is routed through Excel |
| BE-XLS-14 | robustness | PASS | a corrupt .xlsx falls back to Excel and the failure is reported |
| BE-XLS-15 | robustness | PASS | an empty file is reported, not crashed on |
| BE-XLS-16 | robustness | PASS | a 3000-row workbook is read quickly |
| BE-TRE-01 | functional | PASS | refresh() caches the flat tree and reports counts |
| BE-TRE-02 | functional | PASS | projects() lists the sub-folders of the superset with plan and folder counts |
| BE-TRE-03 | io | PASS | projects() are sorted case-insensitively |
| BE-TRE-04 | io | PASS | plan_path(305002) -> 'Turin/PI-2026/Patch Testing' |
| BE-TRE-05 | io | PASS | plan_path(305007) -> 'Turin/PI-2026/RC' |
| BE-TRE-06 | io | PASS | plan_path(306003) -> 'Venice/Template' |
| BE-TRE-07 | io | PASS | plan_path(307001) -> 'Stones-Genoa/Release' |
| BE-TRE-08 | io | PASS | plan_path(123456) -> None |
| BE-TRE-09 | io | PASS | plan_name() returns the plan name or None |
| BE-TRE-10 | io | PASS | project_of_folder() resolves nested folders |
| BE-TRE-11 | robustness | PASS | a folder outside the superset has no project |
| BE-TRE-12 | functional | PASS | plans_under() returns plans with paths relative to the superset |
| BE-TRE-13 | robustness | PASS | plans_under() of an empty or unknown folder is empty |
| BE-TRE-14 | functional | PASS | folders_overview() respects the depth limit |
| BE-TRE-15 | io | PASS | folder_counts() counts plans and folders below a node |
| BE-TRE-16 | io | PASS | detect_projects('Which Quicklook plans exist for Venice?') |
| BE-TRE-17 | io | PASS | detect_projects('TurinPI-100B_Scoping_Patch3.xlsx') |
| BE-TRE-18 | io | PASS | detect_projects('genoa configs') |
| BE-TRE-19 | io | PASS | detect_projects('stones genoa') |
| BE-TRE-20 | io | PASS | detect_projects('TURIN') |
| BE-TRE-21 | io | PASS | detect_projects('compare venice and turin') |
| BE-TRE-22 | io | PASS | detect_projects('hello world') |
| BE-TRE-23 | io | PASS | detect_projects('') |
| BE-TRE-24 | io | PASS | detect_projects('the plan for all tests') |
| BE-TRE-25 | io | PASS | detect_projects('Venezia') |
| BE-TRE-26 | io | PASS | detect_projects with no project names returns nothing |
| BE-TRE-27 | robustness | PASS | an empty ATM2 tree is handled (no projects, no crash) |
| BE-TRE-28 | robustness | PASS | a corrupt tree cache is reported as unavailable |
| BE-TRE-29 | robustness | PASS | a cycle in the parent chain cannot hang path resolution |
| BE-TRE-30 | robustness | PASS | refresh() tolerates nodes with missing parent and name fields |
| BE-PLN-01 | functional | PASS | flatten_tree() uses the cached tree and returns paths |
| BE-PLN-02 | robustness | PASS | flatten_tree() falls back to the folder endpoint when no tree is cached |
| BE-PLN-03 | functional | PASS | scope_info() counts plans and the ones still to read |
| BE-PLN-04 | functional | PASS | scan_folder() reads every plan and reports errors |
| BE-PLN-05 | functional | PASS | a second scan reads only the failed plan again (finished plans are cached for good) |
| BE-PLN-06 | robustness | PASS | unfinished plans are re-read after the staleness window |
| BE-PLN-07 | io | PASS | scan_folder() reports progress up to the total |
| BE-PLN-08 | robustness | PASS | scan of a folder with no plans is harmless |
| BE-PLN-09 | robustness | PASS | an ATM2 outage during a scan is recorded per plan, not raised |
| BE-PLN-10 | functional | PASS | load_index() maps test case -> occurrences from cached plans |
| BE-PLN-11 | io | PASS | Excel filter: AMI row vs EDKII config |
| BE-PLN-12 | io | PASS | Excel filter: AMI row vs AMI config |
| BE-PLN-13 | io | PASS | Excel filter: AMI/EDKII row vs EDKII config |
| BE-PLN-14 | io | PASS | Excel filter: AMI/EDKII row vs AMI config |
| BE-PLN-15 | io | PASS | Excel filter: blank BIOS |
| BE-PLN-16 | io | PASS | Excel filter: unknown BIOS vendor |
| BE-PLN-17 | io | PASS | Excel filter: full-pop row vs 2 DPC |
| BE-PLN-18 | io | PASS | Excel filter: full-pop row vs Fully Populated |
| BE-PLN-19 | io | PASS | Excel filter: 1P row vs 2P platform |
| BE-PLN-20 | io | PASS | Excel filter: 2P row vs 1P platform |
| BE-PLN-21 | io | PASS | Excel filter: 1P,2P row vs either |
| BE-PLN-22 | io | PASS | Excel filter: named platform containing 1P |
| BE-PLN-23 | io | PASS | Excel filter: config is not a dict |
| BE-PLN-24 | io | PASS | Excel filter: config lacks the keys |
| BE-PLN-25 | io | PASS | Excel filter: no filters at all |
| BE-PLN-26 | functional | PASS | propose(newest) picks the configs of the newest finished plan (in-progress plans are ignored) |
| BE-PLN-27 | functional | PASS | propose(all) returns every distinct finished configuration, newest first |
| BE-PLN-28 | functional | PASS | a Closed plan counts as finished |
| BE-PLN-29 | io | PASS | a Drafted plan does not count: test case seen only there gets a note |
| BE-PLN-30 | functional | PASS | test case with no prior plan gets an explanatory note |
| BE-PLN-31 | io | PASS | a wider scope (whole Turin) finds more plans |
| BE-PLN-32 | io | PASS | path filter limits the plans considered |
| BE-PLN-33 | functional | PASS | Excel filter (BIOS + memory + platform) picks the best acceptable plan |
| BE-PLN-34 | functional | PASS | Excel filter 'AMI / EDKII' with 2P platform keeps the 2P config |
| BE-PLN-35 | functional | PASS | when the Excel filter rejects everything the note says so |
| BE-PLN-36 | io | PASS | plans are grouped by the chosen category column |
| BE-PLN-37 | io | PASS | an empty category becomes 'Unnamed' |
| BE-PLN-38 | io | PASS | the same test case twice in one category is one item with two Excel rows |
| BE-PLN-39 | robustness | PASS | propose() with no rows gives no plans |
| BE-PLN-40 | robustness | PASS | propose() fails clearly when a row has no numeric test case id |
| BE-PLN-41 | functional | PASS | build_payload() has the ATM2 create-plan shape |
| BE-PLN-42 | io | PASS | build_payload() keeps unselected configs out and counts tasks |
| BE-PLN-43 | io | PASS | build_payload() with nothing selected has zero tasks |
| BE-PLN-44 | robustness | PASS | build_payload() lists a test case once per configuration |
| BE-PLN-45 | io | PASS | build_payload() uses a custom description and keeps odd characters in names |
| BE-PLN-46 | io | PASS | existing_names(sub-folder '') -> ['Existing Plan'] |
| BE-PLN-47 | io | PASS | existing_names(sub-folder 'SubA') -> ['Dup In Sub'] |
| BE-PLN-48 | io | PASS | existing_names(sub-folder 'SubA/') -> ['Dup In Sub'] |
| BE-PLN-49 | io | PASS | existing_names(sub-folder 'Nope') -> [] |
| BE-PLN-50 | io | PASS | existing_names(sub-folder 'SubA/Deeper') -> [] |
| BE-RAG-01 | functional | PASS | corpus contains projects, folders, plans, test cases and configs |
| BE-RAG-02 | functional | PASS | unscanned plans are present by name and folder and marked 'details not indexed' |
| BE-RAG-03 | functional | PASS | scanned plans carry status, owner, release and configurations |
| BE-RAG-04 | io | PASS | a plan that failed to scan stays 'not indexed' |
| BE-RAG-05 | io | PASS | unfinished plans do not feed test case/config summaries |
| BE-RAG-06 | functional | PASS | exact plan id typed in the question is retrieved first |
| BE-RAG-07 | functional | PASS | exact test case id is retrieved (scoped to the preferred project) |
| BE-RAG-08 | functional | PASS | test case named in the question is found |
| BE-RAG-09 | functional | PASS | project preference: Venice question returns Venice plans first |
| BE-RAG-10 | functional | PASS | project preference: Turin question returns Turin plans first |
| BE-RAG-11 | io | PASS | project docs of other projects' scoped test cases do not leak into a Venice answer |
| BE-RAG-12 | robustness | PASS | unknown project preference is ignored |
| BE-RAG-13 | io | PASS | result size follows k |
| BE-RAG-14 | robustness | PASS | search tolerates odd query '' |
| BE-RAG-15 | robustness | PASS | search tolerates odd query '   ' |
| BE-RAG-16 | robustness | PASS | search tolerates odd query 'the of and' |
| BE-RAG-17 | robustness | PASS | search tolerates odd query '(*[ \\ ] ^$ ?+' |
| BE-RAG-18 | robustness | PASS | search tolerates odd query 'aaaaaaaaaaaaaaaaaa' |
| BE-RAG-19 | robustness | PASS | search tolerates odd query '\x00\u200b\ud83d\ude00 emoji and üñî' |
| BE-RAG-20 | robustness | PASS | search tolerates odd query '123456789012345678' |
| BE-RAG-21 | robustness | PASS | search tolerates odd query "'; DROP TABLE plan" |
| BE-RAG-22 | robustness | PASS | search tolerates odd query '<script>alert(1)</' |
| BE-RAG-23 | functional | PASS | status() summarises the index |
| BE-RAG-24 | io | PASS | render() caps a document's length |
| BE-RAG-25 | io | PASS | remember_names() stores sheet names only for unknown ids |
| BE-RAG-26 | functional | PASS | ensure_tc_meta() reads names from ATM2 for cached test cases and replaces sheet names |
| BE-RAG-27 | robustness | PASS | ensure_tc_meta() copes with ATM2 errors |
| BE-RAG-28 | robustness | PASS | a corrupt cached plan file is skipped by the index |
| BE-RAG-29 | io | PASS | the index is rebuilt after a new plan is scanned |
| BE-CHT-01 | io | PASS | detect_mode('What configurations were used for DDR?', auto) -> ask |
| BE-CHT-02 | io | PASS | detect_mode('Suggest the best configurations for my selected test cases.', auto) -> suggest |
| BE-CHT-03 | io | PASS | detect_mode('recommend EDKII only', auto) -> suggest |
| BE-CHT-04 | io | PASS | detect_mode('List all plans for Turin', auto) -> ask |
| BE-CHT-05 | io | PASS | detect_mode('show me the newest plan', auto) -> ask |
| BE-CHT-06 | io | PASS | detect_mode('add Windows to my tests', auto) -> suggest |
| BE-CHT-07 | io | PASS | detect_mode('Which test cases ran on Purico-1P with EDKII?', auto) -> ask |
| BE-CHT-08 | io | PASS | detect_mode('What should I use for MemEye?', auto) -> suggest |
| BE-CHT-09 | io | PASS | detect_mode('exclude Sorano', auto) -> suggest |
| BE-CHT-10 | io | PASS | detect_mode('hello', auto) -> ask |
| BE-CHT-11 | io | PASS | detect_mode('Configure these', auto) -> suggest |
| BE-CHT-12 | io | PASS | detect_mode('fewer configs please', auto) -> suggest |
| BE-CHT-13 | io | PASS | detect_mode('Did you drop plan 305001?', auto) -> ask |
| BE-CHT-14 | io | PASS | detect_mode('select the newest', auto) -> suggest |
| BE-CHT-15 | io | PASS | detect_mode('anything', suggest) -> suggest |
| BE-CHT-16 | io | PASS | detect_mode('suggest something', ask) -> ask |
| BE-CHT-17 | io | PASS | project preference named in the question |
| BE-CHT-18 | io | PASS | project preference named earlier in the conversation |
| BE-CHT-19 | io | PASS | project preference taken from the sheet name |
| BE-CHT-20 | io | PASS | project preference falls back to the scan folder's project |
| BE-CHT-21 | robustness | PASS | no tree cached: no project preference and no crash |
| BE-CHT-22 | functional | PASS | ask: returns a formatted answer with validated sources, project and follow-ups |
| BE-CHT-23 | io | PASS | ask: the prompt contains the project preference and Venice context |
| BE-CHT-24 | io | PASS | ask: conversation history is passed to the model |
| BE-CHT-25 | robustness | PASS | ask: non-JSON model output is shown as plain text, without sources |
| BE-CHT-26 | robustness | PASS | ask: a gateway failure raises LlmError (reported to the user) |
| BE-CHT-27 | robustness | PASS | ask: an empty question is refused without calling the model |
| BE-CHT-28 | io | PASS | ask: without any ATM2 history the user is told what to do |
| BE-CHT-29 | robustness | PASS | ask: a question with nothing relevant does not waste an LLM call |
| BE-CHT-30 | io | PASS | ask: the uploaded sheet's test cases are named in the context when the question says 'my' |
| BE-CHT-31 | io | PASS | known sheet names are remembered for test cases ATM2 has not described |
| BE-CHT-32 | io | PASS | _tidy keeps single line breaks |
| BE-CHT-33 | io | PASS | _tidy collapses 3+ blank lines to one blank line |
| BE-CHT-34 | io | PASS | _tidy trims trailing spaces and outer whitespace |
| BE-CHT-35 | io | PASS | _tidy of None is empty |
| BE-CHT-36 | io | PASS | _tidy clips very long text with an ellipsis |
| BE-CHT-37 | functional | PASS | suggest: returns a suggestion, never touches the plans, drops invented ids |
| BE-CHT-38 | io | PASS | suggest: the Excel requirement (AMI + Volcano 2P) is respected in what the model is shown |
| BE-CHT-39 | io | PASS | suggest: one request per test case |
| BE-CHT-40 | robustness | PASS | suggest: when the model picks nothing valid the newest fitting configs are used and the user is told |
| BE-CHT-41 | io | PASS | suggest: 'skip' requests may legitimately select nothing |
| BE-CHT-42 | io | PASS | suggest: a question from the model is passed on |
| BE-CHT-43 | robustness | PASS | suggest: ```json fenced``` model replies are accepted |
| BE-CHT-44 | robustness | PASS | suggest: one failed test case keeps its previous selection, others are still configured |
| BE-CHT-45 | robustness | PASS | suggest: if every request fails the error is raised |
| BE-CHT-46 | io | PASS | suggest: test cases without history are reported, not sent to the model |
| BE-CHT-47 | io | PASS | suggest without any plans explains what to do first |
| BE-CHT-48 | io | PASS | suggest: every suggested configuration id exists in ATM2 history |
| BE-CHT-49 | security | PASS | suggest: an audit line is written without secrets |
| API-01 | functional | PASS | GET / serves the page with security headers |
| API-02 | functional | PASS | static file /app.js served as text/javascript |
| API-03 | functional | PASS | static file /chat.js served as text/javascript |
| API-04 | functional | PASS | static file /theme.css served as text/css |
| API-05 | functional | PASS | static file /amd-logo.png served as image/png |
| API-06 | functional | PASS | static file /index.html served as text/html |
| API-07 | security | PASS | path traversal attempt '/../server.py' is refused |
| API-08 | security | PASS | path traversal attempt '/..%2fserver.py' is refused |
| API-09 | security | PASS | path traversal attempt '/%2e%2e/server.py' is refused |
| API-10 | security | PASS | path traversal attempt '/....//server.py' is refused |
| API-11 | security | PASS | path traversal attempt '/..\\server.py' is refused |
| API-12 | security | PASS | path traversal attempt '/static/../../.env' is refused |
| API-13 | security | PASS | path traversal attempt '/%2e%2e%2f.env' is refused |
| API-14 | security | PASS | path traversal attempt '/index.html%00.png' is refused |
| API-15 | functional | PASS | unknown path returns a JSON 404 |
| API-16 | functional | PASS | unknown POST path returns 404 |
| API-17 | security | PASS | a foreign Host header is refused (DNS-rebinding protection) |
| API-18 | functional | PASS | localhost host header is accepted |
| API-19 | security | PASS | POST without the X-Requested-With header is refused (CSRF) |
| API-20 | security | PASS | POST with a foreign Host is refused |
| API-21 | robustness | PASS | unsupported methods do not crash the server |
| API-22 | security | PASS | GET /api/settings returns public settings without the token |
| API-23 | functional | PASS | POST /api/settings saves and echoes the settings |
| API-24 | security | PASS | POST /api/settings rejects {"sourceFolderId": "abc"} |
| API-25 | security | PASS | POST /api/settings rejects {"spaceId": "1; DROP"} |
| API-26 | security | PASS | POST /api/settings rejects {"baseUrl": "javascript:alert(1)"} |
| API-27 | security | PASS | POST /api/settings rejects {"subFolder": "../../etc"} |
| API-28 | security | PASS | POST /api/settings rejects {"targetFolderId": "-1"} |
| API-29 | security | PASS | POST /api/settings rejects {"owner": "x", "supersetFolderId": "1.5"} |
| API-30 | functional | PASS | POST /api/test-connection reports success |
| API-31 | robustness | PASS | POST /api/test-connection reports ATM2 failures without raising |
| API-32 | robustness | PASS | invalid JSON body returns 400 (not a dropped connection) |
| API-33 | robustness | PASS | a JSON array instead of an object is a 400, not a 500 |
| API-34 | robustness | PASS | an oversized JSON body is refused |
| API-35 | robustness | PASS | a non-numeric Content-Length is refused |
| API-36 | security | PASS | GET /api/llm reports configuration without the key |
| API-37 | functional | PASS | GET /api/rag summarises the index |
| API-38 | functional | PASS | GET /api/tree lists projects, folders and the current scope's project |
| API-39 | functional | PASS | GET /api/cache counts the cached plans |
| API-40 | io | PASS | POST /api/tree/detect recognises a project in free text |
| API-41 | functional | PASS | POST /api/scope returns plan counts and the scan estimate |
| API-42 | robustness | PASS | POST /api/scope rejects {} |
| API-43 | robustness | PASS | POST /api/scope rejects {"folderId": "abc"} |
| API-44 | robustness | PASS | POST /api/scope rejects {"folderId": null} |
| API-45 | robustness | PASS | POST /api/scope rejects {"folderId": [1]} |
| API-46 | functional | PASS | POST /api/tree/refresh runs as a job and reports counts |
| API-47 | functional | PASS | upload of a valid workbook is parsed in a job |
| API-48 | security | PASS | upload of 'evil.exe' is refused |
| API-49 | security | PASS | upload of 'notes.txt' is refused |
| API-50 | security | PASS | upload of 'script.js' is refused |
| API-51 | security | PASS | upload of 'archive.xlsx.zip' is refused |
| API-52 | security | PASS | upload of 'noextension' is refused |
| API-53 | security | PASS | upload of 'x.html' is refused |
| API-54 | robustness | PASS | upload with an empty body is refused |
| API-55 | robustness | PASS | upload larger than 30 MB is refused with a readable error |
| API-56 | security | PASS | upload file name is sanitised (no path traversal) |
| API-57 | robustness | PASS | upload of a workbook without the required columns yields a job error |
| API-58 | robustness | PASS | upload of a corrupt file yields a job error (not a hung job) |
| API-59 | functional | PASS | POST /api/scan reads the configured source folder |
| API-60 | functional | PASS | POST /api/propose returns plans for selected rows |
| API-61 | robustness | PASS | POST /api/propose rejects {} |
| API-62 | robustness | PASS | POST /api/propose rejects {"rows": []} |
| API-63 | robustness | PASS | POST /api/propose rejects {"rows": "x", "categoryColumn": "A"} |
| API-64 | robustness | PASS | POST /api/propose rejects {"rows": [{"Test Case ID": "abc"}], "categoryColumn": "A"} |
| API-65 | functional | PASS | POST /api/propose honours strategy=all and excelFilter |
| API-66 | functional | PASS | POST /api/preview builds payloads and sends nothing to ATM2 |
| API-67 | robustness | PASS | POST /api/preview with a malformed plan is a 400 |
| API-68 | security | PASS | POST /api/create requires confirm=true |
| API-69 | robustness | PASS | POST /api/create requires an owner |
| API-70 | functional | PASS | POST /api/create creates the plans in the target folder with the right payload |
| API-71 | functional | PASS | create skips a plan whose name already exists in the target folder |
| API-72 | functional | PASS | create checks duplicates inside the chosen sub-folder |
| API-73 | robustness | PASS | two plans with the same name in one request are not both created |
| API-74 | robustness | PASS | create reports ATM2 permission errors per plan and continues |
| API-75 | io | PASS | create refuses a plan with no selected configuration |
| API-76 | robustness | PASS | create survives an ATM2 outage (every plan reported as failed) |
| API-77 | functional | PASS | POST /api/chat (question) runs as a job and returns a formatted answer |
| API-78 | functional | PASS | POST /api/chat (suggestion) returns a suggestion card payload |
| API-79 | robustness | PASS | chat with an empty message ends in a readable job error |
| API-80 | robustness | PASS | chat message is truncated to 2000 characters |
| API-81 | robustness | PASS | chat history entries that are not objects return 400, not 500 |
| API-82 | robustness | PASS | chat 'plans' must be a list |
| API-83 | robustness | PASS | chat with a model failure ends in a job error mentioning the gateway |
| API-84 | functional | PASS | POST /api/llm/test reports success and seconds |
| API-85 | robustness | PASS | POST /api/llm/test reports gateway errors without raising |
| API-86 | functional | PASS | POST /api/llm/configure runs the suggestion pipeline |
| API-87 | robustness | PASS | POST /api/llm/configure rejects an empty plan list |
| API-88 | functional | PASS | POST /api/rag/index runs a job |
| API-89 | functional | PASS | unknown job id returns 404 |
| API-90 | security | PASS | job errors never contain the ATM2 token or LLM key |
| API-91 | robustness | PASS | 30 parallel GET requests all succeed |
| API-92 | robustness | PASS | several chat jobs in parallel do not mix up results |
| API-93 | robustness | PASS | the server still answers while a slow scan runs |
| API-94 | functional | PASS | job progress is exposed while running |
| API-X-01 | functional | PASS | static files are served when a query string is present |
| API-X-02 | robustness | PASS | GET /api/job/ with an empty id is a 404 |
| API-X-03 | robustness | PASS | an invalid chat 'mode' is treated as automatic |
| API-X-04 | robustness | PASS | punctuation-only chat input is answered without calling the model |
| API-X-05 | robustness | PASS | chat with emoji and non-latin text does not break the pipeline |
| API-X-06 | functional | PASS | a follow-up without a project keeps the project of the conversation |
| API-X-07 | robustness | PASS | a plan without a name is rejected before ATM2 is called |
| API-X-08 | io | PASS | plan names are trimmed before they are sent |
| API-X-09 | robustness | PASS | the in-memory job registry stays bounded |
| API-X-10 | functional | PASS | settings saved in two steps keep both changes |
| BE-EXC-01 | functional | PASS | all_plans() and plans_under(superset) leave out the generated-plans folder |
| BE-EXC-02 | functional | PASS | the generated-plans folder is not offered as a project |
| BE-EXC-03 | functional | PASS | folders_overview() hides the generated folder and its sub-folders |
| BE-EXC-04 | functional | PASS | scanning the generated-plans folder itself finds no plans |
| BE-EXC-05 | io | PASS | excluded_ids() follows the configured target folder |
| BE-EXC-06 | functional | PASS | scanning the whole superset never reads generated plans |
| BE-EXC-07 | functional | PASS | the plan list excludes generated plans even when they were cached earlier |
| BE-EXC-08 | functional | PASS | generated plans do not become documents or feed configuration summaries |
| BE-EXC-09 | io | PASS | retrieval does not return generated plans |
| BE-EXC-10 | functional | PASS | the newest-plan choice ignores generated plans (they are newer than every real plan) |
| BE-EXC-11 | io | PASS | the assistant's suggestion catalog ignores generated plans |
| BE-EXC-12 | functional | PASS | HTTP: /api/tree and /api/scope leave the generated folder out |
| UI-LOAD-01 | ui | PASS | page loads with title, AMD logo and the four steps |
| UI-LOAD-02 | ui | PASS | settings fields are filled from the server |
| UI-LOAD-03 | ui | PASS | connection chip turns green when ATM2 answers |
| UI-LOAD-04 | ui | PASS | token hint names the source and user but never shows the token |
| UI-LOAD-05 | ui | PASS | scope picker lists the projects with plan counts |
| UI-LOAD-06 | ui | PASS | the project of the current scan folder is preselected |
| UI-LOAD-07 | ui | PASS | folder list starts with 'Whole project' and has no blank labels |
| UI-LOAD-08 | ui | PASS | scope info shows plan and unread counts without '0 min' |
| UI-LOAD-09 | ui | PASS | structure summary and cache info are shown |
| UI-LOAD-10 | ui | PASS | light-blue theme variables and header are present |
| UI-LOAD-11 | ui | PASS | assistant chip shows the configured model |
| UI-SET-01 | ui | PASS | Save and test connection reports success |
| UI-SET-02 | ui | PASS | a non-numeric folder id is rejected and not saved |
| UI-SET-03 | ui | PASS | unsaved changes block scanning |
| UI-SET-04 | ui | PASS | ATM2 being unreachable is explained and the chip turns red |
| UI-SET-05 | ui | PASS | a sub-folder with '..' is refused |
| UI-SET-06 | ui | PASS | saved settings survive a reload |
| UI-SET-07 | ui | PASS | a token typed into the page is cleared from the field after saving |
| UI-UP-01 | ui | PASS | uploading the sample workbook lists its test cases |
| UI-UP-02 | ui | PASS | the plan-name column is guessed |
| UI-UP-03 | ui | PASS | nothing is selected after upload and the search button is disabled |
| UI-UP-04 | ui | PASS | Select visible selects every row and enables the search button |
| UI-UP-05 | ui | PASS | the row filter hides non-matching rows |
| UI-UP-06 | ui | PASS | Select visible only selects the filtered rows |
| UI-UP-07 | ui | PASS | Clear selection empties the selection |
| UI-UP-08 | ui | PASS | select by names or IDs reports the ones not found |
| UI-UP-09 | ui | PASS | ticking a single row toggles the selection |
| UI-UP-10 | ui | PASS | a wrong file type is rejected with a clear message |
| UI-UP-11 | ui | PASS | a workbook without the required columns gives a clear message |
| UI-UP-12 | ui | PASS | the project is recognised from the sheet name |
| UI-UP-13 | ui | PASS | HTML in cells is shown as text and never executed |
| UI-UP-14 | ui | PASS | uploading a second workbook replaces the first and hides step 4 |
| UI-SCP-01 | ui | PASS | choosing another project switches the scope to the whole project and saves it |
| UI-SCP-02 | ui | PASS | the folder filter narrows the folder list |
| UI-SCP-03 | ui | PASS | choosing a folder saves it as the scan scope |
| UI-SCP-04 | ui | PASS | Refresh ATM2 structure re-reads the folder tree |
| UI-SCP-05 | ui | PASS | Scan this folder reports the result and updates the cache info |
| UI-SCP-06 | ui | PASS | the scan progress bar is shown while the scan runs and hidden afterwards |
| UI-REV-01 | ui | PASS | the search creates one card per category with counts |
| UI-REV-02 | ui | PASS | a test case without history shows an explanatory note |
| UI-REV-03 | ui | PASS | each configuration shows the plan and folder it came from |
| UI-REV-04 | ui | PASS | unticking a configuration updates the counts and the preview |
| UI-REV-05 | ui | PASS | an edited plan name is used and Preview sends nothing |
| UI-REV-06 | ui | PASS | 'every distinct configuration' lists more configurations |
| UI-REV-07 | ui | PASS | the Excel-columns filter narrows the configurations |
| UI-REV-08 | ui | PASS | a path filter without matches explains why |
| UI-REV-09 | ui | PASS | create asks for confirmation; cancelling creates nothing |
| UI-REV-10 | ui | PASS | create makes the plans and lists their new IDs |
| UI-REV-11 | ui | PASS | creating with nothing selected is refused |
| UI-REV-12 | ui | PASS | a duplicate plan name is reported for that plan only |
| UI-REV-13 | ui | PASS | a permission error from ATM2 is shown next to the plan |
| UI-REV-14 | ui | PASS | create with unsaved settings is blocked |
| UI-REV-15 | ui | PASS | a plan with an empty name is skipped in the create request |
| UI-CHT-01 | ui | PASS | the assistant button opens the dock with a welcome message |
| UI-CHT-02 | ui | PASS | the dock shows the ATM2 structure summary |
| UI-CHT-03 | ui | PASS | the close button and Escape close the dock |
| UI-CHT-04 | ui | PASS | an example chip asks a question and the answer is formatted |
| UI-CHT-05 | ui | PASS | at most three follow-up buttons are offered and clicking one asks it |
| UI-CHT-06 | ui | PASS | Enter sends, Shift+Enter does not |
| UI-CHT-07 | ui | PASS | blank messages are not sent |
| UI-CHT-08 | ui | PASS | the user's message is shown as typed (HTML is not interpreted) |
| UI-CHT-09 | ui | PASS | model output containing HTML or scripts is shown as plain text |
| UI-CHT-10 | ui | PASS | a gateway failure shows a readable message in the chat |
| UI-CHT-11 | ui | PASS | the send button is disabled while an answer is pending |
| UI-CHT-12 | ui | PASS | Test LLM connection reports success |
| UI-CHT-13 | ui | PASS | Test LLM connection reports a failing gateway |
| UI-CHT-14 | ui | PASS | asking for suggestions shows a card; Ignore leaves the plans untouched |
| UI-CHT-15 | ui | PASS | Apply replaces the plans with the suggestion and shows the reasons |
| UI-CHT-16 | ui | PASS | asking for suggestions before choosing test cases explains what to do |
| UI-CHT-17 | ui | PASS | the conversation is kept and sent with follow-up questions |
| UI-CHT-18 | ui | PASS | the dock fits a narrow (phone-width) screen |
| UI-CHT-19 | ui | PASS | a question about an unknown project falls back to the scan folder's project |
| UI-CHT-20 | ui | PASS | the project named in a question overrides the scan folder |
| UI-FMT-01 | io | PASS | headline, bullet and sub-bullet |
| UI-FMT-02 | io | PASS | flat run-on bullets are split into lines |
| UI-FMT-03 | io | PASS | Note: line gets its own style |
| UI-FMT-04 | io | PASS | empty text renders nothing |
| UI-FMT-05 | io | PASS | unmatched ** stays as text |
| UI-FMT-06 | io | PASS | inline code and bold together |
| UI-FMT-07 | io | PASS | HTML is text, not elements |
| UI-FMT-08 | io | PASS | numbered items become bullets |
| UI-FMT-09 | io | PASS | blank lines are skipped |
| UI-FMT-10 | io | PASS | tab indent is a sub-bullet |
| UI-FMT-11 | io | PASS | deep indent is capped at level 2 |
| UI-FMT-12 | io | PASS | a 5000-character line is kept whole |
| UI-FMT-13 | io | PASS | bullet character is accepted |
| UI-FMT-14 | io | PASS | a negative number is not a bullet |
| UI-FMT-15 | io | PASS | non-string input does not throw |
| UI-FMT-16 | io | PASS | emoji and CJK text survive |
| UI-A11Y-01 | ui | PASS | every image has alt text and the page declares a language |
| UI-A11Y-02 | ui | PASS | every visible control has an accessible name |
| UI-A11Y-03 | ui | PASS | the assistant dock is a labelled dialog and the FAB has a name |
| UI-A11Y-04 | ui | PASS | the drop zone is reachable by keyboard |
| UI-ROB-01 | ui | PASS | the page works at tablet width without horizontal overflow |
| UI-ROB-02 | ui | PASS | the server being down gives a clear message (not a blank page) |
| UI-ROB-03 | ui | PASS | no uncaught JavaScript errors occurred during the whole UI run |
| LIVE-01 | integration | PASS | real server serves the page |
| LIVE-02 | integration | PASS | real settings: token present but never returned |
| LIVE-03 | integration | PASS | real ATM2 connection test succeeds (VPN) |
| LIVE-04 | integration | PASS | real ATM2 structure is cached: 16 projects, ~30K plans |
| LIVE-05 | integration | PASS | real scope info for the configured folder is consistent |
| LIVE-06 | integration | PASS | real RAG index covers the whole superset by name |
| LIVE-07 | integration | PASS | real LLM is configured (key hidden) |
| LIVE-08 | integration | PASS | real propose + preview for a cached test case (nothing is sent) |
| LIVE-09 | security | PASS | real create without confirmation is refused |
| LIVE-10 | integration | PASS | real LLM answers the Breithorn history question in the new layout |
