# Final audit report

Audit date: 13 December 2026, about 12:56–13:05 (UTC+5:45).
Scope: the existing CosOpt application. No new product features were added.
The running app was not reset. The billing file already in the database was kept, and the matching sample inventory and utilization files were added so the full workflow could be checked.

## Requirements coverage

Compared with the original implementation prompt (sections 1–16 in `prompts.md`).

| Requirement | Result |
|---|---|
| Upload billing, inventory, and utilization as CSV or JSON | Met. CUR CSV, `describe-instances` JSON, EBS CSV, utilization CSV, Cost Explorer JSON, and a records JSON file all ingested. |
| Validate and normalize; do not invent missing data | Met. Bad rows are rejected with row numbers. Missing inputs become `insufficient_data` findings. |
| Four deterministic rules, no LLM | Met. `/api/health` and the analysis summary both report `llm_used: false`. No LLM client is imported. |
| Evidence, classification, and transparent savings | Met, after the high-priority fix below. Each finding stores evidence, a calculation, assumptions, completeness, and confidence. |
| One savings contribution per resource | Met by `apply_savings_counting`. The protected sample volume ($45) is excluded. |
| CLI and Boto3 from validated IDs only; simulation only | Met. Destructive approval requires acknowledgement. Simulation returns `aws_api_called: false`. |
| Dashboard pages and states | Met. All seven pages rendered with the live analysis. Empty-state API behaviour is covered by `test_empty_state_endpoints`. |
| Sample data, tests, docs, presentation | Met. See the sections below. |
| Git commit and GitHub remote | Not done. The tree is ready to commit; nothing has been committed. |

## Working features (verified this session)

Live services: frontend `http://127.0.0.1:5173` returned HTTP 200, and `GET /api/health` returned `execution_mode: simulation_only`.

After restarting the API, the SQLite file still held the same four uploads and analysis run 2. `GET /api/dashboard/overview` still reported **$477.36** potential monthly savings. Database initialization and persistence both hold.

Live workflow, using the uploaded CUR (63 rows) plus sample inventory (8 instances, 8 volumes) and utilization (87 rows):

| Check | Observed |
|---|---|
| Analysis | Run 2, `completed`, `llm_used: false` |
| Counted savings | $477.36 ($339.12 confirmed, $138.24 potential) |
| Findings | 11 (4 confirmed, 2 potential, 3 insufficient data, 2 informational) |
| Idle EC2 | `i-0a1b2c3d4e5f60002`, confirmed, $69.12 |
| Unattached EBS | `vol-…0002` delete candidate, $50, high risk; `vol-…0003` snapshot-first, $220 |
| Remediations | 4 pending |
| Dashboard | Overview, costs, findings, remediation, history, rules, and data sources all showed these figures |

Isolated API probes (in-memory database, not the user's file):

- Empty CSV, header-only CSV, missing `cost` column, broken CSV, broken JSON, and an empty JSON object each return a stored upload with `status: failed` and a specific error. They do not return HTTP 500.
- Inventory row errors name the bad id, the type mismatch, and `moon-base-1`.
- An unknown dataset type returns HTTP 404.
- A duplicate inventory row is skipped with a warning; the first row is kept.
- A quoted cost of `$1,234.50` is accepted as 1234.50 (also confirmed against the live API, then that probe upload was deleted).
- Destructive approve without `acknowledge_destructive` returns HTTP 409. With it, status becomes `approved`.
- Simulate returns `aws_api_called: false` and a log line starting `SIMULATED - not executed`.
- Simulating a rejected remediation returns HTTP 409.
- Generated delete plan has 4 CLI steps, includes `--dry-run`, labels the delete `DESTRUCTIVE`, and the Boto3 script contains `DRY_RUN = True`.

Browser, after the fixes: every page rendered, no horizontal overflow at desktop width, no `console.error` during navigation, the destructive Approve button stayed disabled until the acknowledgement box was ticked, and the `DESTRUCTIVE` label was visible. At a 390px width the "All findings" action is on screen and the main pane no longer scrolls sideways. TypeScript `tsc --noEmit` succeeded.

## Issues

### Critical

None.

### High

**1. A zero or credit bill was turned into confirmed list-price savings. Fixed.**

Before the fix, an isolated run with an idle `m5.large` billed at `$0.00` and an unattached 100 GB volume billed at `$0.00` produced counted savings of `$70.08` and `$8.00` using `reference_price_estimate`, while `monthly_cost` was `0.0`. The volume explanation said no billing records matched, which was false.

The rules now return method `billed_non_positive` and no savings when billing line items exist and the latest-period cost is not positive. List price is still used only when the resource has no billing line items. Covered by `test_zero_or_credit_billing_is_not_replaced_with_list_price`. `OPTIMIZATION_RULES.md` and `SAFETY.md` match this behaviour.

**2. Overview KPIs could disagree with the findings list. Fixed.**

With the dashboard left open, a new analysis was run through the API and the page was opened via its hash route. The KPI cards still showed `$0.00` savings, 0 high-risk findings, and "inventory missing", while the opportunities list showed the new confirmed findings (including `$220.00`). The API itself was already correct (`$477.36`).

Cause: the shared overview was fetched only when the in-app refresh counter changed, but the findings list refetched every time the Overview page mounted. API responses also had no cache header.

Fix: the overview refetches when the page changes, and `/api` responses send `Cache-Control: no-store`. After a reload the page showed `$6,113.83` spend, `$477.36` savings, 1 high-risk finding, 16 inventory records, and 87 utilization records, matching `GET /api/dashboard/overview`.

### Medium

**3. Mobile card actions were clipped. Fixed during this audit.**

At 390px the overview chart row was 551px wide inside a 390px pane, and the "All findings" button sat at x=516, off screen. Cards now shrink (`min-w-0`) and the main pane hides horizontal overflow. Re-measured: main scroll width equals 390, and the button's right edge is at 345.

**4. Overlapping billing uploads are added together, with no overlap warning. Not changed.**

Uploading the CUR and both alternative November files in one isolated run produced **$954.72** counted savings, twice the **$477.36** of the CUR alone, because November charges were stored twice. The sample loader does not do this. Deduplicating bills would risk dropping legitimate split exports, so this was left as a warning gap rather than a new feature.

**5. Mixed currencies are summed and then shown as USD. Not changed.**

The analysis warns when more than one currency is present and sets `currency` to `MIXED`. The dashboard formatter still prints a dollar sign. The warning is visible on the overview.

### Low

**6. A failed upload returns HTTP 201.** The body says `status: failed` and the API doc describes this. Clients that only check the status code can miss it.

**7. An unquoted comma in a cost, such as `$1,234.50` without quotes, fails the whole CSV** (`Expected 5 fields in line 3, saw 6`). The same value inside quotes is accepted. That is normal CSV parsing, not a silent wrong number.

**8. Utilization rows do not have to be instance IDs.** `not-an-instance` was stored. It did not create a finding.

**9. Duplicate rows in one inventory file keep the first row, not the last.** A warning is stored.

**10. No git commit, no GitHub remote, and no LICENSE file.**

## Test results

Executed, not assumed:

```
cd backend && .venv/bin/pytest -o addopts= --tb=no
============================== 80 passed in 3.92s ==============================
```

The eightieth test is the new zero-cost and credit regression. The suite before this audit was 79 passed.

`cd frontend && npx tsc --noEmit` completed with no errors.

Sample-data demonstration on the live API: savings **477.36**, findings **11**, remediations **4**, `llm_used` **false**.

## Security and safety

| Check | Evidence |
|---|---|
| No LLM or other AI API | Search of `backend/app` found no OpenAI, Anthropic, Gemini, or HTTP client imports. Health and the run summary report `llm_used: false`. |
| No AWS credentials | No credential field in the API or the UI. `.env.example` says not to add AWS keys. |
| No live AWS calls | Application code does not import boto3. boto3 appears only as generated source text, and in one offline test that checks method names against botocore's bundled model. |
| No real remediation | Simulate writes a log. The response observed this session had `aws_api_called: false`. |
| Simulation is labelled | Log text starts with `SIMULATED - not executed. No AWS API was called and no resource was changed.` |
| Destructive actions are gated | HTTP 409 without acknowledgement. In the browser, Approve stayed disabled until the checkbox was ticked, and the step was labelled `DESTRUCTIVE`. |
| Stop and snapshot warnings | Present on the generated idle and unattached-volume findings (covered by the engine tests and the finding drawer copy). |

Uploaded data stays in `backend/data/cosopt.db`, which `.gitignore` excludes.

## Data accuracy

- The live sample totals match the rule outputs: 220 + 138.24 + 69.12 + 50 = 477.36. The protected volume is not included.
- Reference prices are used only when a resource has no billing line items. A zero or negative latest-period bill no longer becomes a list-price saving.
- Partial months are still extrapolated. That is documented and labelled on the run-rate method.
- Reserved Instances, Savings Plans, and Spot are not modelled. Rightsizing uses the us-east-1 On-Demand ratio. Both limitations are stated on the finding.
- Issue 4 above can double-count a period if the same charges are uploaded twice.

## UI/UX

Verified pages: Overview, Data Sources, Cost Analytics, Findings, Remediation, History, Rules. Figures matched the API after the overview refresh fix. No console errors were captured while moving between those pages. Loading and error banners exist on each `useApi` page. The empty dashboard was not re-created on the live database, because that would have deleted the uploaded billing file; `test_empty_state_endpoints` covers the empty API responses.

## Documentation

| File | Audit note |
|---|---|
| `README.md` | Present. Install, run, upload, analysis, and limitations match the app. |
| `ARCHITECTURE.md` | Present. Module map matches the code. |
| `API_DOCUMENTATION.md` | Present. Shapes were taken from live responses in the previous session and still match the routes exercised here. |
| `OPTIMIZATION_RULES.md` | Updated so a zero or credit bill is not described as a list-price case. |
| `SAFETY.md` | Updated with the same rule. The no-execution guarantees match the code. |
| `prompts.md` | Turns 1–3 are recorded, including this audit prompt. |
| `docs/presentation.md` | Complete. Sections 1–10 are problem, solution, architecture, ingestion, engine, savings, remediation, safety, demo results, and limitations. |
| `sample_data/` | Present, including invalid examples and `SCENARIOS.md`. |

No documentation gap blocks submission. The presentation's demo numbers ($477.36, 11 findings) match this audit's live run.

## GitHub readiness

Ready to publish as a local tree:

- `.gitignore` excludes `.venv`, `node_modules`, `frontend/dist`, `backend/data/`, `.env`, and `__pycache__`.
- `.env.example` lists the `COSOPT_*` and `VITE_*` settings and says not to add AWS keys.
- `backend/requirements.txt` and `frontend/package.json` are present.
- Sample data and 80 automated tests are present.
- A previous scan of the tree found no access keys and no AWS account id other than the documentation placeholder `123456789012`.

Not done, on purpose: no commit, no remote, no license file. Creating the repository needs a host and a license choice.

## Prioritized fixes

| Priority | Item | Status |
|---|---|---|
| High | Do not replace a zero or credit bill with a list price | Fixed and tested |
| High | Keep overview KPIs on the same analysis as the findings list | Fixed and rechecked in the browser |
| Medium | Stop a phone-width layout from hiding card actions | Fixed and remeasured at 390px |
| Medium | Warn when billing uploads cover the same period | Open |
| Medium | Do not render a mixed-currency total as USD | Open |
| Low | Issues 6–10 above | Open |

## Elapsed time

Original build timer started at 11:47. This audit finished at about 13:05. Total elapsed time is about 1 hour 18 minutes.
