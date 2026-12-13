export type DatasetType = "billing" | "inventory" | "utilization";
export type Classification = "confirmed" | "potential" | "insufficient_data" | "informational";
export type RiskLevel = "low" | "medium" | "high";
export type RemediationStatus = "pending" | "approved" | "rejected" | "simulated";

export interface Upload {
  id: number;
  filename: string;
  dataset_type: DatasetType;
  file_format: string;
  detected_layout: string | null;
  status: "processed" | "processed_with_errors" | "failed";
  is_sample: boolean;
  uploaded_at: string;
  total_rows: number;
  accepted_rows: number;
  rejected_rows: number;
  errors: string[];
  warnings: string[];
  column_mapping: Record<string, string>;
}

export interface Evidence {
  label: string;
  value: unknown;
  source: string;
}

export interface SavingsCalculation {
  method?: string;
  formula?: string | null;
  inputs?: Record<string, unknown>;
  source?: string;
  assumptions?: string[];
  excluded_reason?: string;
}

export interface Finding {
  id: number;
  run_id: number;
  rule_id: string;
  rule_name: string;
  category: string;
  classification: Classification;
  risk_level: RiskLevel;
  resource_id: string;
  resource_type: string;
  region: string | null;
  account_id: string | null;
  title: string;
  description: string;
  monthly_cost: number | null;
  estimated_monthly_savings: number | null;
  savings_counted: boolean;
  savings_calculation: SavingsCalculation;
  evidence: Evidence[];
  recommended_action: string;
  action_type: string | null;
  action_params: Record<string, unknown>;
  data_completeness: number;
  confidence: "low" | "medium" | "high";
  missing_data: string[];
  warnings: string[];
  remediation_id: number | null;
  remediation_status: RemediationStatus | null;
}

export interface CliStep {
  step: number;
  description: string;
  command: string;
  destructive: boolean;
  optional: boolean;
}

export interface SimulationLogEntry {
  step: number;
  description: string;
  command: string | null;
  destructive: boolean;
  result: string;
  would_affect: string | null;
}

export interface Remediation {
  id: number;
  finding_id: number;
  run_id: number;
  resource_id: string;
  region: string;
  action_type: string;
  title: string;
  destructive: boolean;
  disruptive: boolean;
  purpose: string;
  expected_impact: string;
  risks: string[];
  prerequisites: string[];
  cli_steps: CliStep[];
  boto3_code: string;
  status: RemediationStatus;
  reviewer: string | null;
  review_note: string | null;
  reviewed_at: string | null;
  simulated_at: string | null;
  simulation_log: SimulationLogEntry[];
  created_at: string;
  execution_mode: "simulation_only";
  finding_title: string | null;
  estimated_monthly_savings: number | null;
  risk_level: RiskLevel | null;
  rule_id: string | null;
}

export interface RunSummary {
  total_spend?: number;
  latest_period?: string | null;
  latest_period_spend?: number;
  potential_monthly_savings?: number;
  savings_by_classification?: Record<string, number>;
  savings_by_rule?: Record<string, number>;
  findings_total?: number;
  actionable_findings?: number;
  high_risk_findings?: number;
  by_classification?: Record<string, number>;
  by_rule?: Record<string, number>;
  insufficient_data_findings?: number;
  duplicate_findings_prevented?: number;
  remediations_generated?: number;
  thresholds_customized?: boolean;
  data_warnings?: string[];
  reference_date?: string | null;
}

export interface AnalysisRun {
  id: number;
  started_at: string;
  completed_at: string | null;
  status: string;
  is_sample: boolean;
  thresholds: Record<string, Record<string, number>>;
  upload_ids: number[];
  summary: RunSummary;
  error: string | null;
}

export interface Overview {
  analysis_status: "not_run" | "stale" | "completed";
  latest_run_id: number | null;
  latest_run_at: string | null;
  total_spend: number;
  currency: string;
  latest_period: string | null;
  latest_period_spend: number | null;
  potential_monthly_savings: number;
  savings_by_classification: Record<string, number>;
  savings_by_rule: Record<string, number>;
  findings_total: number;
  actionable_findings: number;
  high_risk_findings: number;
  by_classification: Record<string, number>;
  by_risk: Record<string, number>;
  data_warnings: string[];
  remediation_status: Record<string, number>;
  datasets: Record<DatasetType, { uploads: number; records: number }>;
  is_sample_data: boolean;
  execution_mode: string;
}

export interface Costs {
  periods: string[];
  latest_period: string | null;
  by_service: { service: string; cost: number }[];
  by_region: { region: string; cost: number }[];
  trend: { period: string; total: number; services: Record<string, number> }[];
  resources: {
    resource_id: string;
    service: string;
    region: string | null;
    resource_type: string | null;
    name: string | null;
    in_inventory: boolean;
    total_cost: number;
    latest_period_cost: number;
  }[];
  resource_count: number;
  unattributed_cost: number;
}

export interface Rule {
  rule_id: string;
  name: string;
  description: string;
  category: string;
  required_inputs: string[];
  optional_inputs: string[];
  thresholds: Record<string, number>;
  threshold_descriptions: Record<string, string>;
  default_risk_level: RiskLevel;
  detection_logic: string[];
  savings_method: string;
}

export class ApiError extends Error {
  constructor(message: string, public status = 0) {
    super(message);
  }
}

const BASE: string = import.meta.env.VITE_API_BASE_URL ?? "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(BASE + path, init);
  } catch {
    throw new ApiError("Cannot reach the CosOpt API. Make sure the backend is running on port 8000.");
  }
  const text = await res.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }
  if (!res.ok) {
    const detail = (body as { detail?: unknown } | null)?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d: { msg?: string }) => d.msg ?? "Invalid request").join("; ")
          : `Request failed with status ${res.status}`;
    throw new ApiError(message, res.status);
  }
  return body as T;
}

const json = (method: string, data?: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: data === undefined ? undefined : JSON.stringify(data),
});

export const api = {
  health: () => request<{ status: string }>("/api/health"),
  overview: () => request<Overview>("/api/dashboard/overview"),
  costs: () => request<Costs>("/api/dashboard/costs?top=100"),
  uploads: () => request<Upload[]>("/api/uploads"),
  upload: (type: DatasetType, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Upload>(`/api/uploads/${type}`, { method: "POST", body: form });
  },
  deleteUpload: (id: number) => request<{ message: string }>(`/api/uploads/${id}`, { method: "DELETE" }),
  loadDemo: () => request<{ message: string; analysis_run_id: number | null }>("/api/demo/load", { method: "POST" }),
  reset: () => request<{ message: string }>("/api/data/reset", { method: "POST" }),
  runAnalysis: (thresholds: Record<string, Record<string, number>> = {}) =>
    request<AnalysisRun>("/api/analysis/run", json("POST", { thresholds })),
  runs: () => request<AnalysisRun[]>("/api/analysis/runs"),
  rules: () => request<Rule[]>("/api/rules"),
  findings: () => request<Finding[]>("/api/findings"),
  remediations: () => request<Remediation[]>("/api/remediations"),
  approve: (id: number, reviewer: string, note: string | null, acknowledgeDestructive: boolean) =>
    request<Remediation>(
      `/api/remediations/${id}/approve`,
      json("POST", { reviewer, note, acknowledge_destructive: acknowledgeDestructive }),
    ),
  reject: (id: number, reviewer: string, note: string | null) =>
    request<Remediation>(`/api/remediations/${id}/reject`, json("POST", { reviewer, note })),
  simulate: (id: number) =>
    request<{ remediation: Remediation; message: string; aws_api_called: boolean }>(
      `/api/remediations/${id}/simulate`,
      { method: "POST" },
    ),
};
