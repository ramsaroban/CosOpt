from __future__ import annotations

import json

from sqlalchemy import select

from app.ingestion import ingest_file
from app.ingestion.columns import normalize_header, resolve_columns
from app.ingestion.normalizers import extract_resource_id, normalize_region
from app.models import BillingRecord, Resource, UtilizationMetric

CUR_CSV = (
    "lineItem/UsageAccountId,product/ProductName,product/region,lineItem/ResourceId,lineItem/UsageType,"
    "lineItem/UsageAmount,lineItem/UnblendedCost,lineItem/CurrencyCode,bill/BillingPeriodStartDate\n"
    "123456789012,AmazonEC2,us-east-1,i-0a1b2c3d4e5f60002,BoxUsage:m5.large,720,69.12,USD,2026-11-01T00:00:00Z\n"
    "123456789012,Amazon Elastic Compute Cloud,us-east-1,"
    "arn:aws:ec2:us-east-1:123456789012:volume/vol-0a1b2c3d4e5f60002,EBS:VolumeUsage.gp2,500,50,USD,2026-11-01\n"
)


# ------------------------------------------------------------- column normalization

def test_normalize_header_handles_cur_and_human_headers():
    assert normalize_header("lineItem/UnblendedCost") == "line_item_unblended_cost"
    assert normalize_header("line_item_unblended_cost") == "line_item_unblended_cost"
    assert normalize_header("Resource ID") == "resource_id"
    assert normalize_header("  Usage Type ") == "usage_type"


def test_resolve_columns_maps_aliases_and_reports_unmapped():
    mapping, unmapped = resolve_columns("billing", ["Service", "Cost (USD)", "Month", "Team"])
    assert mapping == {"service": "Service", "cost": "Cost (USD)", "billing_period": "Month"}
    assert unmapped == ["Team"]


def test_region_and_arn_normalization():
    assert normalize_region("US East (N. Virginia)") == ("us-east-1", True)
    assert normalize_region("us-west-2b") == ("us-west-2", True)
    assert normalize_region("global") == (None, True)
    assert normalize_region("mars-north-1") == ("mars-north-1", False)
    assert extract_resource_id("arn:aws:ec2:us-east-1:123456789012:instance/i-0abc") == "i-0abc"
    assert extract_resource_id("arn:aws:s3:::my-bucket") == "my-bucket"


# ------------------------------------------------------------- CSV ingestion

def test_cur_csv_ingestion_normalizes_records(db):
    upload = ingest_file(db, "billing", "cur.csv", CUR_CSV.encode())
    assert upload.status == "processed", upload.errors
    assert upload.accepted_rows == 2
    assert upload.column_mapping["cost"] == "lineItem/UnblendedCost"
    records = db.scalars(select(BillingRecord).order_by(BillingRecord.id)).all()
    assert records[0].service == "Amazon EC2"
    assert records[0].billing_period == "2026-11"
    assert records[0].cost == 69.12
    assert records[1].service == "Amazon EC2"
    assert records[1].resource_id == "vol-0a1b2c3d4e5f60002"  # ARN reduced to resource ID


def test_csv_missing_required_column_fails_with_clear_error(db):
    upload = ingest_file(db, "billing", "bad.csv", b"service,region\nAmazonEC2,us-east-1\n")
    assert upload.status == "failed"
    assert any("Missing required column: 'cost'" in e for e in upload.errors)
    assert any("billing_period" in e for e in upload.errors)
    assert db.scalars(select(BillingRecord)).first() is None


def test_csv_invalid_rows_rejected_valid_rows_kept(db):
    content = (
        "service,cost,billing_period,region\n"
        "Amazon S3,12.5,2026-11,us-east-1\n"
        "Amazon S3,abc,2026-11,us-east-1\n"
        "Amazon S3,3,2026-11,moon-1\n"
        "Amazon S3,4,,us-east-1\n"
    )
    upload = ingest_file(db, "billing", "mixed.csv", content.encode())
    assert upload.status == "processed_with_errors"
    assert upload.accepted_rows == 1
    assert upload.rejected_rows == 3
    assert any(e.startswith("Row 3:") and "not a number" in e for e in upload.errors)
    assert any(e.startswith("Row 4:") and "region" in e for e in upload.errors)
    assert any(e.startswith("Row 5:") and "billing period" in e for e in upload.errors)
    assert any("currency" in w for w in upload.warnings)


def test_empty_and_unsupported_files(db):
    assert ingest_file(db, "billing", "empty.csv", b"").status == "failed"
    upload = ingest_file(db, "billing", "notes.txt", b"hello")
    assert upload.status == "failed"
    assert "Unsupported file type" in upload.errors[0]


# ------------------------------------------------------------- JSON ingestion

def test_json_records_ingestion(db):
    payload = {"records": [{"Service": "AmazonRDS", "Cost": 100, "Billing Period": "2026-10", "Region": "eu-west-1"}]}
    upload = ingest_file(db, "billing", "billing.json", json.dumps(payload).encode())
    assert upload.status == "processed", upload.errors
    rec = db.scalars(select(BillingRecord)).one()
    assert (rec.service, rec.cost, rec.billing_period, rec.region) == ("Amazon RDS", 100.0, "2026-10", "eu-west-1")


def test_cost_explorer_json_layout(db):
    payload = {
        "ResultsByTime": [
            {
                "TimePeriod": {"Start": "2026-11-01", "End": "2026-12-01"},
                "Groups": [{"Keys": ["Amazon Simple Storage Service"],
                            "Metrics": {"UnblendedCost": {"Amount": "42.10", "Unit": "USD"}}}],
            }
        ]
    }
    upload = ingest_file(db, "billing", "ce.json", json.dumps(payload).encode())
    assert upload.detected_layout == "aws_cost_explorer"
    assert db.scalars(select(BillingRecord)).one().service == "Amazon S3"


def test_describe_volumes_json_layout(db):
    payload = {
        "Volumes": [
            {"VolumeId": "vol-0a1b2c3d4e5f60002", "AvailabilityZone": "us-east-1a", "State": "available",
             "Size": 500, "VolumeType": "gp2", "CreateTime": "2025-01-10T00:00:00Z", "Attachments": []},
            {"VolumeId": "vol-0a1b2c3d4e5f60001", "AvailabilityZone": "us-east-1b", "State": "in-use",
             "Size": 100, "VolumeType": "gp3", "CreateTime": "2025-01-10T00:00:00Z",
             "Attachments": [{"InstanceId": "i-0a1b2c3d4e5f60001", "State": "attached"}],
             "Tags": [{"Key": "Name", "Value": "web-root"}]},
        ]
    }
    upload = ingest_file(db, "inventory", "volumes.json", json.dumps(payload).encode())
    assert upload.detected_layout == "aws_describe_volumes"
    assert upload.status == "processed", upload.errors
    vols = {r.resource_id: r for r in db.scalars(select(Resource))}
    assert vols["vol-0a1b2c3d4e5f60002"].attachment_state == "unattached"
    assert vols["vol-0a1b2c3d4e5f60001"].attached_to == "i-0a1b2c3d4e5f60001"
    assert vols["vol-0a1b2c3d4e5f60001"].region == "us-east-1"


def test_invalid_json_reports_position(db):
    upload = ingest_file(db, "billing", "broken.json", b'{"records": [')
    assert upload.status == "failed"
    assert "Invalid JSON" in upload.errors[0]


# ------------------------------------------------------------- inventory / utilization validation

def test_inventory_rejects_invalid_ids_and_regions(db):
    content = (
        "resource_id,resource_type,region,state\n"
        "i-0a1b2c3d4e5f60001,ec2,us-east-1,running\n"
        "i-NOTVALID,ec2,us-east-1,running\n"
        "vol-0a1b2c3d4e5f60009,ec2_instance,us-east-1,available\n"
        "i-0a1b2c3d4e5f60003,instance,nowhere-9,running\n"
    )
    upload = ingest_file(db, "inventory", "inv.csv", content.encode())
    assert upload.accepted_rows == 1
    joined = " | ".join(upload.errors)
    assert "not a valid ec2_instance ID" in joined
    assert "does not match resource ID" in joined
    assert "not a recognized AWS region" in joined


def test_inventory_unknown_columns_kept_as_attributes(db):
    content = "resource_id,region,snapshot_count,owner\nvol-0a1b2c3d4e5f60002,us-east-1,2,data-team\n"
    ingest_file(db, "inventory", "inv.csv", content.encode())
    res = db.scalars(select(Resource)).one()
    assert res.resource_type == "ebs_volume"  # inferred from ID prefix
    assert res.attributes == {"snapshot_count": "2", "owner": "data-team"}
    assert res.tags is None  # tags not supplied -> unknown, not empty


def test_utilization_validation_and_duplicates(db):
    content = (
        "instance_id,timestamp,cpu_utilization\n"
        "i-0a1b2c3d4e5f60002,2026-11-20,1.2\n"
        "i-0a1b2c3d4e5f60002,2026-11-20,1.2\n"
        "i-0a1b2c3d4e5f60002,2026-11-21,140\n"
        "i-0a1b2c3d4e5f60002,not-a-date,2\n"
    )
    upload = ingest_file(db, "utilization", "util.csv", content.encode())
    assert upload.accepted_rows == 1
    assert upload.rejected_rows == 2
    assert any("duplicate" in w for w in upload.warnings)
    assert any("memory" in w for w in upload.warnings)
    metric = db.scalars(select(UtilizationMetric)).one()
    assert metric.period_hours == 24.0
    assert metric.memory_avg is None  # never invented


# ------------------------------------------------------------- API

def test_upload_api_roundtrip(client):
    resp = client.post("/api/uploads/billing", files={"file": ("cur.csv", CUR_CSV, "text/csv")})
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "processed"
    assert client.get("/api/uploads").json()[0]["id"] == body["id"]
    assert client.delete(f"/api/uploads/{body['id']}").status_code == 200
    assert client.get("/api/uploads").json() == []


def test_upload_api_rejects_unknown_dataset(client):
    resp = client.post("/api/uploads/invoices", files={"file": ("x.csv", "a,b\n1,2\n", "text/csv")})
    assert resp.status_code == 404
