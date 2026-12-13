export function money(value: number | null | undefined, opts: { compact?: boolean; currency?: string } = {}): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: opts.currency && opts.currency !== "MIXED" ? opts.currency : "USD",
    notation: opts.compact ? "compact" : "standard",
    maximumFractionDigits: opts.compact ? 1 : 2,
    minimumFractionDigits: opts.compact ? 0 : 2,
  }).format(value);
}

export function percent(value: number, digits = 0): string {
  return `${(value * 100).toFixed(digits)}%`;
}

export function dateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const iso = /[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`;
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function titleCase(value: string): string {
  return value.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "object") {
    if (Array.isArray(value)) return value.length ? value.join(", ") : "none";
    const entries = Object.entries(value as Record<string, unknown>);
    return entries.length ? entries.map(([k, v]) => `${k}=${v}`).join(", ") : "none";
  }
  return String(value);
}

export const RULE_LABELS: Record<string, string> = {
  "EBS-UNATTACHED-001": "Unattached EBS",
  "EC2-IDLE-001": "Idle EC2",
  "EC2-UNDERUTIL-001": "Underutilized EC2",
  "COST-HIGH-001": "High-cost resource",
};

export const RESOURCE_LABELS: Record<string, string> = {
  ec2_instance: "EC2 instance",
  ebs_volume: "EBS volume",
};
