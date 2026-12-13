import { useEffect, useState } from "react";
import { RotateCcw, SlidersHorizontal } from "lucide-react";
import { api } from "../lib/api";
import { useApp } from "../lib/appContext";
import { useApi } from "../lib/hooks";
import { titleCase } from "../lib/format";
import { Badge, Button, Card, ErrorBanner, RiskBadge, SectionLabel, Spinner } from "../components/ui";

export default function RulesPage() {
  const { runAnalysis, analysisRunning, navigate } = useApp();
  const rules = useApi(() => api.rules(), []);
  const [values, setValues] = useState<Record<string, Record<string, string>>>({});

  const defaults = () =>
    Object.fromEntries((rules.data ?? []).map((r) => [r.rule_id, Object.fromEntries(Object.entries(r.thresholds).map(([k, v]) => [k, String(v)]))]));

  useEffect(() => {
    if (rules.data) setValues(defaults());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rules.data]);

  if (rules.error) return <ErrorBanner message={rules.error} onRetry={rules.reload} />;
  if (rules.loading || !rules.data) return <Spinner />;

  const overrides: Record<string, Record<string, number>> = {};
  let invalid = false;
  for (const rule of rules.data) {
    for (const [key, def] of Object.entries(rule.thresholds)) {
      const raw = values[rule.rule_id]?.[key] ?? String(def);
      const num = Number(raw);
      if (raw.trim() === "" || Number.isNaN(num) || num < 0) invalid = true;
      else if (num !== def) (overrides[rule.rule_id] ??= {})[key] = num;
    }
  }
  const changed = Object.keys(overrides).length > 0;

  const run = async () => {
    if (await runAnalysis(overrides)) navigate("findings");
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="rounded-lg bg-sky-50 p-2 text-sky-700">
          <SlidersHorizontal className="h-5 w-5" />
        </div>
        <div className="min-w-0 flex-1">
          <h3 className="text-sm font-semibold text-slate-900">Deterministic, configurable rules</h3>
          <p className="text-xs text-slate-600">
            Every finding comes from the explicit logic below. No machine learning or LLM is involved. Adjust thresholds and re-run; each run records the
            thresholds it used.
          </p>
        </div>
        <Button onClick={() => setValues(defaults())} disabled={!changed}>
          <RotateCcw className="h-4 w-4" /> Reset to defaults
        </Button>
        <Button variant="primary" onClick={() => void run()} loading={analysisRunning} disabled={invalid}>
          Run with {changed ? "custom" : "default"} thresholds
        </Button>
      </div>
      {invalid && <ErrorBanner message="Thresholds must be non-negative numbers." />}

      {rules.data.map((rule) => (
        <Card
          key={rule.rule_id}
          title={
            <span className="flex flex-wrap items-center gap-2">
              {rule.name} <Badge>{rule.rule_id}</Badge> <RiskBadge value={rule.default_risk_level} />
            </span>
          }
          subtitle={rule.description}
        >
          <div className="grid gap-6 lg:grid-cols-2">
            <div className="space-y-4">
              <div>
                <SectionLabel>Detection logic</SectionLabel>
                <ol className="list-decimal space-y-1 pl-4 text-sm text-slate-700">
                  {rule.detection_logic.map((l) => (
                    <li key={l}>{l}</li>
                  ))}
                </ol>
              </div>
              <div>
                <SectionLabel>Savings method</SectionLabel>
                <p className="text-sm text-slate-700">{rule.savings_method}</p>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <SectionLabel>Required inputs</SectionLabel>
                  <ul className="space-y-0.5 font-mono text-[11px] text-slate-600">
                    {rule.required_inputs.map((i) => (
                      <li key={i}>{i}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <SectionLabel>Optional inputs</SectionLabel>
                  <ul className="space-y-0.5 font-mono text-[11px] text-slate-600">
                    {rule.optional_inputs.map((i) => (
                      <li key={i}>{i}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>
            <div>
              <SectionLabel>Thresholds</SectionLabel>
              <div className="space-y-3">
                {Object.entries(rule.thresholds).map(([key, def]) => (
                  <label key={key} className="block">
                    <span className="flex items-center justify-between text-xs font-medium text-slate-700">
                      {titleCase(key)}
                      <span className="font-normal text-slate-400">default {def}</span>
                    </span>
                    <input
                      type="number"
                      min={0}
                      step="any"
                      value={values[rule.rule_id]?.[key] ?? String(def)}
                      onChange={(e) => setValues((v) => ({ ...v, [rule.rule_id]: { ...v[rule.rule_id], [key]: e.target.value } }))}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm tabular-nums focus:border-emerald-500 focus:outline-none"
                    />
                    <span className="mt-0.5 block text-[11px] text-slate-500">{rule.threshold_descriptions[key]}</span>
                  </label>
                ))}
              </div>
            </div>
          </div>
        </Card>
      ))}
    </div>
  );
}
