"""API and end-to-end tests using the bundled synthetic sample datasets."""
from __future__ import annotations

from tests.conftest import SAMPLE_DIR


def load_demo(client):
    resp = client.post("/api/demo/load")
    assert resp.status_code == 200, resp.text
    return resp.json()


def by_resource(findings):
    out = {}
    for f in findings:
        out.setdefault(f["resource_id"], {})[f["rule_id"]] = f
    return out


def test_health_reports_simulation_only_and_no_llm(client):
    body = client.get("/api/health").json()
    assert body["execution_mode"] == "simulation_only" and body["llm_used"] is False


def test_empty_state_endpoints(client):
    assert client.get("/api/findings").json() == []
    assert client.get("/api/remediations").json() == []
    assert client.get("/api/analysis/latest").json() is None
    overview = client.get("/api/dashboard/overview").json()
    assert overview["analysis_status"] == "not_run" and overview["total_spend"] == 0


def test_analysis_without_data_warns_instead_of_inventing(client):
    run = client.post("/api/analysis/run", json={}).json()
    assert run["summary"]["findings_total"] == 0
    assert len(run["summary"]["data_warnings"]) == 3


def test_end_to_end_sample_analysis(client):
    demo = load_demo(client)
    assert all(u["status"] == "processed" for u in demo["uploads"]), demo["uploads"]
    findings = client.get("/api/findings").json()
    f = by_resource(findings)

    # Idle EC2 (positive) and adequately utilized instances (negative)
    idle = f["i-0a1b2c3d4e5f60002"]["EC2-IDLE-001"]
    assert idle["classification"] == "confirmed" and idle["estimated_monthly_savings"] == 69.12
    assert "i-0a1b2c3d4e5f60001" not in f and "i-0a1b2c3d4e5f60008" not in f
    # Stopped instance is not evaluated for idleness
    assert "i-0a1b2c3d4e5f60007" not in f
    # Insufficient data
    assert f["i-0a1b2c3d4e5f60006"]["EC2-IDLE-001"]["classification"] == "insufficient_data"
    assert f["vol-0a1b2c3d4e5f60004"]["EBS-UNATTACHED-001"]["classification"] == "insufficient_data"
    assert f["vol-0a1b2c3d4e5f60005"]["EBS-UNATTACHED-001"]["classification"] == "insufficient_data"
    # Unattached EBS: full info -> delete; missing snapshot info -> snapshot only (billed via ARN)
    assert f["vol-0a1b2c3d4e5f60002"]["EBS-UNATTACHED-001"]["action_type"] == "delete_volume"
    io1 = f["vol-0a1b2c3d4e5f60003"]["EBS-UNATTACHED-001"]
    assert io1["action_type"] == "snapshot_volume" and io1["estimated_monthly_savings"] == 220.0
    # Protected volume excluded from savings
    protected = f["vol-0a1b2c3d4e5f60009"]["EBS-UNATTACHED-001"]
    assert protected["savings_counted"] is False and protected["action_type"] is None
    # Rightsizing with memory vs. without memory
    resize = f["i-0a1b2c3d4e5f60004"]["EC2-UNDERUTIL-001"]
    assert resize["action_params"]["target_instance_type"] == "m5.xlarge"
    assert resize["estimated_monthly_savings"] == 138.24
    assert f["i-0a1b2c3d4e5f60005"]["EC2-UNDERUTIL-001"]["estimated_monthly_savings"] is None
    # High cost is informational and not waste
    high = f["i-0a1b2c3d4e5f60003"]["COST-HIGH-001"]
    assert high["classification"] == "informational" and high["estimated_monthly_savings"] is None

    overview = client.get("/api/dashboard/overview").json()
    expected = round(69.12 + 50.0 + 220.0 + 138.24, 2)
    assert overview["potential_monthly_savings"] == expected
    assert overview["analysis_status"] == "completed" and overview["is_sample_data"] is True
    assert overview["high_risk_findings"] >= 1


def test_cost_analytics_breakdowns(client):
    load_demo(client)
    costs = client.get("/api/dashboard/costs").json()
    assert costs["periods"] == ["2026-09", "2026-10", "2026-11"]
    assert {r["region"] for r in costs["by_region"]} >= {"us-east-1", "us-west-2", "eu-west-1"}
    assert costs["resources"][0]["resource_id"] == "i-0a1b2c3d4e5f60003"
    assert costs["unattributed_cost"] > 0
    total = sum(s["cost"] for s in costs["by_service"])
    assert abs(total - client.get("/api/dashboard/overview").json()["total_spend"]) < 0.05


def test_remediation_workflow_via_api(client):
    load_demo(client)
    rems = client.get("/api/remediations").json()
    assert {r["action_type"] for r in rems} == {"stop_instance", "delete_volume", "snapshot_volume", "resize_instance"}
    delete = next(r for r in rems if r["action_type"] == "delete_volume")
    assert delete["execution_mode"] == "simulation_only"
    assert client.post(f"/api/remediations/{delete['id']}/simulate").status_code == 409
    assert client.post(f"/api/remediations/{delete['id']}/approve", json={"reviewer": "qa"}).status_code == 409
    ok = client.post(f"/api/remediations/{delete['id']}/approve", json={"reviewer": "qa", "acknowledge_destructive": True})
    assert ok.json()["status"] == "approved"
    sim = client.post(f"/api/remediations/{delete['id']}/simulate").json()
    assert sim["simulated"] is True and sim["aws_api_called"] is False
    assert sim["remediation"]["status"] == "simulated"

    stop = next(r for r in rems if r["action_type"] == "stop_instance")
    assert client.post(f"/api/remediations/{stop['id']}/reject", json={"note": "owner says keep"}).json()["status"] == "rejected"
    finding = client.get(f"/api/findings/{stop['finding_id']}").json()
    assert finding["remediation_status"] == "rejected"


def test_custom_thresholds_and_validation(client):
    load_demo(client)
    strict = client.post("/api/analysis/run", json={"thresholds": {"EC2-IDLE-001": {"cpu_avg_threshold": 1.0}}}).json()
    assert "EC2-IDLE-001" not in strict["summary"]["savings_by_rule"]
    assert client.post("/api/analysis/run", json={"thresholds": {"EC2-IDLE-001": {"nope": 1}}}).status_code == 422
    assert len(client.get("/api/analysis/runs").json()) == 2


def test_rerun_is_reproducible(client):
    load_demo(client)
    first = client.get("/api/dashboard/overview").json()["potential_monthly_savings"]
    client.post("/api/analysis/run", json={})
    assert client.get("/api/dashboard/overview").json()["potential_monthly_savings"] == first


def test_stale_status_after_new_upload_and_rules_endpoint(client):
    load_demo(client)
    path = SAMPLE_DIR / "alternative_formats" / "billing_records_2026-11.json"
    resp = client.post("/api/uploads/billing", files={"file": (path.name, path.read_bytes(), "application/json")})
    assert resp.json()["status"] == "processed"
    assert client.get("/api/dashboard/overview").json()["analysis_status"] == "stale"
    rules = client.get("/api/rules").json()
    assert [r["rule_id"] for r in rules] == ["EBS-UNATTACHED-001", "EC2-IDLE-001", "EC2-UNDERUTIL-001", "COST-HIGH-001"]


def test_invalid_sample_files_produce_validation_errors(client):
    bad = SAMPLE_DIR / "invalid_examples" / "billing_missing_cost_column.csv"
    body = client.post("/api/uploads/billing", files={"file": (bad.name, bad.read_bytes(), "text/csv")}).json()
    assert body["status"] == "failed" and "cost" in body["errors"][0]
    rows = SAMPLE_DIR / "invalid_examples" / "inventory_with_row_errors.csv"
    body = client.post("/api/uploads/inventory", files={"file": (rows.name, rows.read_bytes(), "text/csv")}).json()
    assert body["status"] == "processed_with_errors" and body["rejected_rows"] == 3


def test_reset(client):
    load_demo(client)
    assert client.post("/api/data/reset").status_code == 200
    assert client.get("/api/uploads").json() == []
