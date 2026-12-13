from __future__ import annotations

from datetime import datetime, timedelta

from app.engine.context import AnalysisContext
from app.models import BillingRecord, Resource, UtilizationMetric

INSTANCE = "i-0a1b2c3d4e5f60002"
VOLUME = "vol-0a1b2c3d4e5f60002"
_counter = iter(range(1, 1_000_000))


def bill(resource_id: str | None, cost: float, period: str = "2026-11", service: str = "Amazon EC2",
         region: str = "us-east-1", usage_type: str | None = None) -> BillingRecord:
    return BillingRecord(id=next(_counter), upload_id=1, account_id="123456789012", service=service, region=region,
                         resource_id=resource_id, usage_type=usage_type, usage_quantity=None, cost=cost,
                         currency="USD", billing_period=period, usage_date=None)


def instance(resource_id: str = INSTANCE, state: str | None = "running", instance_type: str = "m5.large",
             tags: dict | None = None, name: str | None = None, region: str = "us-east-1") -> Resource:
    return Resource(id=next(_counter), upload_id=2, resource_id=resource_id, resource_type="ec2_instance",
                    region=region, state=state, instance_type=instance_type, tags=tags, name=name, attributes={},
                    created_at=datetime(2025, 1, 1))


def volume(resource_id: str = VOLUME, attachment: str | None = "unattached", state: str | None = "available",
           size: float | None = 500, vtype: str | None = "gp2", tags: dict | None = None,
           attributes: dict | None = None, created: datetime | None = datetime(2025, 3, 1),
           region: str = "us-east-1") -> Resource:
    return Resource(id=next(_counter), upload_id=2, resource_id=resource_id, resource_type="ebs_volume",
                    region=region, state=state, attachment_state=attachment, size_gb=size, volume_type=vtype,
                    tags=tags, attributes=attributes or {}, created_at=created)


def metrics(resource_id: str = INSTANCE, days: int = 14, cpu: float = 2.0, cpu_max: float | None = 6.0,
            memory: float | None = None, memory_max: float | None = None,
            network_bytes: float | None = None) -> list[UtilizationMetric]:
    start = datetime(2026, 11, 16)
    return [
        UtilizationMetric(id=next(_counter), upload_id=3, resource_id=resource_id, timestamp=start + timedelta(days=d),
                          period_hours=24.0, cpu_avg=cpu, cpu_max=cpu_max, memory_avg=memory, memory_max=memory_max,
                          network_in_bytes=network_bytes, network_out_bytes=network_bytes if network_bytes else None)
        for d in range(days)
    ]


def context(billing=(), resources=(), utilization=()) -> AnalysisContext:
    return AnalysisContext(list(billing), list(resources), list(utilization), uploads=[])
