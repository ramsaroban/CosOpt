# Prompt Audit Log — CosOpt (Cloud Cost Optimizer & Remediation Engine)

This file records every prompt and instruction given to the AI agent during development, verbatim and in order.

**Timer start:** 2026-12-13 11:47 (UTC+5:45)
**MVP goal:** 4–6 h · **Hard limit:** 16 h
**Agent:** single AI coding agent (Grok Build), used for the whole project.

---

## Turn 1 — 2026-12-13 11:47

````text
Lead Architect mode: ON. We are building a Python-based, API-first Cloud Cost Optimizer & Remediation Engine using a free database and a dashboard.

Rules:
- No Manual Edits: You provide all logic and fixes. I will not edit any code.
- Audit Log: You must maintain a file named prompts.md. After every turn, update that file (or provide the text block) with the prompt I just used.
- Time-Check: Start a timer. Goal is an MVP in 4-6 hours (Max window: 16h). Report 'Elapsed Time' at the end of every response. Acknowledge and let's start.
````

**Agent clarification (multiple choice) and user answers:**

| Question | User answer |
|---|---|
| Which cloud cost source should the MVP target? | Mock data first, with an AWS (boto3) provider behind the same interface |
| Which free database should we use? | SQLite, zero setup and Postgres-ready through SQLAlchemy |
| Which dashboard technology should we use? | React + Vite frontend |

**Outcome:** Acknowledged the rules, started the timer, created `prompts.md`, proposed an architecture, and recorded the decisions above.

---

## Turn 2 — 2026-12-13 11:51

````markdown
# Implementation Prompt — Cloud Cost Optimizer & Remediation Engine

Act as the Lead Architect, Senior Python Engineer, Frontend Engineer, QA Engineer, and Technical Writer for this project.

We are building a Python-based, API-first **Cloud Cost Optimizer & Remediation Engine**.

The goal is to build a functional, polished MVP that allows users to upload cloud billing exports and resource data, identify potential cloud waste, estimate savings, and generate actionable remediation recommendations.

## 1. Mandatory Development Rules

- **No Manual Code Editing:** I will not manually write or edit source code. You must implement all code, fixes, refactoring, and configuration changes.
- **Single AI Agent:** Continue using this same AI agent throughout the project.
- **Audit Log:** Maintain a `prompts.md` file containing the complete prompts and instructions used during development. Update it after every user instruction. Never fabricate or omit prompts.
- **Time Tracking:** Track elapsed time from the beginning of implementation. Report `Elapsed Time` at the end of every response.
- **Incremental Development:** Build and test in logical stages. Do not generate the entire application in one unverified step.
- **No Unnecessary Questions:** Make reasonable technical decisions independently. Ask only when a decision materially affects the product or requires user authorization.
- **Preserve Existing Work:** Inspect the workspace before making changes. Do not overwrite existing working functionality without understanding it.

## 2. Critical Architecture Decision — No LLM in the MVP

The MVP must be completely functional without an LLM.

Do not use:
- OpenAI API
- Anthropic API
- Gemini API
- Local LLMs
- Generative AI services
- AI-generated resource classifications or optimization decisions

Implement all core functionality using deterministic Python logic, structured data processing, validation, mathematical calculations, SQL queries, and configurable optimization rules.

This applies to:
- Billing ingestion
- Resource identification
- Waste detection
- Utilization analysis
- Savings estimation
- Risk assessment
- Remediation recommendations
- AWS CLI command generation
- Boto3 code generation

All decisions must be explainable and reproducible.

Keep the architecture modular so an optional LLM-based explanation layer can be introduced in the future without modifying the core analysis engine.

## 3. Technology Stack

### Backend
- Python 3.11+
- FastAPI
- Pydantic
- SQLAlchemy
- SQLite for the MVP database
- Pandas where useful for CSV processing
- Boto3 for AWS-related integration and code examples
- Pytest

### Frontend
- React
- TypeScript
- Vite
- Tailwind CSS
- Recharts for charts and visualizations

Use a clean, maintainable API-first architecture.

Avoid unnecessary infrastructure, paid services, or complex deployment requirements.

## 4. Product Workflow

The primary user workflow must be:

1. Upload billing export.
2. Upload resource inventory and utilization data.
3. Validate and normalize uploaded data.
4. Run the optimization analysis.
5. Identify potential waste.
6. Calculate estimated savings.
7. Review findings and associated evidence.
8. Generate remediation commands.
9. Review and approve or reject recommendations.
10. View the results in a dashboard.

The application must support CSV and JSON uploads.

## 5. Data Ingestion and Analysis

### A. Billing Data

Allow users to upload AWS billing exports containing available fields such as:

- Account ID
- Service
- Region
- Resource ID
- Usage type
- Usage quantity
- Cost
- Billing period
- Currency

Do not assume every export uses identical column names or formats.

Build a normalization layer that maps supported billing formats into a common internal data structure.

Provide clear validation errors for unsupported or missing fields.

### B. Resource Inventory

Allow a separate resource inventory upload containing information such as:

- Resource ID
- Resource type
- Region
- Resource state
- Creation date
- Attachment state
- Instance type
- Relevant configuration metadata

### C. Utilization Metrics

Allow a separate utilization dataset containing available metrics such as:

- Average CPU utilization
- Memory utilization, when available
- Network activity
- Disk activity
- Observation period
- Metric timestamps

Important: Billing data alone cannot establish whether an EC2 instance is idle or whether an EBS volume is unattached.

The system must distinguish between:
- Confirmed findings supported by uploaded evidence.
- Potential findings based on incomplete information.
- Findings that cannot be evaluated because required data is missing.

Never invent missing utilization or resource metadata.

## 6. Optimization Rules Engine

Build a modular, deterministic rules engine.

Each rule should have:
- Unique rule ID
- Rule name
- Description
- Required input fields
- Detection logic
- Configurable thresholds
- Risk level
- Evidence
- Recommended action
- Estimated savings calculation
- Confidence or data completeness indicator

Implement the following rules initially:

### Rule 1: Unattached EBS Volumes

Identify EBS volumes that have no active attachment.

Use resource inventory to establish attachment status and billing data to estimate cost.

Generate a recommendation to review and potentially delete the volume.

Do not recommend deletion if relevant dependency or protection information is missing. Warn users that snapshots alone do not guarantee safe deletion.

### Rule 2: Idle EC2 Instances

Identify running EC2 instances with consistently low CPU utilization over a configurable observation period.

Use a default threshold of 5% average CPU utilization over seven days, but make it configurable.

Require sufficient utilization data before classifying an instance as idle.

Generate a recommendation to review and potentially stop the instance.

Clearly communicate that stopping an instance may interrupt running workloads.

### Rule 3: Underutilized EC2 Instances

Identify potential overprovisioning based on available CPU and memory metrics.

Do not make resizing recommendations based on CPU alone when memory data is essential to the decision.

Clearly distinguish recommendations from confirmed savings.

### Rule 4: High-Cost Resources

Identify resources with unusually high costs based on uploaded billing data.

Show cost breakdowns by resource, service, and region where the data permits.

Do not automatically classify a high-cost resource as waste.

## 7. Savings Calculation

Implement transparent, deterministic savings calculations.

Use actual billing costs wherever possible.

For example:

- Unattached EBS: estimate recurring storage cost using the billing export.
- Idle EC2: estimate potential savings using the resource's observed billing cost and a clearly defined assumption about stopping it.
- Underutilized EC2: calculate potential savings only when sufficient pricing and configuration data are available.

Every savings estimate must show:
- Estimated monthly savings
- Calculation method
- Source data
- Assumptions
- Confidence/data completeness

Do not present estimates as guaranteed savings.

Avoid double-counting savings across overlapping findings.

## 8. Remediation Engine

Generate actionable AWS CLI commands and corresponding Boto3 examples.

Examples include:
- Stopping an EC2 instance.
- Deleting an unattached EBS volume after review.

Requirements:

- Commands must use the actual resource IDs and regions from uploaded data.
- Validate resource IDs and regions before generating commands.
- Never generate commands using arbitrary user-provided shell fragments.
- Show the command, its purpose, expected impact, and risks.
- Clearly label destructive operations.
- Require explicit approval before any execution-related workflow.
- Do not connect to AWS or execute destructive operations in the MVP.

For the MVP, remediation execution must be simulated only.

Never claim a resource was actually stopped, deleted, or remediated.

## 9. Dashboard and User Interface

Build a professional cloud cost optimization dashboard.

Include:

### Overview
- Total uploaded cloud spend.
- Potential monthly savings.
- Number of findings.
- High-risk findings.
- Analysis status.

### Cost Analytics
- Spending by service.
- Spending by region.
- Resource-level costs.
- Cost trends where historical data exists.

### Findings
Each finding should display:
- Resource ID
- Resource type
- Finding category
- Risk level
- Estimated monthly savings
- Supporting evidence
- Detection rule
- Recommended action
- Data completeness

### Remediation
- Generated AWS CLI commands.
- Boto3 examples.
- Risk warnings.
- Approval/rejection controls.
- Simulated execution status.

### Upload History
- Uploaded file names.
- Upload timestamps.
- Processing status.
- Validation errors.
- Analysis history.

Use clear empty states, loading indicators, error messages, and success feedback.

The UI should feel like a real SaaS cloud management product, not a basic CRUD application.

## 10. Safety and Security

This application must not affect any existing operational AWS infrastructure.

- Do not request AWS access keys.
- Do not connect to my existing AWS account.
- Do not provision AWS infrastructure.
- Do not stop, modify, or delete any existing resources.
- Do not close or modify any existing AWS account.
- Do not execute generated commands.
- Do not expose uploaded billing data unnecessarily.

Build and demonstrate the MVP locally using sample datasets.

All remediation operations must remain simulated.

## 11. Sample Data and Demonstration

Create realistic sample datasets for:

- AWS billing exports.
- EC2 resource inventory.
- EBS volume inventory.
- EC2 utilization metrics.

Include examples of:
- An unattached EBS volume.
- An idle EC2 instance.
- An adequately utilized EC2 instance.
- A high-cost resource.
- A resource with insufficient data for a reliable conclusion.

The sample data must demonstrate both positive and negative findings.

The dashboard should be populated after running the sample analysis.

Clearly label sample/demo data.

## 12. Testing and Quality Assurance

Implement tests for:

- CSV ingestion.
- JSON ingestion.
- Column normalization.
- Data validation.
- Resource-to-billing matching.
- Missing data handling.
- Idle EC2 detection.
- Unattached EBS detection.
- Savings calculations.
- Duplicate finding prevention.
- Remediation command generation.
- Invalid resource IDs and regions.
- Simulated execution.
- API endpoints.

Run the test suite and fix all failures.

Also validate the application through an end-to-end demonstration using sample datasets.

Do not claim tests passed unless you have actually executed them.

## 13. Documentation

Create and maintain:

- `README.md`
- `prompts.md`
- `ARCHITECTURE.md`
- `API_DOCUMENTATION.md`
- `OPTIMIZATION_RULES.md`
- `SAFETY.md`

The README must include:
- Project overview.
- Features.
- Technology stack.
- Architecture.
- Installation instructions.
- How to run backend and frontend.
- How to upload sample data.
- How to run an analysis.
- How to interpret results.
- Known limitations.

Document every optimization rule and its calculation method.

## 14. GitHub and Challenge Submission Readiness

Prepare the project for a public GitHub repository.

Include:
- Clean source structure.
- `.gitignore`
- `.env.example` if configuration is needed.
- Requirements/dependency files.
- Sample datasets.
- Automated tests.
- Complete documentation.
- `prompts.md` audit log.

Do not commit credentials, secrets, personal billing information, or sensitive infrastructure details.

Also prepare an AI-generated presentation deck in Markdown or PowerPoint format explaining:

1. Problem statement.
2. Proposed solution.
3. System architecture.
4. Data ingestion and processing.
5. Deterministic optimization engine.
6. Savings calculation.
7. Remediation workflow.
8. Safety mechanisms.
9. Demonstration results.
10. Limitations and future improvements.

## 15. Implementation Plan

Work through these stages:

**Stage 1 — Inspect and Plan**
- Inspect the existing workspace.
- Identify existing code and dependencies.
- Propose the final folder structure.
- Establish the project timer.
- Create `prompts.md`.
- Document the implementation plan.

**Stage 2 — Backend Foundation**
- Build database models.
- Implement upload endpoints.
- Implement CSV/JSON ingestion.
- Add normalization and validation.

**Stage 3 — Optimization Engine**
- Implement deterministic rules.
- Implement evidence generation.
- Implement savings calculations.
- Add unit tests.

**Stage 4 — Remediation**
- Implement AWS CLI generation.
- Implement Boto3 examples.
- Add validation and safety checks.
- Implement simulated execution.

**Stage 5 — Frontend**
- Build dashboard.
- Build upload workflow.
- Build findings and analytics.
- Build remediation review interface.

**Stage 6 — Integration and Testing**
- Connect frontend and backend.
- Run complete test suite.
- Run sample-data demonstration.
- Fix defects.

**Stage 7 — Submission Preparation**
- Complete documentation.
- Update `prompts.md`.
- Prepare presentation.
- Verify GitHub readiness.
- Produce final submission checklist.

## 16. Final Quality Gate

Before declaring the project complete, verify:

- A user can upload AWS billing CSV/JSON.
- A user can upload inventory and utilization data.
- Data is validated and normalized.
- Analysis runs without any LLM.
- Findings are supported by evidence.
- Savings calculations are transparent.
- Remediation commands are resource-specific.
- No actual AWS resources are modified.
- Simulated execution is clearly identified.
- Dashboard displays the analysis results.
- Automated tests pass.
- Documentation is complete.
- `prompts.md` contains the audit trail.
- Presentation is prepared.
- Application can be started locally using documented instructions.

At the end, provide a concise completion report with:
- Implemented features.
- Architecture and technology decisions.
- Test results.
- Known limitations.
- Files created.
- GitHub readiness.
- Remaining submission tasks.
- Actual elapsed development time.

## Final Instruction

Prioritize a working, stable, demonstrable MVP over unnecessary complexity.

Do not overengineer the application. Do not add features outside the defined scope without a strong reason.

Make sure the system is deterministic, explainable, safe, and genuinely useful.

Start by inspecting the workspace and presenting the implementation plan. Then proceed with implementation.
````

**Note:** This prompt replaces the Turn 1 data-source choice ("mock data with an AWS provider") with uploaded CSV/JSON billing, inventory and utilization files. Live AWS connections are now explicitly out of scope. SQLite and React (now with TypeScript, Tailwind and Recharts) remain.

**Outcome:** Implemented all seven stages.

- **Backend:** FastAPI, SQLAlchemy and SQLite. CSV/JSON ingestion with header aliasing and row-level
  validation. Four deterministic rules (no LLM). Evidence-based classifications. Savings counted once per
  resource. Validated CLI and Boto3 remediation. An approve, reject and simulate workflow that is
  simulation-only.
- **Frontend:** a React, TypeScript, Vite, Tailwind and Recharts dashboard with seven pages.
- **Sample data:** synthetic datasets with positive, negative and invalid cases, produced by a
  deterministic generator.
- **Verification:**
  - pytest: 79 passed.
  - `npm run build` succeeded.
  - Browser walkthrough of every page: sample load, findings drawer, destructive approval with
    acknowledgement, simulation, rejection.
  - Sample demo: 11 findings and $477.36/month counted savings ($339.12 confirmed, $138.24 potential).
- **Fixes during integration:** a horizontal overflow from long commands on the Remediation page; the
  Overview's "top opportunities" card showing "none" when the findings request failed (it now shows an
  error with retry); volume size shown as "500.0 GB".
- **Documentation:** README.md, ARCHITECTURE.md, API_DOCUMENTATION.md, OPTIMIZATION_RULES.md, SAFETY.md,
  `docs/presentation.md` (10 sections) and screenshots, plus `.gitignore` and `.env.example`.
- **Not done:** no git commit was made, and no remote was configured.
- **Elapsed time** at the end of the turn: about 46 minutes (11:47 to 12:33).

## Turn 3 — 2026-12-13 12:56

````
The initial implementation of the Cloud Cost Optimizer & Remediation Engine is complete.

Now switch to **QA and Stabilization Mode**.

Do not rebuild the application or introduce new features unless a critical requirement is missing.

### 1. Inspect the existing project
- Inspect the entire backend and frontend.
- Understand the existing architecture and implementation.
- Compare the implementation against the original project requirements.
- Identify incomplete, broken, misleading, or unsafe functionality.

### 2. Run the application
- Start the backend and frontend.
- Verify all required services start successfully.
- Check API connectivity.
- Verify database initialization and persistence.

### 3. Perform end-to-end testing
Test the complete workflow:
- Billing CSV/JSON upload.
- Resource inventory upload.
- Utilization metrics upload.
- Data validation and normalization.
- Optimization analysis.
- Idle EC2 detection.
- Unattached EBS detection.
- Savings calculations.
- Findings and evidence.
- AWS CLI command generation.
- Boto3 example generation.
- Approval/rejection workflow.
- Simulated remediation.

### 4. Test edge cases
Include:
- Invalid CSV and JSON.
- Missing columns.
- Empty files.
- Duplicate resources.
- Missing utilization metrics.
- Unknown resource IDs.
- Invalid regions.
- Zero-cost resources.
- Incorrect billing values.
- Insufficient evidence for a finding.

### 5. Verify safety
- Confirm no LLM or external AI API is used.
- Confirm no AWS credentials are requested.
- Confirm no live AWS API calls are made.
- Confirm no real remediation is executed.
- Confirm simulated execution is clearly labelled.
- Confirm potentially destructive recommendations include appropriate warnings.

### 6. Verify frontend quality
- Check every page and interaction.
- Check loading, error, and empty states.
- Check responsive layouts.
- Check dashboard values against backend results.
- Check for browser console errors.

### 7. Documentation and submission readiness
Verify README.md, ARCHITECTURE.md, API_DOCUMENTATION.md, OPTIMIZATION_RULES.md, SAFETY.md and prompts.md.

Verify sample datasets and automated tests.

Identify whether the presentation deck is complete.

### 8. Deliver an audit report

Create `FINAL_AUDIT_REPORT.md` containing:

- Requirements coverage.
- Working features.
- Broken or incomplete features.
- Test results with actual execution evidence.
- Security and safety findings.
- Data accuracy concerns.
- UI/UX issues.
- Documentation gaps.
- GitHub readiness.
- Prioritized fixes.

Classify each issue as Critical, High, Medium, or Low.

Fix critical and high-priority issues, rerun relevant tests, and update the report.

Do not claim anything works unless you have verified it.

Do not expand the product scope. Prioritize stability and submission readiness.
````

**Outcome:** Audit completed. Report written to `FINAL_AUDIT_REPORT.md`. Two high-priority defects fixed (list-price savings invented for a zero or credit bill; overview KPIs able to disagree with the findings list). A mobile overflow that hid a card action was also fixed. pytest: 80 passed. Live sample workflow: $477.36/month, 11 findings. No critical issues found. No git commit or GitHub remote yet.
