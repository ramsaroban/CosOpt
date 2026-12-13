from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Upload(Base):
    __tablename__ = "uploads"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    dataset_type: Mapped[str] = mapped_column(String(32), index=True)  # billing | inventory | utilization
    file_format: Mapped[str] = mapped_column(String(8))  # csv | json
    detected_layout: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32))  # processed | processed_with_errors | failed
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    accepted_rows: Mapped[int] = mapped_column(Integer, default=0)
    rejected_rows: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list[str]] = mapped_column(JSON, default=list)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    column_mapping: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)


class BillingRecord(Base):
    __tablename__ = "billing_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    upload_id: Mapped[int] = mapped_column(ForeignKey("uploads.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    service: Mapped[str] = mapped_column(String(128))
    region: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resource_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    usage_type: Mapped[str | None] = mapped_column(String(255), nullable=True)
    usage_quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    billing_period: Mapped[str] = mapped_column(String(7), index=True)  # YYYY-MM
    usage_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class Resource(Base):
    __tablename__ = "resources"

    id: Mapped[int] = mapped_column(primary_key=True)
    upload_id: Mapped[int] = mapped_column(ForeignKey("uploads.id", ondelete="CASCADE"), index=True)
    resource_id: Mapped[str] = mapped_column(String(255), index=True)
    resource_type: Mapped[str] = mapped_column(String(64))
    region: Mapped[str] = mapped_column(String(32))
    state: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    attachment_state: Mapped[str | None] = mapped_column(String(16), nullable=True)  # attached | unattached
    attached_to: Mapped[str | None] = mapped_column(String(255), nullable=True)
    instance_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    volume_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    size_gb: Mapped[float | None] = mapped_column(Float, nullable=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # None means "tags were not supplied" which is different from "no tags" ({}).
    tags: Mapped[dict[str, str] | None] = mapped_column(JSON, nullable=True)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class UtilizationMetric(Base):
    __tablename__ = "utilization_metrics"

    id: Mapped[int] = mapped_column(primary_key=True)
    upload_id: Mapped[int] = mapped_column(ForeignKey("uploads.id", ondelete="CASCADE"), index=True)
    resource_id: Mapped[str] = mapped_column(String(255), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime)
    period_hours: Mapped[float] = mapped_column(Float, default=24.0)
    cpu_avg: Mapped[float | None] = mapped_column(Float, nullable=True)
    cpu_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    memory_avg: Mapped[float | None] = mapped_column(Float, nullable=True)
    memory_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    network_in_bytes: Mapped[float | None] = mapped_column(Float, nullable=True)
    network_out_bytes: Mapped[float | None] = mapped_column(Float, nullable=True)
    disk_read_bytes: Mapped[float | None] = mapped_column(Float, nullable=True)
    disk_write_bytes: Mapped[float | None] = mapped_column(Float, nullable=True)


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16))  # completed | failed
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False)
    thresholds: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    upload_ids: Mapped[list[int]] = mapped_column(JSON, default=list)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (UniqueConstraint("run_id", "rule_id", "resource_id", name="uq_finding_run_rule_resource"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), index=True)
    rule_id: Mapped[str] = mapped_column(String(32), index=True)
    rule_name: Mapped[str] = mapped_column(String(128))
    category: Mapped[str] = mapped_column(String(64))
    classification: Mapped[str] = mapped_column(String(32))  # confirmed | potential | insufficient_data | informational
    risk_level: Mapped[str] = mapped_column(String(16))  # low | medium | high
    resource_id: Mapped[str] = mapped_column(String(255), index=True)
    resource_type: Mapped[str] = mapped_column(String(64))
    region: Mapped[str | None] = mapped_column(String(32), nullable=True)
    account_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    monthly_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_monthly_savings: Mapped[float | None] = mapped_column(Float, nullable=True)
    savings_counted: Mapped[bool] = mapped_column(Boolean, default=False)
    savings_calculation: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    recommended_action: Mapped[str] = mapped_column(Text)
    action_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    action_params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    data_completeness: Mapped[float] = mapped_column(Float)
    confidence: Mapped[str] = mapped_column(String(16))
    missing_data: Mapped[list[str]] = mapped_column(JSON, default=list)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list)


class Remediation(Base):
    __tablename__ = "remediations"

    id: Mapped[int] = mapped_column(primary_key=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), unique=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), index=True)
    resource_id: Mapped[str] = mapped_column(String(255))
    region: Mapped[str] = mapped_column(String(32))
    action_type: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(255))
    destructive: Mapped[bool] = mapped_column(Boolean, default=False)
    disruptive: Mapped[bool] = mapped_column(Boolean, default=False)
    purpose: Mapped[str] = mapped_column(Text)
    expected_impact: Mapped[str] = mapped_column(Text)
    risks: Mapped[list[str]] = mapped_column(JSON, default=list)
    prerequisites: Mapped[list[str]] = mapped_column(JSON, default=list)
    cli_steps: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    boto3_code: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | approved | rejected | simulated
    reviewer: Mapped[str | None] = mapped_column(String(128), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    simulated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    simulation_log: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
