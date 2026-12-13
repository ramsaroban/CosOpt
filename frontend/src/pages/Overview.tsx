import { useState } from "react";
import { AlertTriangle, ArrowRight, CircleDollarSign, Database, PiggyBank, SearchCheck, ShieldAlert, Sparkles, Activity } from "lucide-react";
import { Bar, BarChart, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type Overview } from "../lib/api";
import { useApp } from "../lib/appContext";
import { useApi } from "../lib/hooks";
import { dateTime, money, RULE_LABELS } from "../lib/format";
import { Badge, Button, Card, ClassificationBadge, EmptyState, ErrorBanner, RiskBadge, Spinner, StatCard } from "../components/ui";

const CLASS_COLORS: Record<string, string> = {
  confirmed: "#10b981",
  potential: "#0ea5e9",
  insufficient_data: "#f59e0b",
  informational: "#8b5cf6",
};
const CLASS_LABELS: Record<string, string> = {
  confirmed: "Confirmed",
  potential: "Potential",
  insufficient_data: "Insufficient data",
  informational: "Informational",
};

export default function OverviewPage({ overview, loading }: { overview: Overview | null; loading: boolean }) {
  const { navigate, version, toast, refresh } = useApp();
  const findings = useApi(() => api.findings(), [version]);
  const [loadingDemo, setLoadingDemo] = useState(false);

  if (loading && !overview) return <Spinner />;
  if (!overview) return null;

  const hasData = Object.values(overview.datasets).some((d) => d.records > 0);

  const loadDemo = async () => {
    setLoadingDemo(true);
    try {
      await api.loadDemo();
      toast("Synthetic sample data loaded and analysed.");
      refresh();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not load sample data", "error");
    } finally {
      setLoadingDemo(false);
    }
  };

  if (!hasData) {
    return (
      <Card>
        <EmptyState
          icon={<Sparkles className="h-6 w-6" />}
          title="Welcome to CosOpt"
          description={
            <>
              Upload an AWS billing export, a resource inventory and utilization metrics. CosOpt validates them, runs
              deterministic optimization rules, and generates reviewable remediation, all without connecting to AWS.
            </>
          }
          action={
            <div className="flex flex-wrap justify-center gap-3">
              <Button variant="primary" onClick={loadDemo} loading={loadingDemo}>
                Load synthetic sample dataset
              </Button>
              <Button onClick={() => navigate("data")}>
                <Database className="h-4 w-4" /> Upload your data
              </Button>
            </div>
          }
        />
        <ol className="mx-auto grid max-w-3xl gap-3 pb-6 text-sm sm:grid-cols-3">
          {["Upload billing, inventory & utilization (CSV/JSON)", "Run the analysis: 4 explainable rules", "Review evidence, approve & simulate fixes"].map(
            (step, i) => (
              <li key={step} className="rounded-lg border border-slate-200 p-4">
                <span className="mb-2 flex h-6 w-6 items-center justify-center rounded-full bg-emerald-100 text-xs font-semibold text-emerald-700">
                  {i + 1}
                </span>
                {step}
              </li>
            ),
          )}
        </ol>
      </Card>
    );
  }

  const savingsByRule = Object.entries(overview.savings_by_rule)
    .map(([rule, value]) => ({ rule: RULE_LABELS[rule] ?? rule, value }))
    .sort((a, b) => b.value - a.value);
  const classData = Object.entries(overview.by_classification).map(([k, v]) => ({ key: k, name: CLASS_LABELS[k] ?? k, value: v }));
  const top = (findings.data ?? []).filter((f) => f.savings_counted).sort((a, b) => (b.estimated_monthly_savings ?? 0) - (a.estimated_monthly_savings ?? 0)).slice(0, 5);
  const statusLabel = { not_run: "Not run", stale: "Out of date", completed: "Up to date" }[overview.analysis_status];

  return (
    <div className="space-y-6">
      {overview.analysis_status !== "completed" && (
        <div className="flex items-center gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <AlertTriangle className="h-4 w-4 flex-none" />
          {overview.analysis_status === "not_run"
            ? "Data is uploaded but no analysis has run yet. Click “Run analysis” to generate findings."
            : "Uploaded data changed since the last analysis. Re-run the analysis to refresh findings."}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <StatCard
          label="Total uploaded spend"
          value={money(overview.total_spend, { compact: overview.total_spend > 100000 })}
          sub={overview.latest_period ? `${money(overview.latest_period_spend)} in ${overview.latest_period}` : "All billing periods"}
          icon={<CircleDollarSign className="h-4 w-4" />}
        />
        <StatCard
          label="Potential monthly savings"
          value={<span className="text-emerald-700">{money(overview.potential_monthly_savings)}</span>}
          sub={`${money(overview.savings_by_classification.confirmed ?? 0)} confirmed · ${money(overview.savings_by_classification.potential ?? 0)} potential`}
          icon={<PiggyBank className="h-4 w-4" />}
          accent="emerald"
        />
        <StatCard
          label="Findings"
          value={overview.findings_total}
          sub={`${overview.actionable_findings} actionable · ${overview.by_classification.insufficient_data ?? 0} need data`}
          icon={<SearchCheck className="h-4 w-4" />}
          accent="sky"
        />
        <StatCard
          label="High-risk findings"
          value={<span className={overview.high_risk_findings ? "text-red-700" : ""}>{overview.high_risk_findings}</span>}
          sub="Destructive or production-impacting actions"
          icon={<ShieldAlert className="h-4 w-4" />}
          accent="red"
        />
        <StatCard
          label="Analysis status"
          value={statusLabel}
          sub={overview.latest_run_at ? `Run #${overview.latest_run_id} · ${dateTime(overview.latest_run_at)}` : "No runs yet"}
          icon={<Activity className="h-4 w-4" />}
          accent={overview.analysis_status === "completed" ? "emerald" : "amber"}
        />
      </div>
      <p className="-mt-3 text-xs text-slate-500">
        Savings are estimates, not guarantees. Each resource is counted once; informational and insufficient-data findings add no savings.
      </p>

      <div className="grid gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-3" title="Estimated monthly savings by rule" subtitle="Counted savings only (de-duplicated per resource)">
          {savingsByRule.length ? (
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={savingsByRule} layout="vertical" margin={{ left: 20, right: 20 }}>
                <XAxis type="number" tickFormatter={(v: number) => `$${v}`} fontSize={12} stroke="#94a3b8" />
                <YAxis type="category" dataKey="rule" width={130} fontSize={12} stroke="#64748b" />
                <Tooltip formatter={(v) => money(Number(v))} cursor={{ fill: "#f1f5f9" }} />
                <Bar dataKey="value" name="Monthly savings" fill="#10b981" radius={[0, 4, 4, 0]} barSize={22} />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState title="No savings identified yet" description="Run the analysis to estimate savings." />
          )}
        </Card>
        <Card className="lg:col-span-2" title="Findings by classification" subtitle="Evidence strength behind each finding">
          {classData.length ? (
            <div className="flex items-center gap-4">
              <ResponsiveContainer width="55%" height={200}>
                <PieChart>
                  <Pie data={classData} dataKey="value" nameKey="name" innerRadius={50} outerRadius={80} paddingAngle={2}>
                    {classData.map((d) => (
                      <Cell key={d.key} fill={CLASS_COLORS[d.key] ?? "#94a3b8"} />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
              <ul className="space-y-2 text-sm">
                {classData.map((d) => (
                  <li key={d.key} className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 rounded-full" style={{ background: CLASS_COLORS[d.key] }} />
                    <span className="text-slate-600">{d.name}</span>
                    <span className="font-semibold tabular-nums">{d.value}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <EmptyState title="No findings yet" />
          )}
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-5">
        <Card
          className="lg:col-span-3"
          title="Top savings opportunities"
          action={
            <Button variant="ghost" onClick={() => navigate("findings")}>
              All findings <ArrowRight className="h-4 w-4" />
            </Button>
          }
        >
          {findings.loading && !findings.data ? (
            <Spinner />
          ) : findings.error ? (
            <ErrorBanner message={`Could not load findings: ${findings.error}`} onRetry={findings.reload} />
          ) : top.length ? (
            <ul className="-my-2 divide-y divide-slate-100">
              {top.map((f) => (
                <li key={f.id}>
                  <button onClick={() => navigate("findings", f.id)} className="flex w-full items-center gap-4 py-3 text-left hover:bg-slate-50">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-slate-900">{f.title}</p>
                      <div className="mt-1 flex flex-wrap gap-1.5">
                        <ClassificationBadge value={f.classification} />
                        <RiskBadge value={f.risk_level} />
                        <Badge>{RULE_LABELS[f.rule_id] ?? f.rule_id}</Badge>
                      </div>
                    </div>
                    <div className="text-right">
                      <p className="text-sm font-semibold text-emerald-700">{money(f.estimated_monthly_savings)}</p>
                      <p className="text-xs text-slate-500">per month</p>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="No savings opportunities" description="Nothing actionable was found in the current data." />
          )}
        </Card>

        <div className="space-y-6 lg:col-span-2">
          <Card title="Data readiness" action={<Button variant="ghost" onClick={() => navigate("data")}>Manage</Button>}>
            <ul className="space-y-3 text-sm">
              {(["billing", "inventory", "utilization"] as const).map((key) => {
                const d = overview.datasets[key];
                return (
                  <li key={key} className="flex items-center justify-between">
                    <span className="capitalize text-slate-700">{key === "inventory" ? "Resource inventory" : key === "utilization" ? "Utilization metrics" : "Billing export"}</span>
                    {d.records ? (
                      <Badge tone="emerald">{d.records.toLocaleString()} records</Badge>
                    ) : (
                      <Badge tone="amber">Missing</Badge>
                    )}
                  </li>
                );
              })}
            </ul>
            {overview.data_warnings.length > 0 && (
              <ul className="mt-4 space-y-1.5 border-t border-slate-100 pt-3 text-xs text-amber-800">
                {overview.data_warnings.map((w) => (
                  <li key={w} className="flex gap-1.5">
                    <AlertTriangle className="mt-0.5 h-3 w-3 flex-none" /> {w}
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card title="Remediation pipeline" action={<Button variant="ghost" onClick={() => navigate("remediation")}>Review</Button>}>
            <div className="grid grid-cols-4 gap-2 text-center">
              {(["pending", "approved", "rejected", "simulated"] as const).map((s) => (
                <div key={s} className="rounded-lg bg-slate-50 py-3">
                  <p className="text-lg font-semibold tabular-nums">{overview.remediation_status[s] ?? 0}</p>
                  <p className="text-[11px] capitalize text-slate-500">{s}</p>
                </div>
              ))}
            </div>
            <p className="mt-3 text-xs text-slate-500">Execution is simulated only. CosOpt never modifies AWS resources.</p>
          </Card>
        </div>
      </div>
    </div>
  );
}
