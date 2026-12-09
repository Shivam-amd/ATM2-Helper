# ATM2 Helper - Review Meeting Slide Outline

Suggested length: 25-30 minutes (10 slides plus a live demo). Each slide has the on-slide points and speaker notes.

---

## Slide 1 - Title
**ATM2 Helper: from scoping sheet to ATM2 test plans**
Sustaining Programs - tool review

*Notes:* One sentence: "A local tool that turns our Excel scoping sheet into ATM2 test plans using what we already ran before, with an AI assistant that answers questions about ATM2 history."

---

## Slide 2 - The problem
- Each release needs many test plans configured by hand.
- Finding "what configuration did we use last time?" means browsing a tree of about 30,000 plans in 15 projects.
- Constraints in the sheet (AMI/EDKII BIOS, full-pop, 1P/2P) must be matched by eye.
- Risk of inconsistent or missed configurations; slow onboarding.

*Notes:* Use the Turin Patch 3 example: 6 test cases, each needing a configuration lookup across earlier plans.

---

## Slide 3 - What the tool does (one picture)
Excel scoping sheet -> pick project and release folder -> find configurations from finished plans -> review -> create plans in ATM2.
Side panel: **Ask ATM2** assistant for history questions and suggestions.

*Notes:* Draw the 4 steps as a flow. Stress "you stay in control: nothing is created without confirmation".

---

## Slide 4 - Capability: intake and scope
- Upload .xlsx / .xlsm / .xls; label-protected workbooks open through Excel.
- Header row detected automatically (`Test Case`, `Test Case ID`), tolerant of preamble rows and spelling.
- Select rows by tick box, filter, or by pasting names/IDs.
- Whole ATM2 structure read in about 20 s and cached; pick project, then release folder.
- Project recognised from the sheet name (`TurinPI-100B...` selects Turin).
- GeneratedTP (test output folder) is never treated as history.

---

## Slide 5 - Capability: finding configurations
- Newest finished plan that has the test case, or every distinct configuration.
- Optional folder-path filter (for example "Patch-3").
- Optional use of Excel columns: BIOS Type, Memory Configuration, Platforms (1P/2P).
- Finished = Completed or Closed; in-progress and drafted plans are ignored.
- Test cases with no history get an explanatory note.
- Plan details are scanned per folder (about 1.5 plans/s) and cached; finished plans are never re-read.

---

## Slide 6 - Capability: review and create safely
- Untick configurations, rename plans; counts update live.
- **Preview** shows the exact request and sends nothing.
- Create makes Manual, Drafted plans assigned to the owner, in the target folder (optional new sub-folder).
- Skips duplicates (including within one request) and plans with no selection; one failure does not stop the rest.
- Confirmation is required in the UI and on the server.

---

## Slide 7 - Capability: the ATM2 assistant
- Answers history questions, for example "last 5 runs of DDR Training Retry Count", "which Quicklook plans exist for Venice".
- Retrieval over projects, folders, plans, test cases and configurations; prefers the project you asked about.
- Readable answers: headline, bullets, sub-bullets, source tags, follow-up buttons.
- Honest about gaps: says when details are not scanned or not in history.
- **Suggest mode**: proposals with reasons and flagged inferences; you press Apply or Ignore; invented IDs are dropped.

*Demo idea:* ask the Breithorn question live, then ask for suggestions on the uploaded sheet.

---

## Slide 8 - Use cases
| Use case | Who | Value |
|---|---|---|
| Build the plan set for a release from the scoping sheet | Test lead / SQA | Hours to minutes, consistent configurations |
| Repeat last release's coverage | SQA engineer | Reuses proven configurations |
| Apply sheet constraints automatically | SQA engineer | Fewer manual mistakes |
| "What did we run last time?" | Anyone | Instant history |
| Compare projects, find plans and folders | Leads | One search across about 30,000 plans |
| AI suggestion for unspecified values | SQA engineer | Reasoned, reviewable proposals |
| Dry-run before creating | Test lead | No surprises in ATM2 |
| Onboarding | New members | Learn how plans were configured |

---

## Slide 9 - Quality and safety
- 470 automated tests, all passing: backend, HTTP API, browser UI, live read-only checks.
- 14 defects or changes found and fixed through testing (for example Excel header case, partial settings save, sub-folder validation, duplicate plan names).
- Localhost only; token never shown in the browser; uploaded workbooks deleted after reading.
- Tests never write to ATM2 or touch real settings (fake ATM2 and fake LLM).
- Full report: `TEST-REPORT.md`.

---

## Slide 10 - Limits, next steps, decisions
**Limits**
- LLM gateway is slow (30 s to a few minutes per answer).
- Plan details exist only for scanned folders; scan release folders, not whole projects.
- AI inferences are not verifiable ("please check").
- Not yet tested: real plan creation in production, real protected Excel files, browsers other than the editor's.

**Next steps (for discussion)**
- Faster answers: answer structured questions without the LLM, stream responses, faster model.
- Update existing plans, not only create new ones.
- Auto-scan the latest release folder.
- Shared team deployment with per-user tokens.

**Decisions wanted:** pilot team and release, owner of the tool, priority of next steps.

---

## Live demo script (5 minutes)
1. Open the tool; show connection chip and ATM2 structure summary.
2. Upload the sample scoping sheet; select rows; note the project auto-detected.
3. Pick the release folder; show "plans in folder / not read yet".
4. Find configurations; untick one; Preview (nothing sent).
5. Open **Ask ATM2**: ask a history question; then request suggestions; Apply.
6. Stop before Create unless you want to create a test plan in GeneratedTP.
