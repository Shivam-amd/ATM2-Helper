# ATM2 Helper - one-page handout

**What it is:** a local web tool that turns an Excel scoping sheet into ATM2 test plans, reusing configurations from earlier finished plans, with an AI assistant for ATM2 history questions. Start it with `Start-ATM2-Helper.bat`; open `http://127.0.0.1:8765/`.

## How it works
1. **Connect** - ATM2 URL, space, superset folder (Standalone Test Plans), target folder (GeneratedTP), owner. Token from `.env`.
2. **Upload** the scoping sheet (needs `Test Case` and `Test Case ID` columns); tick rows or paste names/IDs.
3. **Find configurations** - choose project, then release folder; scan it; the tool proposes configurations per test case (newest finished plan, or all distinct; optional filters from the sheet's BIOS Type, Memory Configuration, Platforms).
4. **Review and create** - untick, rename, **Preview** (sends nothing), then **Create** (Manual, Drafted plans in the target folder).

## Key capabilities
- Reads the whole ATM2 structure (about 30,000 plans, 15 projects) in about 20 s; project recognised from the sheet name.
- Only finished (Completed or Closed) plans count as history; the GeneratedTP output folder is excluded.
- **Ask ATM2** assistant: history questions with sources, project-aware answers, readable layout; **suggest mode** with reasons, Apply or Ignore.
- Safe by design: confirmation before creating, duplicate and empty-plan checks, localhost only, token never shown.

## Typical use cases
| Use case | Benefit |
|---|---|
| Build a release plan set from the scoping sheet | Hours to minutes, consistent configurations |
| Repeat last release's coverage | Reuses proven configurations |
| Apply sheet constraints (AMI/EDKII, full-pop, 1P/2P) | Fewer manual mistakes |
| "What did we run last time?" | Instant history |
| Compare projects, find plans and folders | One search across all projects |
| Dry-run before creating | No surprises in ATM2 |
| Onboarding | Learn how plans were configured |

## Example questions for the assistant
- "Can you share the last 5 history of the DDR Training Retry Count test case for Breithorn?"
- "Which Quicklook plans exist for Venice and which folders are they in?"
- "Suggest the best configurations for my selected test cases."

## Good to know
- Plan details (configurations, status, owner) exist only for **scanned folders**; scan a release folder (about 1.5 plans/s), not a whole project.
- LLM answers can take 30 s to a few minutes; AI inferences are labelled "please check".
- Needs VPN and a token with `TestPlanAdmin` to create plans.

## Quality
470 automated tests (backend, HTTP API, browser UI, live read-only) all passing; details in `TEST-REPORT.md`.

## Next steps under discussion
Faster answers (no-LLM answers, streaming), updating existing plans, auto-scan of the latest release folder, shared team deployment.

**Contact / owner:** ______________________   **Docs:** `README.md`, `TEST-REPORT.md`
