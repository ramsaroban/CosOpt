import { useEffect, useRef, useState } from "react";
import { AlertOctagon, CheckCircle2, FlaskConical, ShieldCheck, Terminal, Wrench, XCircle } from "lucide-react";
import { api, type Remediation, type RemediationStatus } from "../lib/api";
import { useApp } from "../lib/appContext";
import { useApi } from "../lib/hooks";
import { dateTime, money, RULE_LABELS } from "../lib/format";
import { Badge, Button, Card, cn, CodeBlock, EmptyState, ErrorBanner, RiskBadge, SectionLabel, Spinner, StatusBadge, Tabs } from "../components/ui";

type Filter = "all" | RemediationStatus;

function RemediationCard({ rem, reviewer, focused, onChanged }: { rem: Remediation; reviewer: string; focused: boolean; onChanged: () => void }) {
  const { toast, navigate } = useApp();
  const [tab, setTab] = useState<"cli" | "boto3">("cli");
  const [ack, setAck] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (focused) ref.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [focused]);

  const act = async (kind: "approve" | "reject" | "simulate") => {
    setBusy(kind);
    try {
      if (kind === "approve") {
        await api.approve(rem.id, reviewer || "reviewer", note || null, ack);
        toast(`Approved: ${rem.title}. Nothing has been executed.`);
      } else if (kind === "reject") {
        await api.reject(rem.id, reviewer || "reviewer", note || null);
        toast(`Rejected: ${rem.title}.`, "info");
      } else {
        const res = await api.simulate(rem.id);
        toast(res.message);
      }
      onChanged();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Request failed", "error");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div ref={ref} className={cn("min-w-0 rounded-xl border bg-white shadow-sm", focused ? "border-emerald-400 ring-2 ring-emerald-100" : "border-slate-200")}>
      <div className="flex flex-wrap items-start gap-4 border-b border-slate-100 px-5 py-4">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <StatusBadge value={rem.status} />
            {rem.destructive && (
              <Badge tone="red">
                <AlertOctagon className="h-3 w-3" /> Destructive
              </Badge>
            )}
            {rem.disruptive && <Badge tone="amber">Disruptive</Badge>}
            {!rem.destructive && !rem.disruptive && <Badge tone="emerald">Non-destructive</Badge>}
            {rem.risk_level && <RiskBadge value={rem.risk_level} />}
            {rem.rule_id && <Badge>{RULE_LABELS[rem.rule_id] ?? rem.rule_id}</Badge>}
          </div>
          <h3 className="mt-2 text-base font-semibold text-slate-900">{rem.title}</h3>
          <p className="font-mono text-xs text-slate-500">
            {rem.resource_id} · {rem.region}
          </p>
        </div>
        <div className="text-right">
          <p className="text-xs text-slate-500">Est. monthly savings</p>
          <p className="text-lg font-semibold text-emerald-700">{money(rem.estimated_monthly_savings)}</p>
          <button onClick={() => navigate("findings", rem.finding_id)} className="text-xs font-medium text-emerald-700 hover:underline">
            View finding & evidence
          </button>
        </div>
      </div>

      <div className="grid gap-6 px-5 py-4 lg:grid-cols-5">
        <div className="min-w-0 space-y-4 lg:col-span-2">
          <div>
            <SectionLabel>Purpose</SectionLabel>
            <p className="text-sm text-slate-700">{rem.purpose}</p>
          </div>
          <div>
            <SectionLabel>Expected impact</SectionLabel>
            <p className="text-sm text-slate-700">{rem.expected_impact}</p>
          </div>
          <div className={cn("rounded-lg border p-3", rem.destructive ? "border-red-200 bg-red-50" : "border-amber-200 bg-amber-50")}>
            <SectionLabel>Risks</SectionLabel>
            <ul className={cn("space-y-1 text-xs", rem.destructive ? "text-red-900" : "text-amber-900")}>
              {rem.risks.map((r) => (
                <li key={r}>• {r}</li>
              ))}
            </ul>
          </div>
          <div>
            <SectionLabel>Prerequisites</SectionLabel>
            <ul className="space-y-1 text-xs text-slate-600">
              {rem.prerequisites.map((p) => (
                <li key={p}>☐ {p}</li>
              ))}
            </ul>
          </div>
        </div>

        <div className="min-w-0 space-y-3 lg:col-span-3">
          <Tabs
            value={tab}
            onChange={setTab}
            options={[
              { value: "cli", label: "AWS CLI" },
              { value: "boto3", label: "Boto3 (Python)" },
            ]}
          />
          {tab === "cli" ? (
            <ol className="space-y-3">
              {rem.cli_steps.map((s) => (
                <li key={s.step}>
                  <p className="mb-1 flex items-center gap-2 text-xs font-medium text-slate-700">
                    <span className={cn("flex h-5 w-5 items-center justify-center rounded-full text-[10px] font-semibold", s.destructive ? "bg-red-600 text-white" : "bg-slate-200 text-slate-700")}>
                      {s.step}
                    </span>
                    {s.description}
                    {s.optional && <Badge>Optional</Badge>}
                    {s.destructive && <Badge tone="red">Destructive</Badge>}
                  </p>
                  <CodeBlock code={s.command} destructive={s.destructive} />
                </li>
              ))}
            </ol>
          ) : (
            <CodeBlock code={rem.boto3_code} language="python" destructive={rem.destructive} />
          )}
          <p className="flex items-center gap-1.5 text-[11px] text-slate-500">
            <Terminal className="h-3 w-3" /> Generated from validated resource IDs and regions. CosOpt never runs these commands.
          </p>
        </div>
      </div>

      <div className="border-t border-slate-100 bg-slate-50/60 px-5 py-4">
        {rem.status === "pending" && (
          <div className="flex flex-wrap items-end gap-3">
            <label className="min-w-64 flex-1 text-xs text-slate-600">
              Review note (optional)
              <input
                value={note}
                onChange={(e) => setNote(e.target.value)}
                maxLength={2000}
                placeholder="e.g. Confirmed with owner in change ticket CHG-1234"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm focus:border-emerald-500 focus:outline-none"
              />
            </label>
            {rem.destructive && (
              <label className="flex max-w-xs items-start gap-2 text-xs text-red-800">
                <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} className="mt-0.5" />I understand this action is destructive and irreversible.
              </label>
            )}
            <Button variant="danger" onClick={() => void act("reject")} loading={busy === "reject"} disabled={busy !== null}>
              <XCircle className="h-4 w-4" /> Reject
            </Button>
            <Button variant="success" onClick={() => void act("approve")} loading={busy === "approve"} disabled={busy !== null || (rem.destructive && !ack)}>
              <CheckCircle2 className="h-4 w-4" /> Approve
            </Button>
          </div>
        )}
        {rem.status !== "pending" && (
          <div className="flex flex-wrap items-center gap-3 text-xs text-slate-600">
            <span>
              {rem.status === "rejected" ? "Rejected" : "Approved"} by <b>{rem.reviewer}</b> · {dateTime(rem.reviewed_at)}
              {rem.review_note && <> · “{rem.review_note}”</>}
            </span>
            {rem.status === "approved" && (
              <Button className="ml-auto" variant="primary" onClick={() => void act("simulate")} loading={busy === "simulate"}>
                <FlaskConical className="h-4 w-4" /> Run simulation
              </Button>
            )}
          </div>
        )}
        {rem.status === "simulated" && (
          <div className="mt-3 rounded-lg border border-violet-200 bg-white p-3">
            <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-violet-800">
              <FlaskConical className="h-3.5 w-3.5" /> Simulation log · {dateTime(rem.simulated_at)} · no AWS API was called
            </p>
            <ol className="space-y-1.5 font-mono text-[11px]">
              {rem.simulation_log.map((l) => (
                <li key={l.step} className="text-slate-700">
                  <span className="text-violet-700">[SIMULATED]</span> {l.step}. {l.description}
                  {l.command && <span className="block truncate pl-4 text-slate-500">$ {l.command}</span>}
                  <span className="block pl-4 text-slate-500">→ {l.result}</span>
                </li>
              ))}
            </ol>
          </div>
        )}
      </div>
    </div>
  );
}

export default function RemediationPage({ focusId }: { focusId: number | null }) {
  const { version, refresh, navigate } = useApp();
  const rems = useApi(() => api.remediations(), [version]);
  const [filter, setFilter] = useState<Filter>("all");
  const [reviewer, setReviewer] = useState(() => localStorage.getItem("cosopt.reviewer") ?? "");

  useEffect(() => {
    localStorage.setItem("cosopt.reviewer", reviewer);
  }, [reviewer]);

  if (rems.error) return <ErrorBanner message={rems.error} onRetry={rems.reload} />;
  if (rems.loading && !rems.data) return <Spinner />;
  const all = rems.data ?? [];
  const count = (s: Filter) => (s === "all" ? all.length : all.filter((r) => r.status === s).length);
  const visible = all.filter((r) => filter === "all" || r.status === filter);

  return (
    <div className="space-y-4">
      <div className="flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-5 py-4 text-sm text-emerald-950">
        <ShieldCheck className="mt-0.5 h-5 w-5 flex-none text-emerald-700" />
        <div>
          <p className="font-semibold">Simulation-only remediation</p>
          <p className="text-emerald-900">
            Commands are generated deterministically from validated uploaded data for human review. Approval enables a simulated run only.
            CosOpt holds no AWS credentials and never stops, modifies or deletes any resource.
          </p>
        </div>
      </div>

      {!all.length ? (
        <Card>
          <EmptyState
            icon={<Wrench className="h-6 w-6" />}
            title="No remediation to review"
            description="Remediation is generated for actionable findings (idle instances, unattached volumes, rightsizing). Run an analysis first."
            action={<Button onClick={() => navigate("findings")}>View findings</Button>}
          />
        </Card>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <Tabs<Filter>
              value={filter}
              onChange={setFilter}
              options={(["all", "pending", "approved", "rejected", "simulated"] as Filter[]).map((s) => ({
                value: s,
                label: (
                  <span className="capitalize">
                    {s} <span className="ml-1 text-slate-400">{count(s)}</span>
                  </span>
                ),
              }))}
            />
            <label className="ml-auto flex items-center gap-2 text-xs text-slate-600">
              Reviewer
              <input
                value={reviewer}
                onChange={(e) => setReviewer(e.target.value)}
                placeholder="your name"
                maxLength={128}
                className="w-40 rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm focus:border-emerald-500 focus:outline-none"
              />
            </label>
          </div>
          <div className="space-y-4">
            {visible.map((r) => (
              <RemediationCard key={r.id} rem={r} reviewer={reviewer} focused={r.id === focusId} onChanged={refresh} />
            ))}
            {!visible.length && (
              <Card>
                <EmptyState title={`No ${filter} remediation`} />
              </Card>
            )}
          </div>
        </>
      )}
    </div>
  );
}
