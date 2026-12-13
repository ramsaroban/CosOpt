import { useRef, useState, type DragEvent } from "react";
import { Activity, FileSpreadsheet, FlaskConical, Receipt, Server, Trash2, UploadCloud } from "lucide-react";
import { api, type DatasetType, type Upload } from "../lib/api";
import { useApp } from "../lib/appContext";
import { useApi } from "../lib/hooks";
import { Button, Card, cn, ConfirmDialog, ErrorBanner, Spinner } from "../components/ui";
import UploadHistory, { UploadDetails, UploadStatusBadge } from "../components/UploadHistory";

const DATASETS: { type: DatasetType; title: string; icon: typeof Receipt; description: string; columns: string; formats: string }[] = [
  {
    type: "billing",
    title: "Billing export",
    icon: Receipt,
    description: "AWS Cost & Usage Report (legacy or CUR 2.0), Cost Explorer JSON, or any CSV/JSON with cost columns.",
    columns: "Required: cost, service, billing period or usage date. Optional: account, region, resource ID, usage type, quantity, currency.",
    formats: "CSV · JSON · get-cost-and-usage output",
  },
  {
    type: "inventory",
    title: "Resource inventory",
    icon: Server,
    description: "EC2 instances and EBS volumes with state, attachment and configuration metadata.",
    columns: "Required: resource ID, region/AZ. Optional: type, state, attachment, instance/volume type, size, tags, snapshot info.",
    formats: "CSV · JSON · describe-instances / describe-volumes output",
  },
  {
    type: "utilization",
    title: "Utilization metrics",
    icon: Activity,
    description: "CloudWatch-style datapoints per instance (e.g. daily averages).",
    columns: "Required: resource ID, timestamp, CPU or memory %. Optional: CPU max, memory max, network, disk, period hours.",
    formats: "CSV · JSON",
  },
];

function UploadCard({ spec, onUploaded }: { spec: (typeof DATASETS)[number]; onUploaded: () => void }) {
  const { toast } = useApp();
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Upload | null>(null);
  const Icon = spec.icon;

  const send = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setResult(null);
    try {
      const upload = await api.upload(spec.type, file);
      setResult(upload);
      if (upload.status === "failed") toast(`${file.name}: validation failed. See details below.`, "error");
      else if (upload.status === "processed_with_errors")
        toast(`${file.name}: ${upload.accepted_rows} rows imported, ${upload.rejected_rows} rejected.`, "info");
      else toast(`${file.name}: ${upload.accepted_rows} rows imported.`);
      onUploaded();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Upload failed", "error");
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    void send(e.dataTransfer.files[0]);
  };

  return (
    <Card className="flex flex-col">
      <div className="flex items-start gap-3">
        <div className="rounded-lg bg-emerald-50 p-2 text-emerald-700">
          <Icon className="h-5 w-5" />
        </div>
        <div>
          <h3 className="text-sm font-semibold text-slate-900">{spec.title}</h3>
          <p className="mt-0.5 text-xs text-slate-500">{spec.description}</p>
        </div>
      </div>
      <p className="mt-3 text-xs leading-relaxed text-slate-600">{spec.columns}</p>
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        onClick={() => !busy && input.current?.click()}
        className={cn(
          "mt-4 flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed px-4 py-6 text-center transition",
          dragging ? "border-emerald-500 bg-emerald-50" : "border-slate-200 hover:border-emerald-400 hover:bg-slate-50",
        )}
      >
        {busy ? (
          <Spinner label="Validating…" />
        ) : (
          <>
            <UploadCloud className="h-6 w-6 text-slate-400" />
            <p className="mt-2 text-sm font-medium text-slate-700">Drop a file or click to browse</p>
            <p className="text-xs text-slate-500">{spec.formats} · max 10 MB</p>
          </>
        )}
        <input ref={input} type="file" accept=".csv,.json" className="hidden" onChange={(e) => void send(e.target.files?.[0])} />
      </div>
      {result && (
        <div className="mt-4 rounded-lg border border-slate-200 p-3">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="flex min-w-0 items-center gap-1.5 truncate text-xs font-medium text-slate-700">
              <FileSpreadsheet className="h-3.5 w-3.5 flex-none" /> {result.filename}
            </span>
            <UploadStatusBadge status={result.status} />
          </div>
          <p className="mb-2 text-xs text-slate-600">
            {result.accepted_rows} of {result.total_rows} rows accepted
          </p>
          <UploadDetails upload={result} />
        </div>
      )}
    </Card>
  );
}

export default function DataSourcesPage() {
  const { version, refresh, toast, runAnalysis, analysisRunning } = useApp();
  const uploads = useApi(() => api.uploads(), [version]);
  const [confirm, setConfirm] = useState<"demo" | "reset" | null>(null);
  const [toDelete, setToDelete] = useState<Upload | null>(null);
  const [busy, setBusy] = useState(false);

  const act = async (fn: () => Promise<{ message: string }>) => {
    setBusy(true);
    try {
      const res = await fn();
      toast(res.message);
      refresh();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Request failed", "error");
    } finally {
      setBusy(false);
      setConfirm(null);
      setToDelete(null);
    }
  };

  const valid = (uploads.data ?? []).filter((u) => u.status !== "failed");

  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-3">
        {DATASETS.map((spec) => (
          <UploadCard key={spec.type} spec={spec} onUploaded={refresh} />
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-4 rounded-xl border border-violet-200 bg-violet-50/60 p-5">
        <div className="rounded-lg bg-violet-100 p-2 text-violet-700">
          <FlaskConical className="h-5 w-5" />
        </div>
        <div className="min-w-0 flex-1">
          <h3 className="text-sm font-semibold text-slate-900">Synthetic sample dataset</h3>
          <p className="text-xs text-slate-600">
            Fictional AWS account (123456789012) with 3 months of CUR billing, EC2 and EBS inventory, and 14 days of utilization.
            It covers idle, unattached, protected, rightsizing, high-cost and insufficient-data scenarios.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="primary" onClick={() => setConfirm("demo")}>
            Load & analyse sample data
          </Button>
          <Button variant="danger" onClick={() => setConfirm("reset")} disabled={!uploads.data?.length}>
            <Trash2 className="h-4 w-4" /> Reset all data
          </Button>
        </div>
      </div>

      <Card
        title="Upload history"
        subtitle="Click a row to view validation errors, warnings and the detected column mapping."
        action={
          valid.length > 0 && (
            <Button variant="primary" onClick={() => void runAnalysis()} loading={analysisRunning}>
              Analyse {valid.length} dataset{valid.length > 1 ? "s" : ""}
            </Button>
          )
        }
      >
        {uploads.error ? (
          <ErrorBanner message={uploads.error} onRetry={uploads.reload} />
        ) : uploads.loading && !uploads.data ? (
          <Spinner />
        ) : (
          <UploadHistory uploads={uploads.data ?? []} onDelete={setToDelete} />
        )}
      </Card>

      <ConfirmDialog
        open={confirm === "demo"}
        title="Load synthetic sample data?"
        body="This replaces all current uploads, analysis runs and remediation decisions with the bundled sample dataset, then runs the analysis."
        confirmLabel="Load sample data"
        loading={busy}
        onConfirm={() => void act(api.loadDemo)}
        onCancel={() => setConfirm(null)}
      />
      <ConfirmDialog
        open={confirm === "reset"}
        danger
        title="Delete all data?"
        body="All uploads, records, analysis runs, findings and remediation decisions will be permanently deleted from the local database."
        confirmLabel="Delete everything"
        loading={busy}
        onConfirm={() => void act(api.reset)}
        onCancel={() => setConfirm(null)}
      />
      <ConfirmDialog
        open={toDelete !== null}
        danger
        title="Delete upload?"
        body={<>Remove <b>{toDelete?.filename}</b> and its records? Re-run the analysis afterwards.</>}
        confirmLabel="Delete upload"
        loading={busy}
        onConfirm={() => toDelete && void act(() => api.deleteUpload(toDelete.id))}
        onCancel={() => setToDelete(null)}
      />
    </div>
  );
}
