# Architecture: CosOpt

CosOpt is an API-first application. A FastAPI backend owns all the logic: ingestion, analysis,
remediation generation and workflow. A React single-page app is a thin client over the REST API.
Everything runs locally, and the only state is one SQLite file.

```
┌──────────────────────────── Browser (React SPA, Vite dev server :5173) ────────────────────────────┐
│ Overview · Data Sources · Cost Analytics · Findings · Remediation · History · Rules Engine          │
└───────────────────────────────────────────┬────────────────────────────────────────────────────────┘
                                            │ /api/* (Vite proxy)
┌───────────────────────────────────────────▼──────────────── FastAPI (:8000) ───────────────────────┐
│ api/  uploads · analysis · findings · remediations · dashboard · demo                               │
│                                                                                                     │
│ ingestion/            engine/                                remediation/                           │
│  readers (CSV/JSON)    AnalysisContext (joins, run-rates,     validators (allow-list)               │
│  columns (aliases)       utilization summaries)               generator (CLI + Boto3 templates)     │
│  normalizers           rules/ (4 pure rules)                  simulator (approve/reject/simulate)   │
│  service               savings (dedupe + count once)                                                │
│                        runner (thresholds, persist, summary)                                        │
└───────────────────────────────────────────┬─────────────────────────────────────────────────────────┘
                                            │ SQLAlchemy 2
                                   ┌────────▼────────┐
                                   │ SQLite (local)  │      No outbound network calls. No AWS SDK at runtime.
                                   └─────────────────┘
```

## Request flow

1. **Upload.** `POST /api/uploads/{type}` passes the file to `ingestion.service.ingest_file`, which reads
   it (`readers`), maps headers to canonical fields (`columns`), validates and normalises each row
   (`normalizers`), and persists the `Upload` with its typed records. The response is the validation
   report.
2. **Analyse.** `POST /api/analysis/run` calls `engine.runner.run_analysis`, which resolves thresholds
   (defaults merged with validated overrides), builds an `AnalysisContext` from the database, evaluates
   each rule, deduplicates, applies savings counting, persists the `AnalysisRun` and its `Finding`s,
   builds the summary, and calls `remediation.generator.create_remediations`.
3. **Review.** The dashboard reads findings and remediations. A reviewer approves or rejects through
   `remediation.simulator`.
4. **Simulate.** `simulate` writes a log describing what *would* run, and changes nothing outside the
   database.

## Backend modules (`backend/app/`)

| Module | Responsibility |
|---|---|
| `main.py` | App factory, CORS, router registration, `/api/health`; creates tables on startup |
| `config.py` | `Settings` read from `COSOPT_*` environment variables |
| `database.py` | Engine (with `StaticPool` for in-memory test databases), session factory, `init_db`, `get_db` dependency |
| `models.py` | ORM tables (see the data model below) |
| `schemas.py` | Pydantic v2 response and request models |
| `aws_reference.py` | Static reference data: regions, location-name-to-region map, ID regexes, On-Demand and EBS prices, size ladder, service aliases |
| `ingestion/readers.py` | Format detection; CSV through pandas (all values read as strings); JSON adapters for `describe-instances`, `describe-volumes`, Cost Explorer `ResultsByTime`, `{records: [...]}` and plain lists |
| `ingestion/columns.py` | Header normalisation (camelCase or `lineItem/UnblendedCost` to snake_case), alias tables, required-field rules |
| `ingestion/normalizers.py` | Per-row parsing and validation: money, dates, regions (codes, availability zones or location names), ARN-to-ID extraction, attachment parsing, tag parsing (JSON, `k=v;k2=v2`, AWS tag lists) |
| `ingestion/service.py` | Orchestrates an upload and computes the status; deletes uploads |
| `engine/context.py` | `AnalysisContext`, `ResourceCost` (run-rate per resource) and `UtilizationSummary` (period-weighted) |
| `engine/rules/` | `base.py` (Rule ABC, `RuleMeta`, `FindingDraft`, evidence and completeness helpers) plus one module per rule |
| `engine/savings.py` | Deduplication and one-contribution-per-resource savings counting |
| `engine/runner.py` | Threshold resolution and validation, evaluation, summary, persistence |
| `remediation/validators.py` | Allow-list validation of IDs, regions and instance types |
| `remediation/generator.py` | `RemediationPlan` builders for `delete_volume`, `snapshot_volume`, `stop_instance` and `resize_instance` |
| `remediation/simulator.py` | State machine and simulation log |
| `api/` | Thin routers; `serializers.py` converts ORM objects to schemas |

## Data model

```
Upload 1──* BillingRecord        (cost, service, region, resource_id, billing_period YYYY-MM, usage_date)
Upload 1──* Resource             (resource_id, type, region, state, instance_type, volume_type, size_gb,
                                  attachment_state, attached_to, tags JSON|null, attributes JSON)
Upload 1──* UtilizationMetric    (resource_id, timestamp, cpu/memory avg+max, network, period_hours)

AnalysisRun 1──* Finding 1──0..1 Remediation
  thresholds JSON                 classification, risk, savings,        cli_steps JSON, boto3_code,
  upload_ids JSON                 savings_calculation JSON,             status, reviewer, review_note,
  summary JSON                    evidence JSON, missing_data,          simulation_log JSON
                                  warnings, action_type/params
```

- `Resource.tags = null` means *tags unknown* (no tags column), which differs from `{}` (known to have no
  tags). The EBS rule relies on this distinction before it recommends deletion.
- `Finding` is unique on (run, rule, resource), and `Remediation` is unique on `finding_id`.
- Runs are immutable snapshots. Re-running creates a new run, so history is preserved, and the dashboard
  reads the latest completed run.
- The overview reports `stale` when the set of current upload IDs differs from the latest run's
  `upload_ids`.

## Analysis pipeline details

- **Reference date** comes from the data (latest metric, billing date or creation date), never the wall
  clock, so results are reproducible.
- **Monthly run-rate** is the billed cost in the latest billing period, with linear extrapolation when
  daily data covers only part of that month.
- **Utilization** uses a 30-day lookback from the latest datapoint. Averages are weighted by
  `period_hours`, and peaks are maxima.
- **Rule order** matters only once: the idle rule records flagged instances in `ctx.flagged`, and the
  rightsizing rule skips them.
- **Rules are pure functions.** `evaluate(ctx, thresholds)` returns `FindingDraft`s. They have no
  database access and no side effects, which makes them easy to unit-test (`tests/factories.py` builds
  contexts in memory).

## Frontend (`frontend/src/`)

| Path | Responsibility |
|---|---|
| `main.tsx`, `App.tsx` | Shell: sidebar, top bar (analysis status and the *Run analysis* button), toasts, hash routing |
| `lib/api.ts` | Typed API client and response types; `VITE_API_BASE_URL` is optional |
| `lib/hooks.ts` | `useApi` (loading, error and data, with reload) and `useHashRoute` |
| `lib/appContext.ts` | App-wide context: `version` counter (refreshes every page after a data change), `navigate`, `toast`, `runAnalysis` |
| `lib/format.ts` | Money, date and label formatting |
| `components/ui.tsx` | Design system: Card, Badge variants, Button, EmptyState, ErrorBanner, StatCard, Drawer, ConfirmDialog, CodeBlock, Tabs, … |
| `pages/*` | One file per page. Findings opens a drawer at `#/findings/{id}`; Remediation focuses a card at `#/remediation/{id}` |

Each page handles four states: loading (spinner), error (banner with retry), empty (guidance plus a call
to action) and success. Charts use Recharts. Styling is Tailwind v4 through `@tailwindcss/vite`.

## Key design decisions

| Decision | Rationale |
|---|---|
| Uploaded files instead of live AWS access | No credentials and no risk to accounts; users decide exactly what data is analysed |
| Deterministic rules, no LLM | Every number is explainable and reproducible, as the brief requires. `FindingDraft` holds structured evidence, so an optional explanation layer could be added later without touching detection |
| Four classifications | Separate what the data *proves* from what it *suggests*, and from what it *cannot tell* |
| Billing data before reference prices | The user's real costs (including discounts) beat list prices; fallback estimates are labelled |
| One savings contribution per resource | Prevents inflated totals when several rules hit one resource |
| Fixed command templates and allow-list validation | Nothing from uploaded free text reaches a command; it cannot inject shell fragments |
| Simulation-only execution | Nothing in the code base can change infrastructure (see [SAFETY.md](SAFETY.md)) |
| SQLite | Free and needs no installation. SQLAlchemy keeps a later move to PostgreSQL to a configuration change |
| Hash routing, no router library | Fewer dependencies; deep links to findings and remediations work |

## Testing

`backend/tests/` (pytest; in-memory SQLite through `COSOPT_DATABASE_URL=sqlite://`):

| File | Covers |
|---|---|
| `test_ingestion.py` | Header aliasing, CUR CSV, JSON records, Cost Explorer and `describe-volumes` JSON (`describe-instances` is covered end to end in `test_api.py`), ARN and region handling, row errors, missing columns, duplicates, empty and malformed files, unknown columns kept as attributes |
| `test_engine.py` | Every rule's positive, negative and insufficient-data paths; thresholds; protection; production risk; deduplication; savings counting; summary |
| `test_remediation.py` | Validators, CLI templates, destructive labelling, Boto3 code checked against botocore's offline model, workflow transitions |
| `test_api.py` | End-to-end over HTTP with the sample data: upload, analyse, findings, remediation workflow, dashboard, errors |

The frontend is type-checked by `npm run build` (`tsc --noEmit`), and was verified manually in a browser
against the sample data.

## Extending

- **New rule:** see "Adding a rule" in [OPTIMIZATION_RULES.md](OPTIMIZATION_RULES.md).
- **New input format:** add an adapter in `readers.py`, or aliases in `columns.py`.
- **New remediation action:** add a builder in `generator.py`, plus validators if new identifier types
  are involved.
- **Optional LLM explanations:** a separate module could read persisted findings (evidence and
  calculation) and produce prose, while detection and savings stay deterministic.
