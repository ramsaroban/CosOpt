---
title: "CosOpt: Cloud Cost Optimizer & Remediation Engine"
subtitle: Deterministic, explainable, simulation-only
---

<!-- Slide deck in Markdown. Each "---" separates slides (compatible with Marp, reveal.js/pandoc and Slidev). -->

# CosOpt
### Cloud Cost Optimizer & Remediation Engine

- Find AWS cost waste from uploaded exports
- Explain every finding with evidence and a documented savings calculation
- Generate reviewable AWS CLI and Boto3 remediation, **simulated only**
- No AWS connection · No credentials · No LLM

---

## 1. The problem

- Cloud bills grow quietly: forgotten volumes, idle instances, oversized machines
- Existing tools either **need account access** (a security review, credentials, risk) or produce
  **opaque scores** that engineers do not trust
- "Delete this volume" with no evidence gets ignored, or worse, gets executed blindly
- Savings figures are often **double counted** or presented as guarantees

> Teams need recommendations they can verify, and automation that cannot hurt them.

---

## 2. The solution

**Upload, then analyse, then review, then approve, then simulate**

| Step | What CosOpt does |
|---|---|
| Upload | Billing (CUR / Cost Explorer), inventory (`describe-*` JSON / CSV), utilization (CloudWatch) |
| Analyse | 4 deterministic rules with configurable thresholds |
| Explain | Evidence, data completeness, confidence and missing data on every finding |
| Estimate | Savings with method, formula, source and assumptions, counted once per resource |
| Remediate | CLI and Boto3 code from validated IDs, approval workflow, simulation log |

---

## 3. Architecture

```
React + TypeScript dashboard (Vite, Tailwind, Recharts)
                 │  REST /api
FastAPI ─ ingestion ─ rules engine ─ savings ─ remediation generator ─ simulator
                 │  SQLAlchemy 2
            SQLite (local file)            ✗ no AWS SDK at runtime  ✗ no outbound calls
```

- API-first: the UI is a thin client; everything is scriptable through `/api` (OpenAPI at `/docs`)
- Rules are **pure functions** of an in-memory `AnalysisContext`, which makes them easy to test and extend
- Each run stores its thresholds and input uploads, so results are reproducible

---

## 4. Data ingestion

- **Formats:** CSV and JSON. Adapters for AWS CUR (legacy and 2.0 headers), Cost Explorer
  `ResultsByTime`, `describe-instances` and `describe-volumes`, and generic record lists
- **Header aliasing:** `lineItem/UnblendedCost`, `UnblendedCost` and `cost` all map to `cost`
- **Normalisation:** ARNs become resource IDs, availability zones and location names become regions,
  tag formats are unified, and dates are parsed
- **Row-level validation:** bad rows are rejected with their row number, and good rows are kept
  - `Row 5: region 'moon-base-1' is not a recognized AWS region`
- **Upload status:** `processed`, `processed_with_errors` or `failed`, with a column-mapping report and
  data warnings

---

## 5. Optimization engine

| Rule | Detects | Key safeguards |
|---|---|---|
| EBS-UNATTACHED-001 | Unattached volumes | Delete only if snapshot info **and** tags are known; protected volumes excluded |
| EC2-IDLE-001 | Avg CPU < 5 % and peak < 15 % over ≥ 7 days | Not enough data means insufficient data; network-active means potential; prod means high risk |
| EC2-UNDERUTIL-001 | Rightsizing one size down | **Never on CPU alone**; needs memory; projected peak < 80 %; always "potential" |
| COST-HIGH-001 | Run-rate ≥ $250 and ≥ 3× median | **Informational**: high cost is not waste |

**Classifications:** confirmed · potential · insufficient data · informational

Missing data is never invented. It becomes a finding that tells you what to upload.

---

## 6. Savings estimation

- **Monthly run-rate** = billed cost in the latest billing period (extrapolated for partial months)
- Billing data first; reference On-Demand prices (us-east-1, 730 h) only when a resource is unbilled,
  and labelled as such
- Every estimate carries **method · formula · inputs · source · assumptions**
  - Rightsizing: `billed cost × (1 − target price / current price)`
- **No double counting:** one finding per (rule, resource); one savings contribution per resource
  (confirmed beats potential); the idle rule pre-empts rightsizing
- Confirmed and potential savings are reported **separately**

---

## 7. Remediation

- Fixed templates with **allow-list validated** IDs, regions and instance types. No uploaded free text
  reaches a command
- Each plan: re-verify state, then **dry run**, then act (snapshot before delete, wait, stop before
  resize)
- Destructive steps are labelled `DESTRUCTIVE` and shown in red
- Boto3 scripts default to `DRY_RUN = True`, and tests check their calls against botocore's EC2 model
- Workflow: `pending` → `approved` / `rejected` → `simulated`
  - Destructive approval requires an explicit acknowledgement checkbox (`acknowledge_destructive`)

---

## 8. Safety

| Guarantee | Enforcement |
|---|---|
| Cannot touch AWS | No AWS SDK, HTTP client or subprocess in application code |
| No credentials | Nothing asks for them; analysis uses uploaded files only |
| Nothing executes | Commands are text; simulation writes `[SIMULATED] … No AWS API was called` |
| Honest results | Insufficient data is reported, never filled in; savings are labelled estimates |
| Data stays local | SQLite file (git-ignored), local-only CORS, 10 MB upload limit, one-click reset |
| No LLM | `llm_used: false` in health and every run summary |

---

## 9. Demo results (synthetic sample dataset)

3 months of billing ($6,113.83), 8 instances and 9 volumes, with positive **and** negative scenarios.

| Metric | Value |
|---|---|
| Findings | 11 (4 confirmed · 2 potential · 3 insufficient data · 2 informational) |
| Counted monthly savings | **$477.36** ($339.12 confirmed + $138.24 potential) |
| Excluded | $45.00 on a `DoNotDelete`-protected volume |
| High risk | 1 (deletion of a fully documented unattached gp2 volume) |
| Remediations generated | 4 (delete, snapshot-first, stop, resize) |
| Negative cases | Well-utilized, stopped and attached resources produce no waste finding |

Quality: **79 automated tests pass** (ingestion, engine, remediation, API end to end), and the frontend
type-checks and builds.

![Overview](screenshots/overview.png)

---

## 10. Limitations and future work

**Limitations**

- AWS EC2 and EBS only; reference prices for us-east-1 On-Demand and selected families
- No modelling of Reserved Instances, Savings Plans or Spot; run-rate based on the latest period
- Single user, no authentication; local deployment

**Future work**

- More rules: idle RDS and load balancers, unattached Elastic IPs, old snapshots, S3 lifecycle, gp2 to gp3
- Regional price tables (AWS Price List API, offline), commitment-aware savings
- Multi-account views, scheduled imports from an S3 bucket of CUR exports
- Export of approved plans as change tickets; optional LLM-written explanations layered on top of the
  deterministic evidence
- Authentication and PostgreSQL for team deployments

---

# Thank you

**CosOpt:** evidence you can verify, savings you can trust, automation that cannot hurt you.

`README.md` · `ARCHITECTURE.md` · `OPTIMIZATION_RULES.md` · `SAFETY.md` · `API_DOCUMENTATION.md`
