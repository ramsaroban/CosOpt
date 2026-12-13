from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UploadOut(ORMModel):
    id: int
    filename: str
    dataset_type: str
    file_format: str
    detected_layout: str | None
    status: str
    is_sample: bool
    uploaded_at: datetime
    total_rows: int
    accepted_rows: int
    rejected_rows: int
    errors: list[str]
    warnings: list[str]
    column_mapping: dict[str, str]


class EvidenceItem(BaseModel):
    label: str
    value: Any
    source: str


class FindingOut(ORMModel):
    id: int
    run_id: int
    rule_id: str
    rule_name: str
    category: str
    classification: str
    risk_level: str
    resource_id: str
    resource_type: str
    region: str | None
    account_id: str | None
    title: str
    description: str
    monthly_cost: float | None
    estimated_monthly_savings: float | None
    savings_counted: bool
    savings_calculation: dict[str, Any]
    evidence: list[EvidenceItem]
    recommended_action: str
    action_type: str | None
    action_params: dict[str, Any]
    data_completeness: float
    confidence: str
    missing_data: list[str]
    warnings: list[str]
    remediation_id: int | None = None
    remediation_status: str | None = None


class CliStep(BaseModel):
    step: int
    description: str
    command: str
    destructive: bool
    optional: bool = False


class RemediationOut(ORMModel):
    id: int
    finding_id: int
    run_id: int
    resource_id: str
    region: str
    action_type: str
    title: str
    destructive: bool
    disruptive: bool
    purpose: str
    expected_impact: str
    risks: list[str]
    prerequisites: list[str]
    cli_steps: list[CliStep]
    boto3_code: str
    status: str
    reviewer: str | None
    review_note: str | None
    reviewed_at: datetime | None
    simulated_at: datetime | None
    simulation_log: list[dict[str, Any]]
    created_at: datetime
    execution_mode: Literal["simulation_only"] = "simulation_only"
    finding_title: str | None = None
    estimated_monthly_savings: float | None = None
    risk_level: str | None = None
    rule_id: str | None = None


class ApproveRequest(BaseModel):
    reviewer: str = Field(default="reviewer", min_length=1, max_length=128)
    note: str | None = Field(default=None, max_length=2000)
    acknowledge_destructive: bool = False


class RejectRequest(BaseModel):
    reviewer: str = Field(default="reviewer", min_length=1, max_length=128)
    note: str | None = Field(default=None, max_length=2000)


class SimulationResult(BaseModel):
    remediation: RemediationOut
    simulated: bool = True
    aws_api_called: bool = False
    message: str


class AnalysisRequest(BaseModel):
    thresholds: dict[str, dict[str, float]] = Field(
        default_factory=dict,
        description="Optional per-rule threshold overrides, e.g. {'EC2-IDLE-001': {'cpu_avg_threshold': 3}}",
    )


class AnalysisRunOut(ORMModel):
    id: int
    started_at: datetime
    completed_at: datetime | None
    status: str
    is_sample: bool
    thresholds: dict[str, Any]
    upload_ids: list[int]
    summary: dict[str, Any]
    error: str | None


class RuleOut(BaseModel):
    rule_id: str
    name: str
    description: str
    category: str
    required_inputs: list[str]
    optional_inputs: list[str]
    thresholds: dict[str, float]
    threshold_descriptions: dict[str, str]
    default_risk_level: str
    detection_logic: list[str]
    savings_method: str


class MessageOut(BaseModel):
    message: str
