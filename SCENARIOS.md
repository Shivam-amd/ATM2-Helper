# ATM2 Helper - scenarios and corner cases

Engineer-maintained list of situations seen while scanning ATM2 and creating plans, and what the tool must do in each.

How the tool uses this file:
- The text between `RULES:START` and `RULES:END` is read by `ui/assistant.py` on every configuration request and added to the
  assistant's instructions (as engineer rules, not data). Keep it short: one rule per line, plain sentences, at most 3000 characters.
- The scenario log below is the checklist for code changes and tests. A scenario marked **Open** is not yet enforced in code.

## Rules for the assistant

<!-- RULES:START -->
- A test case that appears under several IP Domain Categories is configured separately for each category; use that category's Excel row (BIOS Type, platforms, silicon, comment).
- "AMI & EDKII" in the BIOS Type column means both BIOS types are wanted: cover each once.
- "1P & 2P" in Platforms Configuration means one 1P and one 2P platform are wanted.
- When no catalog configuration fits the Excel row, return an empty configIds list and say why; never pick a non-fitting configuration silently.
- Platform family: a Sorano plan uses only configurations on Sorano platforms (Shale, Cinnabar, Sunstone); a Turin plan uses only Turin platforms (Volcano, Purico, Chalupa, Galena). Never mix the two.
- Sorano has only AMI BIOS and no EDKII BIOS: a Sorano plan never uses an EDKII configuration, even if the sheet says "AMI & EDKII".
- LTPC (long-term power cycle) test cases: the configuration's Powercycling_Loops value must be the number of cycles the sheet states, written like "500 Powercycling Loops". Look for the number in the test case name (for example "- 500 cycles"), then in the columns near it (comment, memory or any other cell of the row); a count next to words like cycles, loops, reboots or power cycles is the one. Choose the catalog configuration with that number. If the sheet gives no number, use the Powercycling_Loops value of the configuration from history.
<!-- RULES:END -->

## Scenario log

Template (copy for each new entry):

```
### S-0NN <short title>
- Phase: scan | propose | create | all
- Situation: what the engineer saw
- Expected: what the tool must do
- Status: Open | Handled (where) | Rule (above)
```

### S-001 Test case with no finished prior plan is dropped without notice
- Phase: propose
- Situation: `Virtualization SMI Filtering Test Case for Breithorn` (TC 3182333, SMM / UEFI Security) was in the sheet but not in the plan. No cached plan contains it, so it got no configurations and was left out.
- Expected: never drop silently. List every test case that has no configuration in a "Not added" section of the preview and the result, with the reason, so the engineer can add one by hand.
- Status: Handled in the UI (step 4 "Not added" panel lists them and copies configurations from a plan ID the engineer gives; `planner.configs_from_plan`, `/api/fill-from-plan`). Not yet in the preview or result text.

### S-002 Whole category has no plan
- Phase: propose / create
- Situation: `MMIO Lockdown - D02 Long-term power cycles` (3 cases) and `MMIO Lockdown - D07 CXL Type-3 (Genoa+)` (3 cases) have no plan in folder 828419; the other 19 categories do.
- Expected: a category whose test cases all lack configurations is reported as "no plan created", with the reason, not skipped quietly.
- Status: Handled in the UI (the same panel groups by plan and marks plans with no configurations at all as "no plan will be created"). D07 was then created by hand as plan 323104 in folder 828419 from plans 217809 (3116903), 198316 (3180714) and 202336 (3094590). D02 (3 cases) is still missing: no source plan IDs given yet.

### S-003 Same test case ID in several categories
- Phase: propose
- Situation: TC 2785576 is in SMM / UEFI Security (struck through), Security_SEV, CPU_UCODE and D08 SEV-SNP, each row with a different BIOS Type and comment.
- Expected: configure it per category from that category's row. A struck-through row removes it only from that category.
- Status: Rule

### S-004 Struck-through rows
- Phase: propose
- Situation: 9 rows in the sheet are struck through and are skipped (for example row 24 Quicklook, rows 81 and 82 SMM).
- Expected: skip them, but show the skipped list (row, category, ID) in the preview.
- Status: Handled for skipping (`excel_reader.read_workbook`); Open for showing the list.

### S-005 ATM2 gateway rate limit (HTTP 429)
- Phase: scan
- Situation: without an `X-API-Key` the limit is 300 requests per hour and 1500 per day. A scan of 560 plans hit it.
- Expected: scan a release folder, not a whole project; at most about 250 uncached plans per hour; resume where it stopped; plans that errored are fetched again on the next scan.
- Status: Handled (cache and re-fetch in `planner.py`); Open: throttle and request logging.

### S-006 Export from the wrong space
- Phase: scan / create
- Situation: exporting a plan from a space that is not the plan's space returns 400 or "not authorized". The tree node id of a plan is not its plan id (node 828421 = plan 320364).
- Expected: use the plan's own space and plan id, never the tree node id.
- Status: Handled (documented in the repository map)

### S-007 Encrypted scoping sheet
- Phase: propose
- Situation: the sheet on OneDrive is label-encrypted: `openpyxl` fails and Python gets PermissionError.
- Expected: copy the file to `%TEMP%` and read it through Excel COM, read-only.
- Status: Handled (`excel_reader.py`, `read_excel_com.ps1`)

### S-008 LTPC and D02 long-term power cycle cases look alike
- Phase: propose
- Situation: the 3 `LTPC` rows and the 3 `D02 Long-term power cycles` rows share the D02 lockdown idea; the engineer expected more tests in LTPC.
- Expected: not decided. Engineer to say whether D02 cases belong in the LTPC plan.
- Status: Open (question to the engineer)

### S-009 Plan name already exists in the target folder
- Phase: create
- Situation: creating again would produce duplicate plan names.
- Expected: block duplicates in the same folder and sub-folder.
- Status: Handled (`planner.existing_names`)

Observation based scenarios added
### S-010 Pick the configuration based on the platforms
- Phase: create
- Situation: When you are creating a test plan for Sorano, then you should pick the test case configuration that is associated with the these platfroms only.
Sorano platforms: Shale, Cinnabar, Sunstone
and when the test plan is getting created for Turin, then you should pick the test configuration for Turin Platforms only.
Turin platofrms: Volcano, Purico, Chalupa, Galena
- Expected: the product (family) of the plan decides which platforms are allowed. Sorano: Shale, Cinnabar, Sunstone. Turin: Volcano, Purico, Chalupa, Galena. A configuration whose platform is outside the family, or mixes both, is never chosen, and a test case with only such configurations is listed as not added.
- Status: Handled (`planner.PLATFORM_FAMILIES`, `cfg_in_family`, `detect_family`; applied in `propose()`, the assistant's catalog and copy-from-plan). The family comes from the "Platform family" selector in step 3. Automatic looks, in this order, at the sheet's file name (for example `TurinPI-...`, `SoranoTestPlan_...`), the project of the source folder, then the sheet rows (platform names and product names). If none names exactly one of Turin or Sorano, no restriction is applied and step 4 warns "Platform family not detected"; choose the family by hand then. A configuration with no platform field, or an unknown platform, counts as outside the family and is dropped.

### S-011 Sorano has no EDKII BIOS
- Phase: propose / create
- Situation: Sorano systems only run AMI BIOS. Some Sorano-platform configurations in history still say EDKII BIOS.
- Expected: a Sorano plan never takes an EDKII configuration, whatever the sheet's BIOS Type column says.
- Status: Handled (`planner.AMI_ONLY_FAMILIES`, applied in `cfg_in_family`, so in the proposal, the AI catalog and copy-from-plan).

### S-012 Category names that differ only in letter case
- Phase: propose
- Situation: `SoranoTestPlan_100C.xlsx` has 6 rows `LTPC` and 1 row `LTPc`; the tool would create two plans.
- Expected: names that differ only in case or spacing are one plan; the most common spelling is the plan name.
- Status: Handled (`planner.propose`).

### S-013 Sorano test case with no Sorano configuration in history
- Phase: propose / create
- Situation: for `SoranoTestPlan_100C.xlsx` 26 of 45 test cases had no Sorano-platform configuration (20 only on Turin platforms, 6 with no or unfinished history).
- Expected: never leave a test case out. Copy its configuration from the newest finished plan (an In Progress plan if that is all there is; for D07 3094590 plan 202336), then: platform = a Sorano platform, assigned in turn Shale, Cinnabar, Sunstone so the use is even (strict rotation, even when an existing configuration would fit another platform better); remove OPN / CPU-OPN; Silicon Version = Turin C1 (Turin C1 is used on Sorano platforms); BIOS Type EDKII becomes AMI BIOS; a configuration without a platform gets one. Everything else (BIOS, memory, memory speed, operating system, secure SKU) is kept. Configurations that become identical after these changes are merged. With no history at all use the basic configuration `{BIOS Type: AMI BIOS, Platform(s): <Sorano platform>, Silicon Version: Turin C1}`. Test cases that already had Sorano configurations keep them unchanged.
- Status: Handled in code (`planner._sorano_fallback`, `sorano_base`, applied in `propose()`; copy-from-plan changes a named plan's Turin configurations the same way; the AI assistant keeps these configurations). The platforms are handed out in turn across one proposal. Tests: `tests/test_scenarios.py` (area SCN). The first run was done by hand: plans 324307-324332 (folder 834013, sub-folder `Sorano_Turin100C_RC1` of 812955; 45 test cases checked after creation; platform use over the 26 translated test cases: Shale 11, Cinnabar 11, Sunstone 10). See S-014 for the configuration ids.

### S-014 New configurations in ATM2 (no ready-made configuration id)
- Phase: create
- Situation: most Sorano versions of the Turin configurations did not exist in ATM2 (5 of 32 had an exact match), and the plan refers to configurations by id.
- Expected: first look for an existing configuration with exactly the same name and use its id; only if none exists send the configuration with `"Id": null` and the `Name` object, which makes ATM2 create it (verified: plan 324307 got new configuration 172173). ATM2 does not reuse an existing configuration of the same name, so after creating one, reuse its id in later plans of the same run.
- Lookup: `POST /spaces/108/Configurations/filter` with `Request: {Name: "Shale", Type: 1}` and `PageSize` up to 200 lists the test configurations that plans use (`Type` 1 = TestConfiguration, about 270 per Sorano platform; `Type` 0 = ConfigurationConstraint is a different, small list). `Name` comes back as a JSON string. A request without `Type` returns only the constraints and misses the ones plans use.
- Status: Handled in code. A configuration without an id is shown in step 4 as "new configuration". Preview and create look up an existing configuration with exactly the same name first (`planner.lookup_config_ids`, `resolve_configs`; lowest id wins; cached ten minutes) and send `"Id": null` only for the rest. After each created plan it is read back (`remember_created_configs`) so later plans of the same run reuse the new ids. A failed lookup stops that plan with an error instead of risking duplicates. Limit: the lookup goes by the `Platform(s)` value, so a configuration without a platform is always created new. The first 27 were created by hand for the Sorano plans.

### S-015 Where Sorano history lives
- Phase: scan
- Situation: the Sorano project folder (590218, 44 weekly plans) was scanned, but its configurations have no `Platform(s)` or `BIOS Type` (they use `BIOS: Weekly BIOS` and an old CPU-OPN), so the platform rules find nothing there. The Sorano-platform configurations (Shale, Cinnabar, Sunstone, AMI BIOS) are in Turin/PI-2026 (folder 642898, 688 plans).
- Expected: for a Sorano sheet scan Turin/PI-2026 (or the release folder the sheet is for), not the Sorano project folder. In that folder 19 of the 45 test cases of `SoranoTestPlan_100C.xlsx` had Sorano history; the rest follow S-013.
- Status: Rule (choose the source folder by hand in step 3).

### S-016 Check a created plan by test cases, not by tasks
- Phase: create
- Situation: a test case with several configurations appears once per configuration in the plan (Quicklook: 19 test cases, 45 tasks), so comparing task counts with test case counts looks like a mismatch.
- Expected: after creating, export the plan and compare the set of test case ids; also check that no configuration is outside the platform family and that no configuration is an EDKII one for Sorano.
- Status: Rule

### S-017 LTPC: the number of power cycles comes from the sheet, else from history
- Phase: propose / create
- Situation: LTPC configurations carry a `Powercycling_Loops` value. In history it is written `<N> Powercycling Loops` (500: 70 times, 50: 61, 1000: 48, 200: 45, 300: 40, ...), plus odd forms (`500-Loops`, `*ANY`, `25 Reboots`). The sheet may state the cycles in the test case name (`Warm Reboot Test Case for Breithorn - 500 cycles`) or in a column near it (comment, memory requirement, or another cell of the row); where it is written differs between sheets.
- Expected: for every LTPC test case look for the number of cycles in this order: the test case name, then the other cells of the row near it (comment and similar columns); take a count that stands next to a word such as cycles, loops, reboots or power cycles. If the name and a column give different numbers, the test case name wins and the engineer is told. Give the configuration `Powercycling_Loops` = `<N> Powercycling Loops`. If the test case's history has no configuration with that number, take its configuration and change only that value (S-014 for the new configuration). If the sheet states no number anywhere in the row, pick it from history: keep the `Powercycling_Loops` value of the configuration copied from the newest finished plan, and say in the preview that it came from history.
- Seen in the sheets: `SoranoTestPlan_100C.xlsx` rows 25-27 and the Turin sheet rows 26-28 say "- 500 cycles" in the name. Sorano rows 16-19 (`Security Policy - Warm Reset / Cold Reset / S5 Power cycle / A/C Power cycle`) give no number in the name or in any other cell, so they take the value from history (`300 Powercycling Loops`).
- Status: Handled in code (`planner.cycles_from_rows`, `is_loops_category`, `_apply_loops`, applied in `propose()` for categories named LTPC; the assistant keeps the result). The name wins over a column and the clash is shown in the note; with no number the history value is kept and the note says so. The sheet-number lookup only runs for the category `LTPC`. Checked against the plans of the first runs: Turin LTPC plan 320364 has `500 Powercycling Loops` (correct); Sorano LTPC plan 324309 had `500-Loops`, no value and `*ANY` for 2779283, 2779284 and 2779353 (the engineer fixed it by hand); 3112363-3112366 keep `300 Powercycling Loops` from history, as the sheet gives no number.

### S-018 Turin: cover every combination of 1P / 2P and AMI / EDKII
- Phase: propose / create
- Situation: for `TurinPI-100C_RC2_ESBQA-40479_Test_plan.xlsx` the engineer wants every test case on all four combinations (1P AMI, 1P EDKII, 2P AMI, 2P EDKII) with Turin platforms only, whatever the sheet's BIOS Type and Platforms columns say (the sheet has rows with only `2P` or only `EDKII`).
- Expected: for each test case take, per combination, the configurations of the newest finished plan that has that combination (platform class: Galena / Purico = 1P, Volcano / Chalupa = 2P). If a combination has no history, make it from the nearest configuration of the same test case (same platform class first, then same BIOS, then any): set `BIOS Type` to AMI BIOS or EDKII BIOS and, if the platform class is wrong, a Turin platform of the right class (1P: Purico-1P, Galena-1P; 2P: Volcano-2P, Chalupa-2P, handed out in turn per combination); everything else is kept. With no Turin history at all use `{BIOS Type, Platform(s), Silicon Version: Turin C1}`. Never a Sorano platform. LTPC test cases still get their power-cycle number (S-017). The made configurations follow S-014 (existing id first, else created).
- Status: Handled in code (`planner._turin_combinations`, `propose(all_combinations=True)`, "cover every combination" checkbox in step 3; tests in `tests/test_scenarios.py`). Folder convention used for this sheet: sub-folder of 812955 named like the sheet file without the extension.

### S-019 Draft test cases are left out of a created plan by ATM2
- Phase: create
- Situation: `Security Policy Test Case for Breithorn` (TC 3265558, status Draft) was sent with 4 configurations in plan 325286 (Security Policy / XHCI PME), but ATM2 created the plan without it and gave no error. The plan has the other 2 test cases.
- Expected: warn in the preview when a test case is not Released (the sheet's `Test Case Status`), and after creating compare the exported plan's test cases with what was sent (S-016). The engineer has to get the test case Released, then add it to the plan.
- Status: Handled for the warning (`planner.propose` adds it to the test case note); the missing test case itself must be added by hand once it is Released.

<!-- Add new scenarios below as S-020, S-021, ... -->

