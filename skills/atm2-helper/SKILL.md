---
name: atm2-helper
description: Operate the ATM2 Helper tool, a local web app that turns an Excel scoping sheet into ATM2 test plans using configurations from earlier finished plans, with an AI assistant for ATM2 history questions. Use to create ATM2 test plans from a scoping sheet, find which configurations earlier plans used for a test case, answer questions about plan history by project, folder, plan, test case or configuration, scan a release folder, or run, test and troubleshoot the tool.
license: "Copyright © Advanced Micro Devices, Inc., or its affiliates. All rights reserved. Portions of this content consists of AI generated content."
metadata:
  author: skumar22
  version: "1.0.0"
  category: testing
  tags:
  - atm2
  - test-plans
  - excel
  - rag
  - sustaining
compatibility:
  universal: true
---
# ATM2 Helper

Local web tool (`http://127.0.0.1:8765/`) for Sustaining Programs. It reads a scoping sheet, finds configurations in earlier finished ATM2 plans, creates new Manual/Drafted plans after the user confirms, and answers questions about ATM2 history.

This skill describes how to operate the tool. The tool itself lives in the **ATM2-Helper project folder** (the folder that contains `ui/server.py`, for example `C:\Users\<ntid>\Documents\ATM2-Helper`). If the user has not said where it is, ask once.

## When to use this skill
- "Create test plans from this scoping sheet" / "set up the Turin Patch 3 plans".
- "What configurations did plan or test case X use?", "last 5 runs of test case Y for project Z", "which Quicklook plans exist for Venice?".
- "Scan this release folder", "refresh the ATM2 structure", "why does the assistant say details are not indexed?".
- Running, testing or fixing the tool.

## Instructions

### Step 1: Prepare (once)
1. Connect to the VPN. Use Python 3.12 or newer (standard library only; `openpyxl` is optional).
2. Create `.env` in the project folder. Never print, log or commit its values.
   ```env
   ATM_API_KEY=<ATM2 bearer token; TestPlanAdmin is needed to create plans>
   ATM_API_URL=https://atm/atmserver          # optional
   ATM_SPACE_ID=108                           # optional (ESE BIOS SQA)
   LLM_BASE_URL=https://llm-api.amd.com/OnPrem
   LLM_API_KEY=<gateway key>
   LLM_MODEL=GPT-oss-120B
   ```
3. Start the tool with `Start-ATM2-Helper.bat`, or `python ui\server.py` (add `--no-browser` to skip opening a page). Keep the window open.

### Step 2: Create plans from a scoping sheet
1. **Connection and destination**: base URL, space 108, superset folder 66744 (Standalone Test Plans, the parent of all projects), target folder 812955 (GeneratedTP), optional new sub-folder, owner. Click Save and test connection.
2. **Upload** the sheet (`.xlsx`, `.xlsm`, `.xls`) with `Test Case` and `Test Case ID` headers. Select rows by tick box, filter, or by pasting names or IDs. Plan names come from a chosen column (default `IP Domain Category`).
3. **Find configurations**: pick the project, then the release folder to learn from (for example `PI-2026/Patch Testing`). Scan the folder. Choose "newest finished plan" or "every distinct configuration". Optional: folder-path filter, and the Excel-column filter (BIOS Type, Memory Configuration, Platforms 1P/2P).
4. **Review and create**: untick configurations, rename plans, click **Preview** (sends nothing), then **Create** after the user confirms.

### Step 3: Answer history questions
Open **Ask ATM2** (bottom right). The assistant retrieves from the cached structure of about 30,000 plans plus the details of scanned folders, and prefers the project named in the question, then the conversation, then the sheet name, then the scan folder's project. Answers have a headline, bullets and sources. Simple lookups (the last N plans of one test case, the configurations or test cases of one plan ID) are answered directly from the cache without an LLM call (`ui/lookup.py`); everything else goes through retrieval and the LLM. If details were not scanned the assistant says so: scan that release folder first.

### Step 4: Use suggest mode when asked
Requests such as "suggest EDKII only" produce a suggestion card. The user presses **Apply** or **Ignore**. Only configuration IDs found in ATM2 history are accepted; values the sheet does not state are shown as "AI inference (please check)".

## Rules
- **Never create plans without the user's explicit confirmation.** Always Preview first. Do not call `/api/create` for testing; the test suites use a fake ATM2.
- The target folder (GeneratedTP) is never history: it is excluded from scans, search and configuration choices.
- Only Completed or Closed plans count as finished history.
- Scan release folders, not whole large projects (Turin has about 10,000 plans, roughly two hours at about 1.5 plans per second).
- The LLM gateway is slow (30 s to several minutes). Do not retry in a loop.
- Sub-folder names use letters, digits, space, `_ - .`, with single `/` between names and no `..`.

## Examples
- "Can you share the last 5 history of the test DDR Training Retry Count for Breithorn" -> ask in the assistant; expect a headline, one bullet per plan, indented configurations, a Note line if fewer than 5 exist.
- "Which Quicklook plans exist for Venice and which folders are they in?" -> answered from names and folders even when Venice was not scanned.
- "Suggest the best configurations for my selected test cases." -> suggestion card, nothing changes until Apply.

## Commands
```powershell
python ui\server.py                              # run the tool
python tests\run_all.py --out final              # backend + HTTP API tests (about 10 s; fake ATM2 and LLM)
python tests\run_all.py --live-only --out live   # read-only checks against the running app, ATM2 and LLM (VPN, about 2 min)
python tests\ui_server.py                        # then open http://127.0.0.1:8798/_uitest.html for the browser UI suite
python tests\make_report.py                      # rebuild TEST-REPORT.md
```

## References
- [Troubleshooting](references/troubleshooting.md)
- [Repository map and ATM2 facts](references/repository-map.md)
