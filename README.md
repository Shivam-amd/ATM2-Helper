# ATM2 Helper

This project stores the ATM2 custom agent instructions, configuration, and local audit log for test-plan creation workflows.

## Files

- `atm2-config.json` — local ATM2 connection settings
- `atm2-test-plan.agent.md` — custom agent instructions for creating and updating ATM2 test plans
- `logs/atm2-test-plan-agent.log` — audit log of searches and selection decisions
- `scripts/load-atm2-config.ps1` — helper script to read the config file
- `scripts/validate-atm2-config.ps1` — validates the local ATM2 config before use
- `scripts/search-prior-test-plans.ps1` — helper to inspect the Excel `Test Case` list and prepare historical search inputs
- `scripts/build-new-test-plan.ps1` — helper to build a new test-plan JSON template from the selected historical configuration
- `scripts/run-atm2-helper.ps1` — end-to-end entry point for config validation and plan-template preparation
- `scripts/run-one-click.ps1` — convenience script for a single command workflow
- `scripts/call-atm2-export.ps1` — connector stub for the export endpoint pattern
- `scripts/call-atm2-create-plan.ps1` — connector stub for the create-plan endpoint pattern
- `Start-ATM2-Helper.bat` — launches the web UI (see below)
- `ui/` — the web UI (Python standard library only; `server.py`, `atm.py`, `planner.py`, `excel_reader.py`, `static/`)

## Web UI (recommended)

Double-click `Start-ATM2-Helper.bat` (or run `python ui\server.py`). The browser opens at `http://127.0.0.1:8765/`. Keep the window open while you work.

1. **Connection and destination** — base URL, space, the **superset folder** that holds all projects (66744, "Standalone Test Plans"), the target folder (e.g. GeneratedTP 812955), an optional new sub-folder name and the owner. The token is read from `ATM_API_KEY` in `.env`; a token typed into the page is kept in memory only.
2. **Upload the Excel sheet** — needs a header row with `Test Case` and `Test Case ID`. All columns are shown; tick the rows you want, or paste test case names/IDs to select them. Plan names come from a column you choose (default `IP Domain Category`). Label-protected workbooks are opened through Excel (read-only) and can take a few minutes.
3. **Find configurations** — ATM2 is organised by project (Turin, Venice, Stones-Genoa, ...), each with its own folders. The page reads the whole structure of the superset folder once (about 30,000 plans, ~20 s, cached in `ui/cache/tree.json`; use "Refresh ATM2 structure" to update it). Pick the **project**, then the **folder to learn from** (for example `PI-2026/Patch Testing`); the page shows how many plans it holds and how long reading the unread ones will take. **Scan this folder** reads the configurations of those plans (cached in `ui/cache/plans`; finished plans are never read again). Then it proposes configurations per test case: the newest finished plan that has it, or every distinct configuration, optionally limited to folder paths containing some text and/or filtered by the Excel BIOS Type, Memory Configuration and Platforms columns. The project is recognised from the sheet name (for example `TurinPI-100B_...` selects Turin).
4. **Review and create** — untick configurations, rename plans, preview the exact request (nothing is sent), then create. Plans are created as Manual and Drafted, assigned to the owner, and a plan whose name already exists in the target folder is skipped.

### ATM2 assistant (chat over ATM2 history)

The **Ask ATM2** button (bottom right of every page) opens a chat bot that answers questions from your ATM2 plan history and can suggest configurations. It uses the AMD on-premises LLM gateway configured in `.env`:

```env
LLM_BASE_URL=https://llm-api.amd.com/OnPrem
LLM_API_KEY=<gateway key>        # sent as the Ocp-Apim-Subscription-Key header, never shown in the browser
LLM_MODEL=GPT-oss-120B
```

**Answering questions (retrieval-augmented).** The assistant knows the whole superset in two layers: (1) the **structure** of every project, folder and plan (names and folder paths of all ~30,000 plans, from the cached tree), and (2) the **details** (test cases, configurations, status, owner, release) of the plans you have scanned in step 3, plus the names, priority and area of their test cases (read from ATM2 once, cached in `ui/cache/testcases.json`). Each question is matched (BM25 text search; plan, folder, test case and configuration IDs typed in the question are always retrieved) against documents describing projects, folders, plans, test cases and configurations. Only the best matches are given to the model, which is told to answer from them alone. The "Sources" tags under an answer are the retrieved documents it used (hover for the title); a source the model cites that was not retrieved is discarded.

**Project preference.** The assistant prefers the project being asked about: the project named in the question (e.g. "Turin", "Venice-SP8"), else one named earlier in the conversation, else the one in the uploaded sheet's name, else the project of the folder you are learning from. Documents of that project are ranked first and other projects are demoted (test case and configuration summaries are built per project), and each answer says which project it preferred and why. If a project's details have not been scanned, the assistant says so and answers from folder and plan names only. Examples: "Which platforms and BIOS types did the Quicklook plans use in the Patch-3 release of Turin?", "What configurations were used for DDR MemEye Margin?", "Tell me about plan 293309", "Which Quicklook plans exist for Venice?". If the history does not contain the answer, it says so.

**Suggesting, never deciding.** Requests such as "suggest the best configurations for my tests", "use EDKII only" or "keep it compact" produce a **suggestion card**: for each test case the proposed configurations, the reasoning, and any value the Excel does not state that was inferred from earlier plans (shown as "AI inference (please check)"). Nothing in your plans changes until you press **Apply to my plans**; **Ignore** discards it. Suggestions need test cases from step 3 and only use configuration IDs that exist in ATM2 history (anything else is dropped and reported). You can also tick "Ask the AI assistant for a suggestion after the search" in step 3 to get one automatically.

- The chat keeps the conversation, so you can refine ("only 2P", "now add Sorano") or ask follow-up questions; suggested follow-up questions appear as buttons.
- Answers are laid out for quick reading: a bold headline, one bullet per plan or item, indented sub-bullets for configurations, and a short "Note:" line when something is missing.
- The gateway model is slow (about 1-2 minutes per answer; suggestions run one request per test case in parallel), and the chat shows progress while it works.
- Use **Test LLM connection** in the chat header to check the gateway.
- The assistant never writes to ATM2. Creating plans still needs your confirmation. Suggestion requests and the chosen IDs are logged to `logs/atm2-ui-llm.log` (no tokens and no Excel contents).
- Files: `ui/rag.py` (index and retrieval), `ui/atmtree.py` (project/folder structure), `ui/chat.py` (question/suggestion handling), `ui/assistant.py` (per-test-case suggestions), `ui/llm.py` (gateway client).

The server listens on localhost only and rejects requests from other sites. Uploaded workbooks are deleted after they are read. It needs network/VPN access to ATM2 and a token with the `TestPlanAdmin` permission to create plans.

**Generated plans are not history.** The target folder (GeneratedTP, 812955) is excluded everywhere: it is not listed as a project, its plans are never scanned or indexed, and their configurations are never proposed or suggested. If you change the target folder in step 1, the exclusion follows it.

## Tests

`tests/` holds the automated suites; the latest results are in `TEST-REPORT.md`. They never write to ATM2 and never touch your real settings or caches (a fake ATM2 and a fake LLM are used, and files go to a temporary folder).

```powershell
python tests\run_all.py --out final            # backend + HTTP API tests (about 10 seconds)
python tests\run_all.py --live-only --out live # read-only checks against the running app, ATM2 and LLM (needs VPN)
python tests\ui_server.py                      # then open http://127.0.0.1:8798/_uitest.html (browser UI tests, 2-3 minutes)
python tests\make_report.py                    # rebuild TEST-REPORT.md from tests\results\*.json
```

## Configuration

Update `atm2-config.json` with your real ATM2 bearer token and environment values.

Example:

```json
{
  "atm2": {
    "apiToken": "<paste-your-atm2-bearer-token-here>",
    "baseUrl": "https://atm/atmserver",
    "spaceId": 108,
    "spaceName": "ESE BIOS SQA",
    "folderPath": "Coverage Maps/Test Plans",
    "quickLookPlanId": 302769
  }
}
```

## Important

- Do not commit the real bearer token to source control.
- Keep this file local to your machine.
- Use the same canonical ATM base URL across `.env` and `atm2-config.json`.
- The Bearer token belongs in the `Authorization` header, not in the URL.
- Use it for dev/test workflow only unless your team has a secure config mechanism.

## Usage

### Validate config

```powershell
.\scripts\validate-atm2-config.ps1
```

### Load config

```powershell
.\scripts\load-atm2-config.ps1
```

### Prepare Excel test case list

```powershell
.\scripts\search-prior-test-plans.ps1 -ExcelPath "C:\path\to\testcases.xlsx"
```

### Build a new-plan payload template

```powershell
.\scripts\build-new-test-plan.ps1 -NewPlanName "My New ATM2 Test Plan" -TestCases @("TC-001","TC-002")
```

### Run the full helper flow

```powershell
.\scripts\run-atm2-helper.ps1 -ExcelPath "C:\path\to\testcases.xlsx" -NewPlanName "My New ATM2 Test Plan"
```

### Run the one-click helper

```powershell
.\scripts\run-one-click.ps1 -ExcelPath "C:\path\to\testcases.xlsx" -NewPlanName "My New ATM2 Test Plan"
```

### Export template stub

```powershell
.\scripts\call-atm2-export.ps1 -SpaceId 108 -TestPlanId 302769
```

### Create-plan template stub

```powershell
.\scripts\call-atm2-create-plan.ps1 -SpaceId 108 -PlanPayloadPath ".\generated-new-plan-template.json"
```

## ATM MCP Server setup

Prefer the ATM MCP Server for live reads and validation when it is available in your environment. This gives the agent direct access to the supported ATM2 MCP tools instead of hand-rolled REST calls.

Add the server configuration in your MCP client, for example in VS Code at `%APPDATA%\Code\User\mcp.json`:

```json
{
  "mcpServers": {
    "atm2": {
      "type": "http",
      "url": "https://dvue-atm2mcpagent-wapp.dvue-itapps-asev3.appserviceenvironment.net/mcp/atm2",
      "headers": {
        "Authorization": "Bearer {bearerToken}"
      }
    },
    "ATM2Production": {
      "type": "http",
      "url": "https://atm-mcp.amd.com/mcp/atm2",
      "headers": {
        "Authorization": "Bearer {bearerToken}"
      }
    }
  }
}
```

Use the environment that matches your target ATM deployment and keep the bearer token out of source control. If the server is not available, the repository's PowerShell helper scripts remain the fallback workflow.

## Notes

The workflow is designed to:

- read Excel test cases from the `Test Case` column
- find similar historical plans
- compare the latest valid config used for those tests
- apply the matching configuration to a new ATM2 plan
- log the selection trail
- prefer ATM MCP tools for live data retrieval when the environment is reachable

This project does not yet contain the final live ATM2 endpoint because the actual API base URL is still environment-specific. The scripts are intentionally structured to support that final integration once you confirm the real ATM2 REST root.
