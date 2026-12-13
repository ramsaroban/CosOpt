# Optimization Rules

CosOpt's analysis is a set of **pure, deterministic functions**. Given the same uploads and thresholds,
they always produce the same findings. No machine learning, LLM or external service is involved. Each run
stores the thresholds it used. The live definitions are also available from `GET /api/rules` and on the
dashboard's *Rules Engine* page.

## Shared concepts

### Analysis context

Before the rules run, the uploaded data is assembled into an `AnalysisContext` (`backend/app/engine/context.py`):

| Concept | Definition |
|---|---|
| Resources | Inventory records keyed by resource ID. If several uploads contain the same resource, the latest upload wins. |
| Monthly run-rate | A resource's billed cost in the **latest billing period** present in the billing data. If daily line items cover only part of that month, the cost is extrapolated linearly: `cost / days covered × days in month`. |
| Reference date | The latest date found *in the data* (utilization timestamps, billing dates, resource creation dates), never the wall clock. Ages and lookback windows are therefore reproducible. |
| Utilization summary | Per resource, over the last 30 days before the latest metric: a period-weighted mean of the CPU and memory averages, the maximum of the peaks, network MB/day, the number of distinct observed days, and the number of datapoints. |
| Billing-to-resource join | By resource ID. ARNs are reduced to their resource ID, for example `arn:aws:ec2:us-east-1:123456789012:volume/vol-…` becomes `vol-…`. |

### Classification

| Classification | Used when | Savings counted |
|---|---|---|
| `confirmed` | Every condition of the rule is satisfied by uploaded evidence | Yes |
| `potential` | The rule fires, but a signal weakens it (young volume, high network traffic), or the finding is a recommendation (rightsizing) | Yes, reported separately |
| `insufficient_data` | A required input is missing; the finding states exactly what to upload | No |
| `informational` | Visibility only (high cost is not waste) | No |

### Data completeness and confidence

Each rule defines a list of data checks (for example *billing cost present*, *tags known*). **Data
completeness** is the fraction of checks that pass, and the failing checks are listed under `missing_data`.
**Confidence** is derived from that fraction:

| Condition | Confidence |
|---|---|
| Classification is `insufficient_data` | low |
| Completeness ≥ 0.8 and classification is confirmed or informational | high |
| Completeness ≥ 0.8 and classification is potential | medium |
| Completeness ≥ 0.5 | medium |
| Otherwise | low |

### Savings counting (no double counting)

`backend/app/engine/savings.py`:

1. **Deduplication.** There is at most one finding per (rule, resource).
2. **Eligibility.** A finding is eligible only when it is confirmed or potential, has an estimate above
   zero, and carries no `excluded_reason` (protected resources carry one).
3. **One contribution per resource.** If several eligible findings target the same resource, the confirmed
   one wins, then the larger estimate. Only that finding has `savings_counted = true`.
4. **Ordering.** The idle rule runs before the rightsizing rule, and the rightsizing rule skips instances
   already flagged idle. Stopping and resizing the same instance therefore never both count.

The headline figure is the sum of counted findings, split into confirmed and potential.

### Reference prices

`backend/app/aws_reference.py` contains AWS public On-Demand Linux list prices for us-east-1 (t3, m5, m6i,
c5 and r5 families) and EBS prices per GB-month (gp2, gp3, io1, io2, st1, sc1, standard). A month is 730
hours. Reference prices are used **only when a resource has no billing line items**, and estimates based
on them are labelled `reference_price_estimate`. Billing data always takes precedence. A latest-period
cost of zero or a net credit is not replaced with a list price: the finding keeps the billed amount
and estimates no savings (`billed_non_positive`).

---

## EBS-UNATTACHED-001: Unattached EBS volume

EBS volumes with no active attachment keep incurring storage (and provisioned IOPS) charges.

**Inputs**

- Required: inventory `resource_id`, `region`, and an attachment signal (`attachment_state`, `attached_to`,
  or the AWS volume `state`).
- Optional: billing cost, `size_gb`, `volume_type`, tags, snapshot fields (`last_snapshot_date`,
  `snapshot_count`, `has_recent_snapshot`, `latest_snapshot_id`), `created_at`.

**Threshold**

| Name | Default | Meaning |
|---|---|---|
| `min_volume_age_days` | 7 | Volumes younger than this are only `potential`, because they may be awaiting attachment |

**Logic**

1. Attachment status is taken from `attachment_state`, then `attached_to`, then the AWS `state`
   (`available` means unattached; `in-use` means attached).
2. An attached volume produces no finding.
3. Unknown attachment status produces an `insufficient_data` finding that asks for the attachment
   information.
4. A volume billed under an EBS usage type but **absent from the inventory** produces an
   `insufficient_data` finding that asks for it to be added.
5. A **protected** volume (tag key `DoNotDelete`, `Protected`, `Retain`, `cosopt:protect`, and similar
   with a non-false value, or a truthy `deletion_protection` attribute) is reported with low risk and **no
   action**. Its savings carry `excluded_reason` and are not counted.
6. Deletion is recommended (`delete_volume`, **high risk**, destructive) **only when snapshot information
   and tags are both known** and no protection marker exists.
7. Otherwise the recommended action is the non-destructive `snapshot_volume` (medium risk): identify the
   owner, snapshot as a precaution, and re-run with the missing data.
8. Every finding includes this warning: *a snapshot alone does not guarantee safe deletion. Restoring
   creates a new volume ID, applications or launch templates may still reference this volume, and
   snapshot access depends on KMS keys and permissions.*

**Savings**

```
billing_run_rate:          savings = billed cost of the volume in the latest billing period
reference_price_estimate:  savings = size_gb × reference price per GB-month for the volume type
```

Snapshot storage created before deletion is billed separately and is not deducted. This is stated in the
finding's assumptions.

**Completeness checks**: attachment state, billing cost, size and type, tags, snapshot status,
`created_at`.

---

## EC2-IDLE-001: Idle EC2 instance

Running instances with consistently low CPU utilization.

**Inputs**

- Required: inventory `state = running`, and CPU averages covering at least `min_observation_days`.
- Optional: billing cost, `cpu_max`, network in/out, `instance_type`, tags.

**Thresholds**

| Name | Default | Meaning |
|---|---|---|
| `cpu_avg_threshold` | 5 % | The average CPU must be below this |
| `cpu_peak_threshold` | 15 % | The peak CPU must also be below this (consistently low, not bursty) |
| `min_observation_days` | 7 | Minimum distinct days with metrics, within the 30-day lookback |
| `network_mb_per_day_threshold` | 500 | Above this, the finding is downgraded to `potential` |

**Logic**

1. Only `running` instances are evaluated. An unknown state produces `insufficient_data`.
2. Missing CPU metrics, or fewer than `min_observation_days` observed days, produce `insufficient_data`.
   Billing data alone never establishes that an instance is idle.
3. The instance is idle when `cpu_avg < cpu_avg_threshold` **and** `cpu_peak < cpu_peak_threshold`. If
   no peak data was uploaded, only the average is checked.
4. Network traffic above `network_mb_per_day_threshold` suggests network-bound work, so the finding
   becomes `potential`.
5. Instances tagged `Environment`/`Env`/`Stage`/`Tier` = `prod`/`production`/`prd`/`live`, or named with a
   `prod` token, are
   **high risk**. Otherwise the risk is medium.
6. The action is `stop_instance`. Every finding warns that **stopping interrupts any running workload**,
   that instance-store data is lost, and that public IPs change unless an Elastic IP is attached.

**Savings**

```
billing_run_rate:          savings = billed compute cost in the latest billing period
reference_price_estimate:  savings = hourly On-Demand price × 730
```

Attached EBS storage continues to be billed while an instance is stopped, and is not included in these
savings.

---

## EC2-UNDERUTIL-001: Underutilized EC2 instance (rightsizing)

Running instances whose CPU **and memory** indicate over-provisioning.

**Inputs**

- Required: `state = running`, `instance_type`, CPU over `min_observation_days`, and memory metrics
  (required before any resize is recommended).
- Optional: billing cost, `cpu_max`, `memory_max`.

**Thresholds**

| Name | Default | Meaning |
|---|---|---|
| `cpu_avg_threshold` | 20 % | The average CPU must be below this |
| `cpu_peak_threshold` | 50 % | The peak CPU must be below this |
| `memory_avg_threshold` | 40 % | The average memory must be below this |
| `memory_peak_threshold` | 60 % | The peak memory must be below this |
| `min_observation_days` | 7 | Minimum distinct observed days |
| `max_projected_utilization` | 80 % | Projected peaks on the target type must stay below this |

**Logic**

1. Instances already flagged by EC2-IDLE-001 are skipped.
2. The instance is a candidate when `cpu_avg < 20` and `cpu_peak < 50`.
3. **CPU alone is never enough.** Without memory metrics the finding is `potential` with **no savings and
   no action**, and it asks for CloudWatch agent `mem_used_percent` data.
4. With memory metrics, the average memory must be below 40 % and the peak below 60 %.
5. The target is **one size smaller in the same family** (for example `m5.2xlarge` becomes `m5.xlarge`).
   If no smaller size exists in the reference table, no recommendation is made.
6. Projection: `projected peak CPU = peak CPU × (current vCPU / target vCPU)` and `projected peak memory =
   peak memory × (current GiB / target GiB)`. Both must stay below `max_projected_utilization`.
7. Rightsizing findings are always **`potential`**, never confirmed savings. The action is
   `resize_instance` (stop, modify type, start), which is disruptive.

**Savings**

```
billing_x_price_ratio:     savings = billed monthly cost × (1 − target hourly price / current hourly price)
reference_price_estimate:  savings = (current hourly − target hourly) × 730
```

The price ratio comes from reference On-Demand prices. Regional and discounted pricing (Reserved
Instances, Savings Plans) can change the real figure.

---

## COST-HIGH-001: High-cost resource (informational)

Resources whose monthly cost is unusually high compared with the rest of the estate. **A high cost is not
waste**, so these findings are informational, claim no savings, and generate no remediation.

**Thresholds**

| Name | Default | Meaning |
|---|---|---|
| `min_monthly_cost` | 250 | The run-rate must be at least this absolute amount |
| `median_multiplier` | 3 | The run-rate must be at least this multiple of the median resource run-rate |
| `min_resources_for_median` | 3 | With fewer billed resources than this, only the absolute threshold applies |

**Logic**: a resource is flagged when `run_rate ≥ min_monthly_cost` **and** `run_rate ≥
median_multiplier × median(run_rate of all billed resources)`. The recommendation is to review whether the
spend is expected and to consider commitments or architecture changes.

---

## Worked results on the sample dataset

The synthetic sample data (`sample_data/`, documented in `sample_data/SCENARIOS.md`) produces 11 findings
and **$477.36/month** of counted savings: $339.12 confirmed and $138.24 potential.

| Resource | Rule | Classification | Savings | Why |
|---|---|---|---|---|
| `vol-…0003` (io1 200 GB) | EBS | confirmed | $220.00 | Unattached and billed $220. Snapshot info is missing, so the action is to snapshot first, not delete |
| `i-…0004` (m5.2xlarge) | Underutilized | potential | $138.24 | CPU and memory both low; projected to fit m5.xlarge (price ratio 0.5) |
| `i-…0002` (m5.large) | Idle | confirmed | $69.12 | 1.66 % average CPU with low peaks |
| `vol-…0002` (gp2 500 GB) | EBS | confirmed | $50.00 | Unattached, tags and snapshots known, so deletion is recommended (high risk) |
| `vol-…0009` (st1 1000 GB) | EBS | confirmed | $45.00 (not counted) | Protected by a `DoNotDelete` tag |
| `i-…0005` (c5.xlarge) | Underutilized | potential | none | Low CPU but no memory metrics |
| `vol-…0004` | EBS | insufficient data | none | Attachment status unknown |
| `vol-…0005` | EBS | insufficient data | none | Billed but missing from inventory |
| `i-…0006` | Idle | insufficient data | none | Only 3 days of metrics |
| `i-…0003`, `i-…0004` | High cost | informational | none | Run-rate far above the median |

Negative cases (`i-…0001`, `i-…0007` (stopped), `i-…0008`, and the attached volumes) correctly produce no
waste finding.

## Adding a rule

Subclass `Rule` in `backend/app/engine/rules/`, declare a `RuleMeta` (inputs, thresholds, logic and
savings method), implement `evaluate(ctx, thresholds)` returning `FindingDraft`s through `self.draft(...)`,
and register the rule in `rules/__init__.py`. Thresholds, validation of overrides, deduplication, savings
counting, persistence and the API all work without further changes. Remediation requires an action
builder in `remediation/generator.py`.
