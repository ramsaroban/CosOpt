# CosOpt: Cloud Cost Optimizer & Remediation Engine

CosOpt analyses uploaded AWS billing, inventory and utilization exports, finds cost waste with deterministic
and explainable rules, estimates savings with a documented calculation, and generates AWS CLI and Boto3
remediation commands for human review.

**CosOpt never connects to AWS.** It needs no credentials, calls no AWS API, and executes nothing. The
remediation workflow ends in a *simulated* run that only writes a log. **No LLM is used anywhere.** Every
finding comes from explicit rules you can read in [OPTIMIZATION_RULES.md](OPTIMIZATION_RULES.md).

![Overview dashboard](docs/screenshots/overview.png)

## Features

- **Ingestion** of CSV and JSON, including AWS Cost & Usage Report (legacy and CUR 2.0 column names), Cost
  Explorer `ResultsByTime` JSON, `aws ec2 describe-instances` / `describe-volumes` JSON, and generic
  record lists. Headers are normalised through an alias table, and rows are validated individually with
  row-numbered error messages.
- **Four deterministic rules**: unattached EBS volumes, idle EC2 instances, underutilized EC2 instances
  (rightsizing), and high-cost resources (informational only).
- **Evidence-first findings.** Each finding is classified as *confirmed*, *potential*, *insufficient data*
  or *informational*, and lists its supporting evidence with the source of every value, its data
  completeness, its confidence, and the data that is missing.
- **Savings transparency.** Every estimate records its method, formula, inputs, source and assumptions.
  Each resource is counted once in the totals, and protected resources are excluded.
- **Remediation** generated only from validated resource IDs, regions and instance types, using fixed
  templates. Commands include `--dry-run` steps. Destructive steps are labelled. The Boto3 scripts default
  to `DRY_RUN = True`.
- **Approval workflow**: pending, then approved or rejected, then simulated. Approving a destructive
  action requires an explicit acknowledgement.
- **Dashboard** with Overview, Data Sources, Cost Analytics, Findings, Remediation, History and Rules
  Engine pages (with configurable thresholds).
- **Synthetic sample data** covering positive and negative cases, loadable with one click.

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11+ (tested on 3.13), FastAPI, Pydantic v2, SQLAlchemy 2, pandas |
| Database | SQLite (a single local file, nothing to install) |
| Remediation validation | boto3/botocore service models, used offline in tests only |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS v4, Recharts, lucide-react |
| Tests | pytest, FastAPI TestClient |

## Architecture at a glance

```
CSV/JSON upload ─► readers ─► column aliasing ─► row validation ─► SQLite
                                                                     │
         dashboard ◄── REST API ◄── findings + remediations ◄── rules engine
                                         │
                       approve / reject ─► simulate (log only, no AWS call)
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full design.

## Getting started

Prerequisites: Python 3.11 or newer, and Node.js 20 or newer.

### 1. Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The API runs at <http://127.0.0.1:8000>, with interactive OpenAPI docs at
<http://127.0.0.1:8000/docs>. The SQLite database is created at `backend/data/cosopt.db` on first start.

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. The Vite dev server proxies `/api` to the backend.

### 3. Run the tests

```bash
cd backend && source .venv/bin/activate && pytest     # backend test suite
cd frontend && npm run build                          # TypeScript type check + production build
```

## Using CosOpt

### Quick demo with sample data

Click **Load synthetic sample dataset** on the empty Overview page, or **Load & analyse sample data** on
Data Sources. This replaces any
existing data with the files in [`sample_data/`](sample_data/) and runs the analysis. Every sample upload
is prefixed `[SAMPLE]`, and the UI shows a *Sample data (synthetic)* badge. The scenarios are documented in
[`sample_data/SCENARIOS.md`](sample_data/SCENARIOS.md).

### Uploading your own exports

On **Data Sources**, upload one or more files of each type:

| Dataset | Required columns | Typical source |
|---|---|---|
| Billing | cost, service, and billing period or usage date | CUR CSV, Cost Explorer JSON |
| Inventory | resource ID and region (or availability zone) | `aws ec2 describe-instances` / `describe-volumes` JSON, or CSV |
| Utilization | resource ID, timestamp, and CPU average or memory average | CloudWatch export (daily or hourly) |

Column names are matched case- and punctuation-insensitively against an alias table. For example
`lineItem/UnblendedCost`, `line_item_unblended_cost`, `UnblendedCost` and `cost` all map to `cost`. The
upload result shows how each column was mapped, which rows were rejected and why, and any data warnings.
Files of up to 10 MB are accepted by default.

> Your exports stay on your machine in the local SQLite file. Generate inventory exports yourself with
> read-only commands; CosOpt never asks for credentials.

### Running an analysis

Click **Run analysis** in the top bar. To tune the rules, open **Rules Engine**, change the thresholds,
and click *Run with custom thresholds*. Each run records the thresholds and uploads it used (see
**History**), so results can be reproduced.

### Interpreting results

| Classification | Meaning | Counts toward savings? |
|---|---|---|
| Confirmed | The uploaded evidence fully supports the finding | Yes |
| Potential | Likely waste, but some information is incomplete, or the item is a recommendation (rightsizing) | Yes, reported separately |
| Insufficient data | A rule could not be evaluated; the finding says exactly what to upload | No |
| Informational | Worth reviewing, but not waste (high-cost resources) | No |

The headline savings figure is a **monthly run-rate estimate** based on the latest billing period in your
data. It is not a guarantee. Open any finding to see its evidence, the savings calculation, warnings and
missing data. Use *Review remediation commands* to see the generated CLI and Boto3 code, then approve or
reject it, and run a simulation.

## Screenshots

| Finding detail | Remediation simulation | Cost analytics |
|---|---|---|
| ![Finding](docs/screenshots/finding-detail.png) | ![Remediation](docs/screenshots/remediation-simulation.png) | ![Costs](docs/screenshots/cost-analytics.png) |

## Project layout

```
backend/        FastAPI app (app/), tests (tests/), requirements.txt
frontend/       React + TypeScript dashboard
sample_data/    Synthetic datasets (CSV and JSON) plus invalid examples
scripts/        generate_sample_data.py (deterministic, seed 42)
docs/           presentation.md and screenshots
```

## Limitations

- Only AWS, and only EC2 and EBS, are analysed. Other services appear in cost analytics but have no rules.
- Reference prices are On-Demand Linux in us-east-1 for a limited set of instance families (t3, m5, m6i,
  c5, r5) and the EBS volume types. They are used only when a resource has no billing line items. Reserved
  Instances, Savings Plans, Spot and other regions are not modelled.
- Rightsizing proposes one size down within the same family, and only when memory metrics exist.
- Savings use the latest billing period as the monthly run-rate. Partial months are extrapolated from daily
  data.
- No authentication or multi-tenancy. It is designed as a local, single-user tool.
- Remediation execution is simulated by design. There is no option to execute it for real.

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md): components, data model, analysis pipeline, design decisions
- [API_DOCUMENTATION.md](API_DOCUMENTATION.md): every endpoint, with request and response examples
- [OPTIMIZATION_RULES.md](OPTIMIZATION_RULES.md): rule logic, thresholds and savings calculations
- [SAFETY.md](SAFETY.md): safety model and guarantees
- [docs/presentation.md](docs/presentation.md): presentation deck
- [prompts.md](prompts.md): audit log of the prompts used to build this project
