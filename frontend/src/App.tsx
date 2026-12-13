import { useCallback, useEffect, useMemo, useState } from "react";
import {
  BarChart3,
  BookOpen,
  CheckCircle2,
  Database,
  History as HistoryIcon,
  LayoutDashboard,
  Play,
  SearchCheck,
  ShieldCheck,
  Wrench,
  XCircle,
  Info,
} from "lucide-react";
import { api } from "./lib/api";
import { AppContext, type ToastKind } from "./lib/appContext";
import { useApi, useHashRoute } from "./lib/hooks";
import { Badge, Button, cn, ErrorBanner } from "./components/ui";
import OverviewPage from "./pages/Overview";
import DataSourcesPage from "./pages/DataSources";
import CostAnalyticsPage from "./pages/CostAnalytics";
import FindingsPage from "./pages/Findings";
import RemediationPage from "./pages/Remediation";
import HistoryPage from "./pages/History";
import RulesPage from "./pages/Rules";

const NAV = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "data", label: "Data Sources", icon: Database },
  { id: "costs", label: "Cost Analytics", icon: BarChart3 },
  { id: "findings", label: "Findings", icon: SearchCheck },
  { id: "remediation", label: "Remediation", icon: Wrench },
  { id: "history", label: "History", icon: HistoryIcon },
  { id: "rules", label: "Rules Engine", icon: BookOpen },
] as const;

interface Toast {
  id: number;
  message: string;
  kind: ToastKind;
}

export default function App() {
  const [page, param, navigate] = useHashRoute();
  const [version, setVersion] = useState(0);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [analysisRunning, setAnalysisRunning] = useState(false);
  const overview = useApi(() => api.overview(), [version]);
  // Findings lists remount on navigation and refetch. Refresh the shared overview at the same time
  // so KPIs cannot lag behind a newer analysis.
  useEffect(() => {
    void overview.reload();
  }, [page, overview.reload]);

  const refresh = useCallback(() => setVersion((v) => v + 1), []);
  const toast = useCallback((message: string, kind: ToastKind = "success") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, message, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 5000);
  }, []);

  const runAnalysis = useCallback(
    async (thresholds: Record<string, Record<string, number>> = {}) => {
      setAnalysisRunning(true);
      try {
        const run = await api.runAnalysis(thresholds);
        const s = run.summary;
        toast(
          `Analysis #${run.id} complete: ${s.findings_total ?? 0} findings, $${(s.potential_monthly_savings ?? 0).toFixed(2)}/month potential savings.`,
        );
        refresh();
        return true;
      } catch (err) {
        toast(err instanceof Error ? err.message : "Analysis failed", "error");
        return false;
      } finally {
        setAnalysisRunning(false);
      }
    },
    [refresh, toast],
  );

  const ctx = useMemo(
    () => ({ version, refresh, toast, navigate, runAnalysis, analysisRunning }),
    [version, refresh, toast, navigate, runAnalysis, analysisRunning],
  );

  const status = overview.data?.analysis_status;
  const current = NAV.find((n) => n.id === page) ?? NAV[0];

  return (
    <AppContext.Provider value={ctx}>
      <div className="flex h-full">
        <aside className="hidden w-60 flex-none flex-col bg-slate-950 text-slate-300 md:flex">
          <div className="flex items-center gap-2.5 px-5 py-5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-500 text-white">
              <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth={2.5}>
                <path d="M4 16l5-5 4 4 7-8" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </div>
            <div>
              <p className="text-sm font-semibold text-white">CosOpt</p>
              <p className="text-[11px] text-slate-500">Cost Optimizer</p>
            </div>
          </div>
          <nav className="flex-1 space-y-0.5 px-3">
            {NAV.map((item) => {
              const Icon = item.icon;
              const active = item.id === current.id;
              const count =
                item.id === "findings" ? overview.data?.findings_total : item.id === "remediation" ? overview.data?.remediation_status?.pending : undefined;
              return (
                <button
                  key={item.id}
                  onClick={() => navigate(item.id)}
                  className={cn(
                    "flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm transition",
                    active ? "bg-slate-800 text-white" : "hover:bg-slate-900 hover:text-white",
                  )}
                >
                  <Icon className="h-4 w-4" />
                  <span className="flex-1 text-left">{item.label}</span>
                  {!!count && <span className="rounded-full bg-slate-700 px-1.5 text-[11px] text-slate-200">{count}</span>}
                </button>
              );
            })}
          </nav>
          <div className="m-3 space-y-2 rounded-lg border border-slate-800 p-3 text-[11px] leading-relaxed text-slate-400">
            <p className="flex items-center gap-1.5 font-medium text-emerald-400">
              <ShieldCheck className="h-3.5 w-3.5" /> Simulation mode
            </p>
            <p>No AWS connection. No credentials. Commands are generated for review and never executed.</p>
            <p className="text-slate-500">Deterministic rules engine · no LLM</p>
          </div>
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="flex flex-wrap items-center gap-3 border-b border-slate-200 bg-white px-6 py-3">
            <select
              className="rounded-lg border border-slate-300 px-2 py-1.5 text-sm md:hidden"
              value={current.id}
              onChange={(e) => navigate(e.target.value)}
            >
              {NAV.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.label}
                </option>
              ))}
            </select>
            <h1 className="hidden text-lg font-semibold text-slate-900 md:block">{current.label}</h1>
            {overview.data?.is_sample_data && <Badge tone="violet">Sample data (synthetic)</Badge>}
            <div className="ml-auto flex items-center gap-3">
              {status && (
                <span className="hidden items-center gap-1.5 text-xs text-slate-500 sm:flex">
                  <span
                    className={cn(
                      "h-2 w-2 rounded-full",
                      status === "completed" ? "bg-emerald-500" : status === "stale" ? "bg-amber-500" : "bg-slate-300",
                    )}
                  />
                  {status === "completed" ? "Analysis up to date" : status === "stale" ? "Data changed since last analysis" : "Analysis not run"}
                </span>
              )}
              <Button variant="primary" onClick={() => void runAnalysis()} loading={analysisRunning}>
                {!analysisRunning && <Play className="h-4 w-4" />}
                Run analysis
              </Button>
            </div>
          </header>
          <main className="scrollbar-thin flex-1 overflow-x-hidden overflow-y-auto">
            <div className="mx-auto min-w-0 max-w-7xl p-6">
              {current.id === "overview" &&
                (overview.error && !overview.data ? (
                  <ErrorBanner message={overview.error} onRetry={overview.reload} />
                ) : (
                  <OverviewPage overview={overview.data} loading={overview.loading} />
                ))}
              {current.id === "data" && <DataSourcesPage />}
              {current.id === "costs" && <CostAnalyticsPage />}
              {current.id === "findings" && <FindingsPage focusId={param ? Number(param) : null} />}
              {current.id === "remediation" && <RemediationPage focusId={param ? Number(param) : null} />}
              {current.id === "history" && <HistoryPage />}
              {current.id === "rules" && <RulesPage />}
            </div>
          </main>
        </div>
      </div>

      <div className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-96 max-w-[calc(100%-2rem)] flex-col gap-2">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={cn(
              "pointer-events-auto flex items-start gap-2.5 rounded-lg border bg-white p-3.5 text-sm shadow-lg",
              t.kind === "error" ? "border-red-200" : t.kind === "info" ? "border-sky-200" : "border-emerald-200",
            )}
          >
            {t.kind === "error" ? (
              <XCircle className="h-4 w-4 flex-none text-red-600" />
            ) : t.kind === "info" ? (
              <Info className="h-4 w-4 flex-none text-sky-600" />
            ) : (
              <CheckCircle2 className="h-4 w-4 flex-none text-emerald-600" />
            )}
            <span className="text-slate-700">{t.message}</span>
          </div>
        ))}
      </div>
    </AppContext.Provider>
  );
}
