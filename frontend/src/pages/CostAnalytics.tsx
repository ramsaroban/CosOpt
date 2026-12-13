import { useMemo, useState } from "react";
import { BarChart3, CircleDollarSign, Globe2, Layers } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { useApp } from "../lib/appContext";
import { useApi } from "../lib/hooks";
import { money, RESOURCE_LABELS } from "../lib/format";
import { Badge, Button, Card, EmptyState, ErrorBanner, Spinner, StatCard } from "../components/ui";

const PALETTE = ["#10b981", "#0ea5e9", "#8b5cf6", "#f59e0b", "#ef4444", "#14b8a6", "#64748b", "#ec4899"];

export default function CostAnalyticsPage() {
  const { version, navigate } = useApp();
  const costs = useApi(() => api.costs(), [version]);
  const [query, setQuery] = useState("");

  const trendData = useMemo(() => {
    if (!costs.data) return { rows: [], services: [] as string[] };
    const top = costs.data.by_service.slice(0, 5).map((s) => s.service);
    const rows = costs.data.trend.map((t) => {
      const row: Record<string, number | string> = { period: t.period };
      let other = 0;
      for (const [svc, cost] of Object.entries(t.services)) {
        if (top.includes(svc)) row[svc] = cost;
        else other += cost;
      }
      if (other > 0) row["Other"] = Math.round(other * 100) / 100;
      return row;
    });
    const services = rows.some((r) => "Other" in r) ? [...top, "Other"] : top;
    return { rows, services };
  }, [costs.data]);

  if (costs.error) return <ErrorBanner message={costs.error} onRetry={costs.reload} />;
  if (costs.loading && !costs.data) return <Spinner />;
  const data = costs.data!;
  if (!data.by_service.length) {
    return (
      <Card>
        <EmptyState
          icon={<BarChart3 className="h-6 w-6" />}
          title="No billing data"
          description="Upload a billing export to see spend by service, region, resource and period."
          action={<Button variant="primary" onClick={() => navigate("data")}>Upload billing data</Button>}
        />
      </Card>
    );
  }

  const total = data.by_service.reduce((a, s) => a + s.cost, 0);
  const latest = data.trend.at(-1);
  const previous = data.trend.at(-2);
  const delta = latest && previous && previous.total ? (latest.total - previous.total) / previous.total : null;
  const filtered = data.resources.filter((r) =>
    [r.resource_id, r.name ?? "", r.service, r.region ?? ""].some((v) => v.toLowerCase().includes(query.toLowerCase())),
  );

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Total spend (all periods)" value={money(total)} sub={`${data.periods.length} billing period(s): ${data.periods.join(", ")}`} icon={<CircleDollarSign className="h-4 w-4" />} />
        <StatCard
          label={`Latest period (${data.latest_period})`}
          value={money(latest?.total)}
          sub={delta !== null ? `${delta >= 0 ? "▲" : "▼"} ${(Math.abs(delta) * 100).toFixed(1)}% vs ${previous?.period}` : "No prior period"}
          icon={<BarChart3 className="h-4 w-4" />}
          accent="sky"
        />
        <StatCard label="Billed resources" value={data.resource_count} sub="Line items with a resource ID" icon={<Layers className="h-4 w-4" />} accent="emerald" />
        <StatCard label="Unattributed cost" value={money(data.unattributed_cost)} sub="No resource ID (e.g. data transfer, monitoring)" icon={<Globe2 className="h-4 w-4" />} accent="amber" />
      </div>

      <Card title="Cost trend by service" subtitle="Monthly spend, top 5 services plus other">
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={trendData.rows}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
            <XAxis dataKey="period" fontSize={12} stroke="#64748b" />
            <YAxis tickFormatter={(v: number) => money(v, { compact: true })} fontSize={12} stroke="#94a3b8" />
            <Tooltip formatter={(v) => money(Number(v))} cursor={{ fill: "#f8fafc" }} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            {trendData.services.map((svc, i) => (
              <Bar key={svc} dataKey={svc} stackId="a" fill={PALETTE[i % PALETTE.length]} maxBarSize={70} />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Spend by service" subtitle="All periods">
          <ResponsiveContainer width="100%" height={Math.max(200, data.by_service.length * 36)}>
            <BarChart data={data.by_service} layout="vertical" margin={{ left: 10, right: 30 }}>
              <XAxis type="number" tickFormatter={(v: number) => money(v, { compact: true })} fontSize={12} stroke="#94a3b8" />
              <YAxis type="category" dataKey="service" width={140} fontSize={12} stroke="#64748b" />
              <Tooltip formatter={(v) => money(Number(v))} cursor={{ fill: "#f1f5f9" }} />
              <Bar dataKey="cost" name="Spend" fill="#0ea5e9" radius={[0, 4, 4, 0]} barSize={20} />
            </BarChart>
          </ResponsiveContainer>
        </Card>
        <Card title="Spend by region" subtitle="All periods ('global' = no region on the line item)">
          <div className="flex flex-col items-center gap-4 sm:flex-row">
            <ResponsiveContainer width="100%" height={240}>
              <PieChart>
                <Pie data={data.by_region} dataKey="cost" nameKey="region" innerRadius={55} outerRadius={95} paddingAngle={2}>
                  {data.by_region.map((r, i) => (
                    <Cell key={r.region} fill={PALETTE[i % PALETTE.length]} />
                  ))}
                </Pie>
                <Tooltip formatter={(v) => money(Number(v))} />
              </PieChart>
            </ResponsiveContainer>
            <ul className="w-full space-y-2 text-sm sm:w-56">
              {data.by_region.map((r, i) => (
                <li key={r.region} className="flex items-center gap-2">
                  <span className="h-2.5 w-2.5 rounded-full" style={{ background: PALETTE[i % PALETTE.length] }} />
                  <span className="flex-1 font-mono text-xs text-slate-700">{r.region}</span>
                  <span className="tabular-nums text-slate-900">{money(r.cost)}</span>
                  <span className="w-10 text-right text-xs text-slate-500">{((r.cost / total) * 100).toFixed(0)}%</span>
                </li>
              ))}
            </ul>
          </div>
        </Card>
      </div>

      <Card
        title="Resource-level costs"
        subtitle={`Sorted by ${data.latest_period} cost`}
        action={
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter resources…"
            className="w-56 rounded-lg border border-slate-300 px-3 py-1.5 text-sm focus:border-emerald-500 focus:outline-none"
          />
        }
      >
        <div className="-mx-5 -my-5 overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-5 py-2.5">Resource</th>
                <th className="px-3 py-2.5">Type</th>
                <th className="px-3 py-2.5">Service</th>
                <th className="px-3 py-2.5">Region</th>
                <th className="px-3 py-2.5 text-right">{data.latest_period}</th>
                <th className="px-5 py-2.5 text-right">All periods</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filtered.map((r) => (
                <tr key={r.resource_id} className="hover:bg-slate-50">
                  <td className="px-5 py-2.5">
                    <p className="font-mono text-xs text-slate-900">{r.resource_id}</p>
                    {r.name && <p className="text-xs text-slate-500">{r.name}</p>}
                  </td>
                  <td className="px-3 py-2.5 text-xs">
                    {r.resource_type ? RESOURCE_LABELS[r.resource_type] ?? r.resource_type : <Badge tone="amber">Not in inventory</Badge>}
                  </td>
                  <td className="px-3 py-2.5 text-xs text-slate-600">{r.service}</td>
                  <td className="px-3 py-2.5 font-mono text-xs text-slate-600">{r.region ?? "—"}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums font-medium">{money(r.latest_period_cost)}</td>
                  <td className="px-5 py-2.5 text-right tabular-nums text-slate-600">{money(r.total_cost)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!filtered.length && <EmptyState title="No matching resources" />}
        </div>
      </Card>
    </div>
  );
}
