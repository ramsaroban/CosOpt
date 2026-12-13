from __future__ import annotations

from collections import defaultdict

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.analysis import latest_run
from app.database import get_db
from app.models import BillingRecord, Remediation, Resource, Upload, UtilizationMetric

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/overview")
def overview(db: Session = Depends(get_db)) -> dict:
    uploads = list(db.scalars(select(Upload).where(Upload.status != "failed")))
    run = latest_run(db)
    total_spend = db.scalar(select(func.coalesce(func.sum(BillingRecord.cost), 0.0))) or 0.0
    counts = {
        "billing": db.scalar(select(func.count(BillingRecord.id))),
        "inventory": db.scalar(select(func.count(Resource.id))),
        "utilization": db.scalar(select(func.count(UtilizationMetric.id))),
    }
    current_ids = sorted(u.id for u in uploads)
    if run is None:
        status = "not_run"
    elif current_ids != sorted(run.upload_ids):
        status = "stale"
    else:
        status = "completed"

    rem_counts: dict[str, int] = {}
    if run is not None:
        rows = db.execute(
            select(Remediation.status, func.count(Remediation.id)).where(Remediation.run_id == run.id).group_by(Remediation.status)
        )
        rem_counts = {s: c for s, c in rows}

    summary = run.summary if run else {}
    return {
        "analysis_status": status,
        "latest_run_id": run.id if run else None,
        "latest_run_at": run.completed_at.isoformat() if run and run.completed_at else None,
        "total_spend": round(total_spend, 2),
        "currency": summary.get("currency", "USD"),
        "latest_period": summary.get("latest_period"),
        "latest_period_spend": summary.get("latest_period_spend"),
        "potential_monthly_savings": summary.get("potential_monthly_savings", 0.0),
        "savings_by_classification": summary.get("savings_by_classification", {}),
        "savings_by_rule": summary.get("savings_by_rule", {}),
        "findings_total": summary.get("findings_total", 0),
        "actionable_findings": summary.get("actionable_findings", 0),
        "high_risk_findings": summary.get("high_risk_findings", 0),
        "by_classification": summary.get("by_classification", {}),
        "by_risk": summary.get("by_risk", {}),
        "data_warnings": summary.get("data_warnings", []),
        "remediation_status": rem_counts,
        "datasets": {
            dtype: {"uploads": sum(1 for u in uploads if u.dataset_type == dtype), "records": counts[dtype]}
            for dtype in ("billing", "inventory", "utilization")
        },
        "is_sample_data": bool(uploads) and any(u.is_sample for u in uploads),
        "execution_mode": "simulation_only",
    }


@router.get("/costs")
def costs(top: int = Query(25, ge=1, le=500), db: Session = Depends(get_db)) -> dict:
    by_service = db.execute(
        select(BillingRecord.service, func.sum(BillingRecord.cost)).group_by(BillingRecord.service)
        .order_by(func.sum(BillingRecord.cost).desc())
    ).all()
    by_region = db.execute(
        select(func.coalesce(BillingRecord.region, "global"), func.sum(BillingRecord.cost))
        .group_by(func.coalesce(BillingRecord.region, "global")).order_by(func.sum(BillingRecord.cost).desc())
    ).all()
    by_period_service = db.execute(
        select(BillingRecord.billing_period, BillingRecord.service, func.sum(BillingRecord.cost))
        .group_by(BillingRecord.billing_period, BillingRecord.service).order_by(BillingRecord.billing_period)
    ).all()
    periods = sorted({p for p, _, _ in by_period_service})
    latest = periods[-1] if periods else None

    trend_map: dict[str, dict] = defaultdict(lambda: {"total": 0.0, "services": {}})
    for period, service, cost in by_period_service:
        trend_map[period]["total"] += cost
        trend_map[period]["services"][service] = round(cost, 2)
    trend = [{"period": p, "total": round(trend_map[p]["total"], 2), "services": trend_map[p]["services"]} for p in periods]

    resource_rows = db.execute(
        select(
            BillingRecord.resource_id,
            func.min(BillingRecord.service),
            func.min(BillingRecord.region),
            func.sum(BillingRecord.cost),
        ).where(BillingRecord.resource_id.is_not(None)).group_by(BillingRecord.resource_id)
    ).all()
    latest_costs = dict(
        db.execute(
            select(BillingRecord.resource_id, func.sum(BillingRecord.cost))
            .where(BillingRecord.resource_id.is_not(None), BillingRecord.billing_period == latest)
            .group_by(BillingRecord.resource_id)
        ).all()
    ) if latest else {}
    inventory = {r.resource_id: r for r in db.scalars(select(Resource).order_by(Resource.upload_id))}
    resources = sorted(
        (
            {
                "resource_id": rid,
                "service": service,
                "region": region,
                "resource_type": inventory[rid].resource_type if rid in inventory else None,
                "name": inventory[rid].name if rid in inventory else None,
                "in_inventory": rid in inventory,
                "total_cost": round(total, 2),
                "latest_period_cost": round(latest_costs.get(rid, 0.0), 2),
            }
            for rid, service, region, total in resource_rows
        ),
        key=lambda r: r["latest_period_cost"],
        reverse=True,
    )
    unattributed = db.scalar(
        select(func.coalesce(func.sum(BillingRecord.cost), 0.0)).where(BillingRecord.resource_id.is_(None))
    ) or 0.0
    return {
        "periods": periods,
        "latest_period": latest,
        "by_service": [{"service": s, "cost": round(c, 2)} for s, c in by_service],
        "by_region": [{"region": r, "cost": round(c, 2)} for r, c in by_region],
        "trend": trend,
        "resources": resources[:top],
        "resource_count": len(resources),
        "unattributed_cost": round(unattributed, 2),
    }
