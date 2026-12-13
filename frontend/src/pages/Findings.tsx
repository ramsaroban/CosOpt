import { useMemo, useState } from "react";
import { AlertTriangle, ArrowRight, Calculator, ClipboardList, Lightbulb, SearchCheck } from "lucide-react";
import { api, type Classification, type Finding } from "../lib/api";
import { useApp } from "../lib/appContext";
import { useApi } from "../lib/hooks";
import { displayValue, money, RESOURCE_LABELS, RULE_LABELS, titleCase } from "../lib/format";
import {
  Badge,
  Button,
  Card,
  ClassificationBadge,
  CompletenessBar,
  Drawer,
  EmptyState,
  ErrorBanner,
  RiskBadge,
  SectionLabel,
  Spinner,
  StatusBadge,
  Tabs,
} from "../components/ui";

type Filter = "all" | Classification;

function FindingDetail({ finding }: { finding: Finding }) {
  const { navigate } = useApp();
  const calc = finding.savings_calculation;
  return (
    <div className="space-y-6">
      <p className="text-sm leading-relaxed text-slate-700">{finding.description}</p>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          ["Monthly cost", money(finding.monthly_cost)],
          ["Est. monthly savings", money(finding.estimated_monthly_savings)],
          ["Confidence", titleCase(finding.confidence)],
          ["Region", finding.region ?? "—"],
        ].map(([label, value]) => (
          <div key={label} className="rounded-lg bg-slate-50 p-3">
            <p className="text-[11px] uppercase tracking-wide text-slate-500">{label}</p>
            <p className="mt-1 text-sm font-semibold text-slate-900">{value}</p>
          </div>
        ))}
      </div>

      <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4">
        <p className="mb-1 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-emerald-800">
          <Lightbulb className="h-3.5 w-3.5" /> Recommended action
        </p>
        <p className="text-sm text-emerald-950">{finding.recommended_action}</p>
        {finding.remediation_id && (
          <Button className="mt-3" variant="primary" onClick={() => navigate("remediation", finding.remediation_id)}>
            Review remediation commands <ArrowRight className="h-4 w-4" />
          </Button>
        )}
      </div>

      {finding.warnings.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
          <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-amber-800">
            <AlertTriangle className="h-3.5 w-3.5" /> Warnings
          </p>
          <ul className="space-y-1.5 text-sm text-amber-950">
            {finding.warnings.map((w) => (
              <li key={w}>• {w}</li>
            ))}
          </ul>
        </div>
      )}

      <div>
        <SectionLabel>Supporting evidence</SectionLabel>
        <div className="overflow-hidden rounded-lg border border-slate-200">
          <table className="w-full text-sm">
            <tbody className="divide-y divide-slate-100">
              {finding.evidence.map((e) => (
                <tr key={e.label}>
                  <td className="w-44 bg-slate-50 px-3 py-2 align-top text-xs font-medium text-slate-600">{e.label}</td>
                  <td className="px-3 py-2 align-top">
                    <p className="break-words text-slate-900">{displayValue(e.value)}</p>
                    <p className="mt-0.5 text-[11px] text-slate-400">Source: {e.source}</p>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div>
        <SectionLabel>
          <span className="inline-flex items-center gap-1.5">
            <Calculator className="h-3.5 w-3.5" /> Savings calculation
          </span>
        </SectionLabel>
        <div className="space-y-2 rounded-lg border border-slate-200 p-4 text-sm">
          <p>
            <span className="text-slate-500">Method:</span> <span className="font-medium">{titleCase(calc.method ?? "none")}</span>
            {finding.estimated_monthly_savings !== null && (
              <Badge tone={finding.savings_counted ? "emerald" : "slate"} className="ml-2">
                {finding.savings_counted ? "Counted in totals" : "Not counted in totals"}
              </Badge>
            )}
          </p>
          {calc.formula && <p className="rounded bg-slate-50 px-2 py-1 font-mono text-xs text-slate-700">{calc.formula}</p>}
          {calc.inputs && Object.keys(calc.inputs).length > 0 && (
            <p className="text-xs text-slate-600">
              <span className="text-slate-500">Inputs:</span> {displayValue(calc.inputs)}
            </p>
          )}
          {calc.source && (
            <p className="text-xs text-slate-600">
              <span className="text-slate-500">Source data:</span> {calc.source}
            </p>
          )}
          {calc.excluded_reason && <p className="text-xs text-amber-700">Excluded from totals: {calc.excluded_reason}</p>}
          {calc.assumptions && calc.assumptions.length > 0 && (
            <ul className="mt-1 space-y-1 border-t border-slate-100 pt-2 text-xs text-slate-600">
              {calc.assumptions.map((a) => (
                <li key={a}>• {a}</li>
              ))}
            </ul>
          )}
          <p className="border-t border-slate-100 pt-2 text-[11px] text-slate-400">Estimates are not guaranteed savings.</p>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <SectionLabel>Data completeness</SectionLabel>
          <CompletenessBar value={finding.data_completeness} />
          {finding.missing_data.length > 0 && (
            <p className="mt-2 text-xs text-slate-600">Missing: {finding.missing_data.map(titleCase).join(", ")}</p>
          )}
        </div>
        <div>
          <SectionLabel>Detection rule</SectionLabel>
          <p className="text-sm text-slate-900">{finding.rule_name}</p>
          <p className="font-mono text-xs text-slate-500">
            {finding.rule_id} · {titleCase(finding.category)}
          </p>
          <button onClick={() => navigate("rules")} className="mt-1 text-xs font-medium text-emerald-700 hover:underline">
            View rule logic
          </button>
        </div>
      </div>
    </div>
  );
}

export default function FindingsPage({ focusId }: { focusId: number | null }) {
  const { version, navigate } = useApp();
  const findings = useApi(() => api.findings(), [version]);
  const [filter, setFilter] = useState<Filter>("all");
  const [risk, setRisk] = useState("all");
  const [rule, setRule] = useState("all");
  const [query, setQuery] = useState("");

  const all = findings.data ?? [];
  const counts = useMemo(() => {
    const c: Record<string, number> = { all: all.length };
    for (const f of all) c[f.classification] = (c[f.classification] ?? 0) + 1;
    return c;
  }, [all]);
  const visible = all.filter(
    (f) =>
      (filter === "all" || f.classification === filter) &&
      (risk === "all" || f.risk_level === risk) &&
      (rule === "all" || f.rule_id === rule) &&
      (f.resource_id.toLowerCase().includes(query.toLowerCase()) || f.title.toLowerCase().includes(query.toLowerCase())),
  );
  const selected = focusId ? all.find((f) => f.id === focusId) ?? null : null;

  if (findings.error) return <ErrorBanner message={findings.error} onRetry={findings.reload} />;
  if (findings.loading && !findings.data) return <Spinner />;
  if (!all.length) {
    return (
      <Card>
        <EmptyState
          icon={<SearchCheck className="h-6 w-6" />}
          title="No findings yet"
          description="Upload data and run the analysis. Findings appear here with their evidence, savings calculation and data completeness."
          action={<Button variant="primary" onClick={() => navigate("data")}>Go to data sources</Button>}
        />
      </Card>
    );
  }

  const label = (key: Filter, text: string) => (
    <span>
      {text} <span className="ml-1 text-slate-400">{counts[key] ?? 0}</span>
    </span>
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Tabs<Filter>
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: label("all", "All") },
            { value: "confirmed", label: label("confirmed", "Confirmed") },
            { value: "potential", label: label("potential", "Potential") },
            { value: "insufficient_data", label: label("insufficient_data", "Insufficient data") },
            { value: "informational", label: label("informational", "Informational") },
          ]}
        />
        <select value={risk} onChange={(e) => setRisk(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm">
          <option value="all">All risk levels</option>
          <option value="high">High risk</option>
          <option value="medium">Medium risk</option>
          <option value="low">Low risk</option>
        </select>
        <select value={rule} onChange={(e) => setRule(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm">
          <option value="all">All rules</option>
          {Object.entries(RULE_LABELS).map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search resource ID…"
          className="ml-auto w-56 rounded-lg border border-slate-300 px-3 py-1.5 text-sm focus:border-emerald-500 focus:outline-none"
        />
      </div>

      <Card className="overflow-hidden">
        <div className="-mx-5 -my-5 overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-5 py-2.5">Resource</th>
                <th className="px-3 py-2.5">Finding</th>
                <th className="px-3 py-2.5">Classification</th>
                <th className="px-3 py-2.5">Risk</th>
                <th className="px-3 py-2.5 text-right">Est. savings / mo</th>
                <th className="px-3 py-2.5">Data</th>
                <th className="px-5 py-2.5">Remediation</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {visible.map((f) => (
                <tr key={f.id} onClick={() => navigate("findings", f.id)} className="cursor-pointer hover:bg-slate-50">
                  <td className="px-5 py-3">
                    <p className="font-mono text-xs text-slate-900">{f.resource_id}</p>
                    <p className="text-xs text-slate-500">
                      {RESOURCE_LABELS[f.resource_type] ?? f.resource_type} · {f.region ?? "—"}
                    </p>
                  </td>
                  <td className="max-w-sm px-3 py-3">
                    <p className="truncate font-medium text-slate-900">{f.title}</p>
                    <p className="text-xs text-slate-500">
                      {f.rule_id} · {titleCase(f.category)}
                    </p>
                  </td>
                  <td className="px-3 py-3">
                    <ClassificationBadge value={f.classification} />
                  </td>
                  <td className="px-3 py-3">
                    <RiskBadge value={f.risk_level} />
                  </td>
                  <td className="px-3 py-3 text-right tabular-nums">
                    {f.estimated_monthly_savings !== null ? (
                      <span className={f.savings_counted ? "font-semibold text-emerald-700" : "text-slate-400 line-through"} title={f.savings_counted ? "Counted in totals" : "Not counted in totals"}>
                        {money(f.estimated_monthly_savings)}
                      </span>
                    ) : (
                      <span className="text-slate-400">—</span>
                    )}
                  </td>
                  <td className="px-3 py-3">
                    <CompletenessBar value={f.data_completeness} />
                  </td>
                  <td className="px-5 py-3">
                    {f.remediation_status ? <StatusBadge value={f.remediation_status} /> : <span className="text-xs text-slate-400">Review only</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!visible.length && <EmptyState icon={<ClipboardList className="h-6 w-6" />} title="No findings match these filters" />}
        </div>
      </Card>

      <Drawer
        open={selected !== null}
        onClose={() => navigate("findings")}
        title={
          selected && (
            <div>
              <p className="font-mono text-xs text-slate-500">
                {selected.resource_id} · {RESOURCE_LABELS[selected.resource_type] ?? selected.resource_type}
              </p>
              <h2 className="mt-0.5 text-base font-semibold text-slate-900">{selected.title}</h2>
              <div className="mt-2 flex flex-wrap gap-1.5">
                <ClassificationBadge value={selected.classification} />
                <RiskBadge value={selected.risk_level} />
                <Badge>{RULE_LABELS[selected.rule_id] ?? selected.rule_id}</Badge>
              </div>
            </div>
          )
        }
      >
        {selected && <FindingDetail finding={selected} />}
      </Drawer>
    </div>
  );
}
