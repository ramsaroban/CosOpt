# API Documentation

Base URL: `http://127.0.0.1:8000`. Interactive OpenAPI docs are served at `/docs`, and the schema at
`/openapi.json`.

All requests and responses are JSON, except file uploads, which use `multipart/form-data`. There is no
authentication, because CosOpt is a local, single-user tool (see [SAFETY.md](SAFETY.md)). Timestamps are
naive UTC in ISO 8601 format. Monetary values are numbers in the currency of the billing data (`USD` in
the samples).

Errors use FastAPI's standard shape, `{"detail": "<message>"}`:

| Status | Meaning |
|---|---|
| 404 | Unknown dataset type, or the upload, finding, remediation or run was not found |
| 409 | Invalid remediation workflow transition |
| 413 | Upload larger than `COSOPT_MAX_UPLOAD_MB` (default 10 MB) |
| 422 | Request validation error, or an unknown or negative threshold override |
| 500 | Analysis failed, or the sample files are missing |

## Endpoint summary

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Liveness and safety mode |
| POST | `/api/uploads/{dataset_type}` | Upload a billing, inventory or utilization file |
| GET | `/api/uploads` | List uploads |
| GET | `/api/uploads/{upload_id}` | Get one upload, with its validation report |
| DELETE | `/api/uploads/{upload_id}` | Delete an upload and its records |
| POST | `/api/analysis/run` | Run the rules engine (optional threshold overrides) |
| GET | `/api/analysis/runs` | List analysis runs, newest first |
| GET | `/api/analysis/latest` | Latest completed run, or `null` |
| GET | `/api/analysis/runs/{run_id}` | Get one run |
| GET | `/api/rules` | Rule definitions, default thresholds, logic and savings methods |
| GET | `/api/findings` | List findings (filterable) |
| GET | `/api/findings/{finding_id}` | Get one finding |
| GET | `/api/remediations` | List remediations |
| GET | `/api/remediations/{remediation_id}` | Get one remediation |
| POST | `/api/remediations/{remediation_id}/approve` | Approve (destructive actions need an acknowledgement) |
| POST | `/api/remediations/{remediation_id}/reject` | Reject |
| POST | `/api/remediations/{remediation_id}/simulate` | Simulate an approved remediation (no AWS call) |
| GET | `/api/dashboard/overview` | KPIs, analysis status and dataset counts |
| GET | `/api/dashboard/costs` | Cost breakdowns and trend |
| POST | `/api/demo/load` | Replace all data with the synthetic sample data (and analyse it) |
| POST | `/api/data/reset` | Delete all uploads, runs, findings and remediations |

---

## System

### `GET /api/health`

```json
{"status": "ok", "version": "1.0.0", "execution_mode": "simulation_only", "llm_used": false}
```

## Uploads

### `POST /api/uploads/{dataset_type}`

`dataset_type` is one of `billing`, `inventory` or `utilization`. Send the file as the multipart field
`file`. The format (CSV or JSON) is detected from the file extension and content.

```bash
curl -F file=@sample_data/inventory/ec2_describe_instances.json \
     http://127.0.0.1:8000/api/uploads/inventory
```

Response `201`. Rows that fail validation are rejected individually, with their file row number; valid
rows are stored.

```json
{
  "id": 5,
  "filename": "inventory_with_row_errors.csv",
  "dataset_type": "inventory",
  "file_format": "csv",
  "detected_layout": "csv",
  "status": "processed_with_errors",
  "is_sample": false,
  "uploaded_at": "2026-12-13T06:44:28.466338",
  "total_rows": 4,
  "accepted_rows": 1,
  "rejected_rows": 3,
  "errors": [
    "Row 3: resource ID 'i-NOT-A-REAL-ID' is not a valid ec2_instance ID",
    "Row 4: resource_type 'ec2_instance' does not match resource ID 'vol-0a1b2c3d4e5f60002'",
    "Row 5: region 'moon-base-1' is not a recognized AWS region"
  ],
  "warnings": ["No tags column found; protection/ownership tags cannot be checked."],
  "column_mapping": {"resource_id": "resource_id", "resource_type": "resource_type", "region": "region", "state": "state"}
}
```

`status` values:

- `processed`: all rows were accepted.
- `processed_with_errors`: some rows were rejected.
- `failed`: nothing was stored, for example because a required column is missing. A failed upload is
  still returned with `201` and its `errors`:

```json
{"status": "failed", "errors": [
  "Missing required column: 'cost' (accepted headers: cost, unblended_cost, line_item_unblended_cost, line_item_net_unblended_cost, blended_cost, line_item_blended_cost).",
  "Columns found in file: Service, Region, Month."
]}
```

`detected_layout` identifies the JSON adapter that was used: `describe_instances`, `describe_volumes`,
`cost_explorer`, `records`, and so on. `column_mapping` maps each canonical field to the original header.

**Required fields**

| Dataset | Required | Common optional fields |
|---|---|---|
| billing | `cost`; `service`; `billing_period` or `usage_date` | `account_id`, `region`, `resource_id` (ARNs accepted), `usage_type`, `usage_quantity`, `currency` |
| inventory | `resource_id`; `region` (an availability zone column such as `us-east-1a` also works) | `resource_type`, `instance_type`, `state`, `volume_type`, `size_gb`, `attachment_state`, `attached_to`, `tags`, `created_at`, `name` |
| utilization | `resource_id`; `timestamp`; `cpu_avg` or `memory_avg` | `cpu_max`, `memory_max`, `network_in_bytes`, `network_out_bytes`, `disk_read_bytes`, `disk_write_bytes`, `period_hours` |

These are canonical names; each has several accepted aliases (see `backend/app/ingestion/columns.py`).
Inventory columns that are not recognised, such as `last_snapshot_date`, `snapshot_count` or
`deletion_protection`, are kept in the resource's `attributes`, where the rules can read them.

### `GET /api/uploads` and `GET /api/uploads/{upload_id}`

Return `UploadOut` objects (shape as above). The list is ordered newest first.

### `DELETE /api/uploads/{upload_id}`

```json
{"message": "Upload 5 and its records were deleted. Re-run the analysis to refresh results."}
```

## Analysis

### `POST /api/analysis/run`

The body is optional. Threshold overrides are given per rule; unknown rules or keys, and negative values,
return `422`.

```json
{"thresholds": {"EC2-IDLE-001": {"cpu_avg_threshold": 3, "min_observation_days": 14}}}
```

```json
{"detail": "Unknown threshold 'bogus' for EC2-IDLE-001. Allowed: cpu_avg_threshold, cpu_peak_threshold, min_observation_days, network_mb_per_day_threshold."}
```

Response `201` (`AnalysisRunOut`):

```json
{
  "id": 1,
  "started_at": "2026-12-13T06:39:42.10",
  "completed_at": "2026-12-13T06:39:42.15",
  "status": "completed",
  "is_sample": true,
  "thresholds": {"EBS-UNATTACHED-001": {"min_volume_age_days": 7.0}, "...": {}},
  "upload_ids": [1, 2, 3, 4],
  "summary": {
    "total_spend": 6113.83,
    "latest_period": "2026-11",
    "latest_period_spend": 2000.54,
    "billing_periods": ["2026-09", "2026-10", "2026-11"],
    "currency": "USD",
    "potential_monthly_savings": 477.36,
    "savings_by_classification": {"confirmed": 339.12, "potential": 138.24},
    "savings_by_rule": {"EBS-UNATTACHED-001": 270.0, "EC2-IDLE-001": 69.12, "EC2-UNDERUTIL-001": 138.24},
    "findings_total": 11,
    "actionable_findings": 6,
    "high_risk_findings": 1,
    "by_classification": {"confirmed": 4, "insufficient_data": 3, "potential": 2, "informational": 2},
    "by_risk": {"high": 1, "medium": 3, "low": 7},
    "by_rule": {"EBS-UNATTACHED-001": 5, "EC2-IDLE-001": 2, "EC2-UNDERUTIL-001": 2, "COST-HIGH-001": 2},
    "insufficient_data_findings": 3,
    "duplicate_findings_prevented": 0,
    "resources_in_inventory": 16,
    "resources_with_billing": 19,
    "resources_with_utilization": 7,
    "reference_date": "2026-11-30T00:00:00",
    "data_warnings": [],
    "llm_used": false,
    "remediations_generated": 4,
    "remediations_skipped": [],
    "thresholds_customized": false
  },
  "error": null
}
```

### `GET /api/analysis/runs`, `GET /api/analysis/latest`, `GET /api/analysis/runs/{run_id}`

Return `AnalysisRunOut` objects. `latest` returns `null` when no run has completed.

### `GET /api/rules`

Returns a list of rule definitions: `rule_id`, `name`, `description`, `category`, `required_inputs`,
`optional_inputs`, `thresholds` (the defaults), `threshold_descriptions`, `default_risk_level`,
`detection_logic` (a list of steps) and `savings_method`. See [OPTIMIZATION_RULES.md](OPTIMIZATION_RULES.md).

## Findings

### `GET /api/findings`

Query parameters (all optional): `run_id` (defaults to the latest completed run), `classification`
(`confirmed`, `potential`, `insufficient_data` or `informational`), `risk_level` (`high`, `medium` or
`low`), `rule_id` and `resource_id`. Results are ordered by classification, then by savings (descending),
then by risk.

### `GET /api/findings/{finding_id}`

```json
{
  "id": 1,
  "run_id": 1,
  "rule_id": "EBS-UNATTACHED-001",
  "rule_name": "Unattached EBS volume",
  "category": "unattached_storage",
  "classification": "confirmed",
  "risk_level": "high",
  "resource_id": "vol-0a1b2c3d4e5f60002",
  "resource_type": "ebs_volume",
  "region": "us-east-1",
  "account_id": "123456789012",
  "title": "Unattached EBS volume vol-0a1b2c3d4e5f60002",
  "description": "vol-0a1b2c3d4e5f60002 (gp2, 500 GB) in us-east-1 has no active attachment and still incurs storage charges.",
  "monthly_cost": 50.0,
  "estimated_monthly_savings": 50.0,
  "savings_counted": true,
  "savings_calculation": {
    "method": "billing_run_rate",
    "formula": "monthly savings = billed cost of the volume in the latest billing period",
    "inputs": {"latest_period": "2026-11", "monthly_cost": 50.0},
    "source": "billing export (3 line items for vol-0a1b2c3d4e5f60002); Total billed cost for this resource in 2026-11.",
    "assumptions": [
      "Deleting the volume stops its recurring storage charge.",
      "Snapshot storage created before deletion is billed separately and is not deducted."
    ]
  },
  "evidence": [
    {"label": "Attachment status", "value": "unattached",
     "source": "inventory.state = 'available' (AWS volume state meaning no attachment)"},
    {"label": "Snapshot information", "value": {"last_snapshot_date": "2026-06-30", "snapshot_count": "4"}, "source": "inventory"},
    {"label": "Tags", "value": {"Owner": "data-eng", "Project": "legacy-etl"}, "source": "inventory.tags"}
  ],
  "recommended_action": "Confirm with the owner that the volume is no longer needed, create a final snapshot, then delete the volume. Deletion is irreversible.",
  "action_type": "delete_volume",
  "action_params": {},
  "data_completeness": 1.0,
  "confidence": "high",
  "missing_data": [],
  "warnings": ["A snapshot alone does not guarantee safe deletion: ..."],
  "remediation_id": 1,
  "remediation_status": "pending"
}
```

`savings_counted` is `true` only for the single finding per resource that contributes to totals. A
`savings_calculation.excluded_reason` field explains any exclusion, such as a protected resource.

## Remediation

The workflow is `pending`, then `approved` or `rejected`, then `simulated` (approved remediations only).
Invalid transitions return `409`.

### `GET /api/remediations`

Query parameters: `run_id` (defaults to the latest completed run) and `status`.

### `GET /api/remediations/{remediation_id}`

```json
{
  "id": 3,
  "finding_id": 6,
  "run_id": 1,
  "resource_id": "i-0a1b2c3d4e5f60002",
  "region": "us-east-1",
  "action_type": "stop_instance",
  "title": "Stop idle EC2 instance i-0a1b2c3d4e5f60002",
  "destructive": false,
  "disruptive": true,
  "purpose": "Stop compute charges for an instance with consistently low utilization.",
  "expected_impact": "Instance i-0a1b2c3d4e5f60002 stops; On-Demand compute charges end. EBS volumes are retained and still billed. ...",
  "risks": ["Any workload running on the instance is interrupted.", "Instance-store (ephemeral) data is lost.", "..."],
  "prerequisites": ["Owner confirmation that the instance is not needed.", "Optional: create an AMI backup (step 1)."],
  "cli_steps": [
    {"step": 1, "description": "Optional backup: create an AMI without rebooting",
     "command": "aws ec2 create-image --instance-id i-0a1b2c3d4e5f60002 --name \"cosopt-pre-stop-i-0a1b2c3d4e5f60002\" --no-reboot --region us-east-1",
     "destructive": false, "optional": true},
    {"step": 2, "description": "Dry run: verify permissions without making changes",
     "command": "aws ec2 stop-instances --instance-ids i-0a1b2c3d4e5f60002 --region us-east-1 --dry-run",
     "destructive": false, "optional": false}
  ],
  "boto3_code": "\"\"\"CosOpt generated remediation - REVIEW BEFORE USE. ... DRY_RUN defaults to True ...\"\"\"\nimport boto3\n...",
  "status": "pending",
  "reviewer": null,
  "review_note": null,
  "reviewed_at": null,
  "simulated_at": null,
  "simulation_log": [],
  "created_at": "2026-12-13T06:39:42.152940",
  "execution_mode": "simulation_only",
  "finding_title": "Idle EC2 instance i-0a1b2c3d4e5f60002",
  "estimated_monthly_savings": 69.12,
  "risk_level": "medium",
  "rule_id": "EC2-IDLE-001"
}
```

Action types: `delete_volume` (destructive), `snapshot_volume`, `stop_instance` (disruptive) and
`resize_instance` (disruptive).

### `POST /api/remediations/{remediation_id}/approve`

```json
{"reviewer": "alice", "note": "Owner confirmed", "acknowledge_destructive": true}
```

All fields are optional (`reviewer` defaults to `"reviewer"`). Approving a destructive remediation without
`"acknowledge_destructive": true` returns `409`:

```json
{"detail": "This remediation is destructive. Set acknowledge_destructive=true to approve it."}
```

### `POST /api/remediations/{remediation_id}/reject`

```json
{"reviewer": "alice", "note": "Volume is used for quarterly restores"}
```

### `POST /api/remediations/{remediation_id}/simulate`

No body. Only `approved` remediations can be simulated:

```json
{"detail": "Only approved remediations can be simulated (current status: pending)."}
```

A successful response sets `status` to `simulated` and writes one log entry per CLI step, plus a summary
entry:

```json
{
  "remediation": {
    "status": "simulated",
    "simulation_log": [
      {"step": 1, "description": "Re-verify the volume is still unattached",
       "command": "aws ec2 describe-volumes --volume-ids vol-0a1b2c3d4e5f60002 --region us-east-1 ...",
       "destructive": false,
       "result": "SIMULATED - not executed. No AWS API was called and no resource was changed.",
       "would_affect": "vol-0a1b2c3d4e5f60002 (us-east-1)"},
      {"step": 5, "description": "Simulation summary", "command": null, "destructive": false,
       "result": "Simulation completed at 2026-12-13 06:21:30 UTC. Resource vol-0a1b2c3d4e5f60002 was NOT modified.",
       "would_affect": null}
    ]
  },
  "simulated": true,
  "aws_api_called": false,
  "message": "Simulation complete for vol-0a1b2c3d4e5f60002. No AWS API was called; the resource was not modified."
}
```

## Dashboard

### `GET /api/dashboard/overview`

Returns the latest run's KPIs plus:

- `analysis_status`: `not_run`, `stale` (the uploads changed since the last run) or `completed`.
- `remediation_status`: counts by status.
- `datasets`: upload and record counts per dataset type.

```json
{
  "analysis_status": "completed",
  "latest_run_id": 1,
  "latest_run_at": "2026-12-13T06:39:42.153791",
  "total_spend": 6113.83,
  "currency": "USD",
  "latest_period": "2026-11",
  "latest_period_spend": 2000.54,
  "potential_monthly_savings": 477.36,
  "savings_by_classification": {"confirmed": 339.12, "potential": 138.24},
  "savings_by_rule": {"EBS-UNATTACHED-001": 270.0, "EC2-IDLE-001": 69.12, "EC2-UNDERUTIL-001": 138.24},
  "findings_total": 11,
  "actionable_findings": 6,
  "high_risk_findings": 1,
  "by_classification": {"confirmed": 4, "insufficient_data": 3, "potential": 2, "informational": 2},
  "by_risk": {"high": 1, "medium": 3, "low": 7},
  "data_warnings": [],
  "remediation_status": {"pending": 3, "rejected": 1},
  "datasets": {"billing": {"uploads": 1, "records": 63}, "inventory": {"uploads": 2, "records": 16},
               "utilization": {"uploads": 1, "records": 87}}
}
```

### `GET /api/dashboard/costs`

Computed directly from the billing records, so it works before any analysis has run.

```json
{
  "periods": ["2026-09", "2026-10", "2026-11"],
  "latest_period": "2026-11",
  "by_service": [{"service": "Amazon EC2", "cost": 5457.71}, {"service": "Amazon RDS", "cost": 373.46}],
  "by_region": [{"region": "us-east-1", "cost": 5069.47}, {"region": "us-west-2", "cost": 862.66}],
  "trend": [{"period": "2026-09", "total": 2049.78, "services": {"Amazon EC2": 1835.61, "Amazon RDS": 123.12}}],
  "resources": [{"resource_id": "i-0a1b2c3d4e5f60003", "service": "Amazon EC2", "region": "us-east-1",
                 "resource_type": "ec2_instance", "name": "analytics-db-primary", "in_inventory": true,
                 "total_cost": 2201.47, "latest_period_cost": 725.76}],
  "resource_count": 19,
  "unattributed_cost": 145.35
}
```

## Demo and data management

### `POST /api/demo/load?run=true`

Deletes **all** existing data, ingests the four synthetic sample files (filenames prefixed `[SAMPLE]`),
and runs the analysis when `run=true` (the default).

```json
{
  "message": "Synthetic sample data loaded and analysed.",
  "uploads": [{"id": 1, "filename": "[SAMPLE] aws_cur_billing_2026-09_to_2026-11.csv", "status": "processed", "accepted_rows": 63}],
  "analysis_run_id": 1
}
```

### `POST /api/data/reset`

Deletes all uploads, records, runs, findings and remediations, and returns a `{"message": ...}` response.
