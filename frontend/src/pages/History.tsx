import { Fragment, useState } from "react";
import { ChevronDown, ChevronRight, History as HistoryIcon } from "lucide-react";
import { api } from "../lib/api";
import { useApp } from "../lib/appContext";
import { useApi } from "../lib/hooks";
import { dateTime, money, RULE_LABELS } from "../lib/format";
import { Badge, Card, cn, EmptyState, ErrorBanner, Spinner } from "../components/ui";
import UploadHistory from "../components/UploadHistory";

export default function HistoryPage() {
  const { version } = useApp();
  const runs = useApi(() => api.runs(), [version]);
  const uploads = useApi(() => api.uploads(), [version]);
  const [open, setOpen] = useState<number | null>(null);

  return (
    <div className="space-y-6">
      <Card title="Analysis history" subtitle="Every run records its thresholds and input uploads, so results are reproducible.">
        {runs.error ? (
          <ErrorBanner message={runs.error} onRetry={runs.reload} />
        ) : runs.loading && !runs.data ? (
          <Spinner />
        ) : !runs.data?.length ? (
          <EmptyState icon={<HistoryIcon className="h-6 w-6" />} title="No analysis runs yet" />
        ) : (
          <div className="-mx-5 -my-5 overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="w-8 px-3 py-2.5" />
                  <th className="px-3 py-2.5">Run</th>
                  <th className="px-3 py-2.5">Completed</th>
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-3 py-2.5 text-right">Findings</th>
                  <th className="px-3 py-2.5 text-right">High risk</th>
                  <th className="px-3 py-2.5 text-right">Potential savings / mo</th>
                  <th className="px-3 py-2.5">Thresholds</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {runs.data.map((r, i) => (
                  <Fragment key={r.id}>
                    <tr className={cn("cursor-pointer hover:bg-slate-50", open === r.id && "bg-slate-50")} onClick={() => setOpen(open === r.id ? null : r.id)}>
                      <td className="px-3 py-2.5 text-slate-400">{open === r.id ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}</td>
                      <td className="px-3 py-2.5 font-medium">
                        #{r.id} {i === 0 && <Badge tone="emerald" className="ml-1">Latest</Badge>} {r.is_sample && <Badge tone="violet" className="ml-1">Sample</Badge>}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-slate-600">{dateTime(r.completed_at)}</td>
                      <td className="px-3 py-2.5">
                        <Badge tone={r.status === "completed" ? "emerald" : "red"}>{r.status}</Badge>
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums">{r.summary.findings_total ?? 0}</td>
                      <td className="px-3 py-2.5 text-right tabular-nums">{r.summary.high_risk_findings ?? 0}</td>
                      <td className="px-3 py-2.5 text-right font-medium tabular-nums text-emerald-700">{money(r.summary.potential_monthly_savings ?? 0)}</td>
                      <td className="px-3 py-2.5 text-xs">{r.summary.thresholds_customized ? <Badge tone="amber">Custom</Badge> : <span className="text-slate-500">Default</span>}</td>
                    </tr>
                    {open === r.id && (
                      <tr className="bg-slate-50">
                        <td />
                        <td colSpan={7} className="px-3 pb-4 pt-1 text-xs">
                          {r.error && <p className="mb-2 text-red-700">{r.error}</p>}
                          <div className="grid gap-4 md:grid-cols-3">
                            <div>
                              <p className="mb-1 font-semibold text-slate-700">Summary</p>
                              <ul className="space-y-0.5 text-slate-600">
                                <li>Total spend analysed: {money(r.summary.total_spend ?? 0)}</li>
                                <li>Latest billing period: {r.summary.latest_period ?? "—"}</li>
                                <li>Data as of: {r.summary.reference_date?.slice(0, 10) ?? "—"}</li>
                                <li>Remediations generated: {r.summary.remediations_generated ?? 0}</li>
                                <li>Duplicate findings prevented: {r.summary.duplicate_findings_prevented ?? 0}</li>
                                <li>Input uploads: {r.upload_ids.join(", ") || "none"}</li>
                              </ul>
                            </div>
                            <div>
                              <p className="mb-1 font-semibold text-slate-700">Findings by rule</p>
                              <ul className="space-y-0.5 text-slate-600">
                                {Object.entries(r.summary.by_rule ?? {}).map(([k, v]) => (
                                  <li key={k}>
                                    {RULE_LABELS[k] ?? k}: {v}
                                  </li>
                                ))}
                              </ul>
                            </div>
                            <div>
                              <p className="mb-1 font-semibold text-slate-700">Thresholds used</p>
                              <ul className="space-y-0.5 font-mono text-[11px] text-slate-600">
                                {Object.entries(r.thresholds).flatMap(([rule, t]) =>
                                  Object.entries(t).map(([k, v]) => (
                                    <li key={rule + k}>
                                      {rule}.{k} = {v}
                                    </li>
                                  )),
                                )}
                              </ul>
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="Upload history" subtitle="File names, timestamps, processing status and validation errors.">
        {uploads.error ? (
          <ErrorBanner message={uploads.error} onRetry={uploads.reload} />
        ) : uploads.loading && !uploads.data ? (
          <Spinner />
        ) : (
          <UploadHistory uploads={uploads.data ?? []} />
        )}
      </Card>
    </div>
  );
}
