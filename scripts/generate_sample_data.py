#!/usr/bin/env python3
"""Generate the SYNTHETIC CosOpt demo datasets (deterministic: fixed seed, fixed dates).

All identifiers are fictional. 123456789012 is the AWS documentation placeholder account ID.
Run from the repository root:  python3 scripts/generate_sample_data.py
"""
from __future__ import annotations

import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "sample_data"
ACCOUNT = "123456789012"
PERIODS = [("2026-09-01", 720), ("2026-10-01", 744), ("2026-11-01", 720)]
REGION_PREFIX = {"us-east-1": "", "us-west-2": "USW2-", "eu-west-1": "EU-"}
rng = random.Random(42)


def iid(n: int) -> str:
    return f"i-0a1b2c3d4e5f6{n:04d}"


def vid(n: int) -> str:
    return f"vol-0a1b2c3d4e5f6{n:04d}"


# name, type, hourly price, region, az suffix, state, launch, tags, hours-billed-per-period override, scenario
INSTANCES = [
    (1, "web-prod-1", "m5.xlarge", 0.192, "us-east-1", "a", "running", "2025-01-12T08:00:00Z",
     {"Environment": "production", "Owner": "web-team"}, None, "Adequately utilized (negative finding)"),
    (2, "legacy-batch-worker", "m5.large", 0.096, "us-east-1", "b", "running", "2024-06-03T10:30:00Z",
     {"Environment": "staging", "Owner": "data-eng"}, None, "Idle EC2 instance"),
    (3, "analytics-db-primary", "r5.4xlarge", 1.008, "us-east-1", "a", "running", "2024-11-20T14:00:00Z",
     {"Environment": "production", "Owner": "analytics"}, None, "High-cost resource, well utilized"),
    (4, "api-staging", "m5.2xlarge", 0.384, "us-west-2", "a", "running", "2025-04-02T09:15:00Z",
     {"Environment": "staging", "Owner": "platform"}, None, "Underutilized: rightsizing candidate"),
    (5, "reporting-worker", "c5.xlarge", 0.17, "us-east-1", "c", "running", "2025-07-19T12:00:00Z",
     {"Environment": "staging", "Owner": "bi-team"}, None, "Low CPU but no memory metrics"),
    (6, "new-service-canary", "t3.medium", 0.0416, "us-east-1", "b", "running", "2026-11-26T16:00:00Z",
     {"Environment": "development", "Owner": "platform"}, [0, 0, 104], "Insufficient utilization data"),
    (7, "dev-sandbox", "t3.large", 0.0832, "us-east-1", "a", "stopped", "2025-02-01T09:00:00Z",
     {"Environment": "development", "Owner": "jdoe"}, [720, 240, 0], "Stopped instance (not evaluated)"),
    (8, "eu-web-1", "t3.large", 0.0832, "eu-west-1", "a", "running", "2025-09-09T07:45:00Z",
     {"Environment": "production", "Owner": "web-team"}, None, "Adequately utilized (negative finding)"),
]

# id, region, az, state, type, size, attached_to, created, snapshot_date, snapshot_count, tags, extra iops cost, in_inventory, scenario
VOLUMES = [
    (1, "us-east-1", "a", "in-use", "gp3", 100, iid(1), "2025-01-12", "", "", "Owner=web-team", 0, True, "Attached root volume"),
    (2, "us-east-1", "b", "available", "gp2", 500, "", "2025-02-14", "2026-06-30", "4",
     "Owner=data-eng;Project=legacy-etl", 0, True, "Unattached, full info: deletion candidate"),
    (3, "us-east-1", "c", "available", "io1", 200, "", "2025-08-03", "", "", "", 195.0, True,
     "Unattached io1 with provisioned IOPS, no snapshot info: snapshot first"),
    (4, "us-east-1", "a", "", "gp3", 50, "", "2025-10-01", "", "", "Owner=unknown", 0, True,
     "Attachment status unknown: insufficient data"),
    (5, "us-east-1", "a", "", "gp3", 80, "", "", "", "", "", 0, False, "Billed but missing from inventory"),
    (6, "us-east-1", "a", "in-use", "gp3", 500, iid(3), "2024-11-20", "2026-11-28", "30", "Owner=analytics", 0, True,
     "Attached data volume"),
    (7, "us-west-2", "a", "in-use", "gp3", 100, iid(4), "2025-04-02", "", "", "Owner=platform", 0, True, "Attached root volume"),
    (8, "us-east-1", "a", "in-use", "gp3", 30, iid(7), "2025-02-01", "", "", "Owner=jdoe", 0, True,
     "Root volume of stopped instance"),
    (9, "us-east-1", "b", "available", "st1", 1000, "", "2024-03-10", "2026-11-01", "12",
     "Owner=compliance;DoNotDelete=true", 0, True, "Unattached but protected: savings excluded"),
]
EBS_PRICE = {"gp2": 0.10, "gp3": 0.08, "io1": 0.125, "st1": 0.045}


def billing_rows() -> list[dict]:
    rows = []

    def add(period, product, region, resource, usage_type, amount, cost):
        rows.append({
            "bill/BillingPeriodStartDate": f"{period}T00:00:00Z",
            "lineItem/UsageAccountId": ACCOUNT,
            "lineItem/ProductCode": product,
            "product/region": region,
            "lineItem/ResourceId": resource,
            "lineItem/UsageType": usage_type,
            "lineItem/UsageAmount": f"{amount:.4f}".rstrip("0").rstrip("."),
            "lineItem/UnblendedCost": f"{cost:.4f}",
            "lineItem/CurrencyCode": "USD",
        })

    for pi, (period, hours) in enumerate(PERIODS):
        for n, _name, itype, price, region, _az, _state, _launch, _tags, override, _s in INSTANCES:
            billed_hours = override[pi] if override else hours
            if billed_hours:
                add(period, "AmazonEC2", region, iid(n), f"{REGION_PREFIX[region]}BoxUsage:{itype}",
                    billed_hours, billed_hours * price)
        for vol in VOLUMES:
            n, region, vtype, size, iops_cost = vol[0], vol[1], vol[4], vol[5], vol[11]
            # Volume 3 is billed under its ARN to exercise ARN normalization.
            resource = vid(n) if n != 3 else f"arn:aws:ec2:{region}:{ACCOUNT}:volume/{vid(n)}"
            add(period, "AmazonEC2", region, resource, f"{REGION_PREFIX[region]}EBS:VolumeUsage.{vtype}",
                size, size * EBS_PRICE[vtype])
            if iops_cost:
                add(period, "AmazonEC2", region, resource, f"{REGION_PREFIX[region]}EBS:VolumeP-IOPS.piops",
                    3000, iops_cost)
        add(period, "AmazonRDS", "us-east-1", f"arn:aws:rds:us-east-1:{ACCOUNT}:db:orders-db",
            "InstanceUsage:db.m5.large", hours, hours * 0.171)
        add(period, "AmazonS3", "us-east-1", "cosopt-demo-app-logs", "TimedStorage-ByteHrs",
            1950 + pi * 40, (1950 + pi * 40) * 0.023)
        add(period, "AWSDataTransfer", "us-east-1", "", "DataTransfer-Out-Bytes", 380 + pi * 25, (380 + pi * 25) * 0.09)
        add(period, "AmazonCloudWatch", "us-east-1", "", "CW:MetricMonitorUsage", 40, 12.0)
    return rows


def describe_instances() -> dict:
    reservations = []
    for n, name, itype, _price, region, az, state, launch, tags, _o, _s in INSTANCES:
        volume_ids = [vid(v[0]) for v in VOLUMES if v[6] == iid(n)]
        reservations.append({
            "ReservationId": f"r-0d1e2f3a4b5c6{n:04d}",
            "OwnerId": ACCOUNT,
            "Instances": [{
                "InstanceId": iid(n),
                "InstanceType": itype,
                "LaunchTime": launch,
                "Placement": {"AvailabilityZone": f"{region}{az}"},
                "State": {"Code": 16 if state == "running" else 80, "Name": state},
                "PlatformDetails": "Linux/UNIX",
                "BlockDeviceMappings": [
                    {"DeviceName": "/dev/xvda", "Ebs": {"VolumeId": v, "Status": "attached", "DeleteOnTermination": True}}
                    for v in volume_ids
                ],
                "Tags": [{"Key": "Name", "Value": name}] + [{"Key": k, "Value": v} for k, v in tags.items()],
            }],
        })
    return {"Reservations": reservations}


def volume_rows() -> list[dict]:
    rows = []
    for n, region, az, state, vtype, size, attached, created, snap_date, snap_count, tags, _iops, in_inv, _s in VOLUMES:
        if not in_inv:
            continue
        rows.append({
            "volume_id": vid(n), "availability_zone": f"{region}{az}", "state": state, "volume_type": vtype,
            "size_gb": size, "attached_instance_id": attached, "created_at": created,
            "last_snapshot_date": snap_date, "snapshot_count": snap_count, "tags": tags,
        })
    return rows


# n -> (cpu mean, cpu jitter, cpu max mean, memory mean or None, network MB/day, days)
UTILIZATION = {
    1: (55, 8, 86, 61, 18000, 14),
    2: (1.6, 0.6, 3.8, 9, 22, 14),
    3: (46, 6, 79, 72, 9500, 14),
    4: (12, 2.5, 27, 22, 1400, 14),
    5: (8, 2, 18, None, 600, 14),
    6: (3, 1, 9, 25, 80, 3),
    8: (36, 6, 70, 52, 7000, 14),
}


def utilization_rows() -> list[dict]:
    rows = []
    end = date(2026, 11, 29)
    for n, (cpu, jitter, cpu_max, mem, net_mb, days) in UTILIZATION.items():
        for d in range(days):
            day = end - timedelta(days=days - 1 - d)
            avg = max(0.1, cpu + rng.uniform(-jitter, jitter))
            peak = min(100.0, max(avg, cpu_max + rng.uniform(-jitter, jitter)))
            net = net_mb * rng.uniform(0.8, 1.2) * 1024 * 1024
            rows.append({
                "instance_id": iid(n), "timestamp": f"{day.isoformat()}T00:00:00Z", "period_hours": 24,
                "cpu_utilization_avg": f"{avg:.2f}", "cpu_utilization_max": f"{peak:.2f}",
                "mem_used_percent": "" if mem is None else f"{max(1.0, mem + rng.uniform(-4, 4)):.2f}",
                "network_in_bytes": f"{net * 0.6:.0f}", "network_out_bytes": f"{net * 0.4:.0f}",
            })
    return rows


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n")


def main() -> None:
    billing = billing_rows()
    write_csv(OUT / "billing/aws_cur_billing_2026-09_to_2026-11.csv", billing)
    write_json(OUT / "inventory/ec2_describe_instances.json", describe_instances())
    write_csv(OUT / "inventory/ebs_volumes_inventory.csv", volume_rows())
    write_csv(OUT / "utilization/ec2_utilization_daily.csv", utilization_rows())

    # Alternative formats (JSON ingestion examples; not loaded by the one-click demo)
    nov = [r for r in billing if r["bill/BillingPeriodStartDate"].startswith("2026-11")]
    write_json(OUT / "alternative_formats/billing_records_2026-11.json", {"records": [
        {"account_id": r["lineItem/UsageAccountId"], "service": r["lineItem/ProductCode"], "region": r["product/region"],
         "resource_id": r["lineItem/ResourceId"], "usage_type": r["lineItem/UsageType"],
         "usage_quantity": float(r["lineItem/UsageAmount"]), "cost": round(float(r["lineItem/UnblendedCost"]), 4),
         "currency": "USD", "billing_period": "2026-11"} for r in nov]})
    by_service: dict[tuple[str, str], float] = {}
    for r in billing:
        key = (r["bill/BillingPeriodStartDate"][:10], r["lineItem/ProductCode"])
        by_service[key] = by_service.get(key, 0.0) + float(r["lineItem/UnblendedCost"])
    write_json(OUT / "alternative_formats/cost_explorer_by_service.json", {"ResultsByTime": [
        {"TimePeriod": {"Start": start, "End": ""}, "Groups": [
            {"Keys": [svc], "Metrics": {"UnblendedCost": {"Amount": f"{cost:.2f}", "Unit": "USD"}}}
            for (s, svc), cost in sorted(by_service.items()) if s == start]}
        for start, _ in PERIODS]})

    # Intentionally invalid files that demonstrate validation errors
    write_csv(OUT / "invalid_examples/billing_missing_cost_column.csv", [
        {"Service": "AmazonEC2", "Region": "us-east-1", "Month": "2026-11"}])
    write_csv(OUT / "invalid_examples/inventory_with_row_errors.csv", [
        {"resource_id": iid(1), "resource_type": "ec2", "region": "us-east-1", "state": "running"},
        {"resource_id": "i-NOT-A-REAL-ID", "resource_type": "ec2", "region": "us-east-1", "state": "running"},
        {"resource_id": vid(2), "resource_type": "ec2_instance", "region": "us-east-1", "state": "available"},
        {"resource_id": iid(3), "resource_type": "ec2", "region": "moon-base-1", "state": "running"},
    ])
    scenarios = [f"| `{iid(i[0])}` | EC2 {i[2]} | {i[10]} |" for i in INSTANCES]
    scenarios += [f"| `{vid(v[0])}` | EBS {v[4]} {v[5]} GB | {v[-1]} |" for v in VOLUMES]
    (OUT / "SCENARIOS.md").write_text(
        "# Sample data scenarios (SYNTHETIC)\n\nGenerated by `scripts/generate_sample_data.py`.\n\n"
        "| Resource | Kind | Scenario |\n|---|---|---|\n" + "\n".join(scenarios) + "\n"
    )
    print(f"Sample data written to {OUT}")


if __name__ == "__main__":
    main()
