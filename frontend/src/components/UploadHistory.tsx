import { Fragment, useState } from "react";
import { ChevronDown, ChevronRight, Trash2 } from "lucide-react";
import type { Upload } from "../lib/api";
import { dateTime } from "../lib/format";
import { Badge, Button, cn, EmptyState } from "./ui";

export function UploadStatusBadge({ status }: { status: Upload["status"] }) {
  if (status === "processed") return <Badge tone="emerald">Processed</Badge>;
  if (status === "processed_with_errors") return <Badge tone="amber">Processed with errors</Badge>;
  return <Badge tone="red">Failed</Badge>;
}

export function UploadDetails({ upload }: { upload: Upload }) {
  return (
    <div className="grid gap-4 text-xs md:grid-cols-3">
      <div>
        <p className="mb-1 font-semibold text-slate-700">Validation errors ({upload.errors.length})</p>
        {upload.errors.length ? (
          <ul className="scrollbar-thin max-h-48 space-y-1 overflow-y-auto text-red-700">
            {upload.errors.map((e, i) => (
              <li key={i}>• {e}</li>
            ))}
          </ul>
        ) : (
          <p className="text-slate-500">None</p>
        )}
      </div>
      <div>
        <p className="mb-1 font-semibold text-slate-700">Warnings ({upload.warnings.length})</p>
        {upload.warnings.length ? (
          <ul className="space-y-1 text-amber-800">
            {upload.warnings.map((w, i) => (
              <li key={i}>• {w}</li>
            ))}
          </ul>
        ) : (
          <p className="text-slate-500">None</p>
        )}
      </div>
      <div>
        <p className="mb-1 font-semibold text-slate-700">Column mapping (canonical ← file)</p>
        {Object.keys(upload.column_mapping).length ? (
          <ul className="space-y-0.5 font-mono text-[11px] text-slate-600">
            {Object.entries(upload.column_mapping).map(([k, v]) => (
              <li key={k}>
                <span className="text-slate-900">{k}</span> ← {v}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-slate-500">—</p>
        )}
      </div>
    </div>
  );
}

export default function UploadHistory({ uploads, onDelete }: { uploads: Upload[]; onDelete?: (u: Upload) => void }) {
  const [open, setOpen] = useState<number | null>(null);
  if (!uploads.length) {
    return <EmptyState title="No uploads yet" description="Uploaded files and their validation results appear here." />;
  }
  return (
    <div className="-mx-5 -my-5 overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
          <tr>
            <th className="w-8 px-3 py-2.5" />
            <th className="px-3 py-2.5">File</th>
            <th className="px-3 py-2.5">Dataset</th>
            <th className="px-3 py-2.5">Format</th>
            <th className="px-3 py-2.5">Uploaded</th>
            <th className="px-3 py-2.5">Status</th>
            <th className="px-3 py-2.5 text-right">Rows (ok / rejected)</th>
            {onDelete && <th className="px-3 py-2.5" />}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {uploads.map((u) => (
            <Fragment key={u.id}>
              <tr className={cn("cursor-pointer hover:bg-slate-50", open === u.id && "bg-slate-50")} onClick={() => setOpen(open === u.id ? null : u.id)}>
                <td className="px-3 py-2.5 text-slate-400">
                  {open === u.id ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                </td>
                <td className="max-w-xs truncate px-3 py-2.5 font-medium text-slate-900" title={u.filename}>
                  {u.filename} {u.is_sample && <Badge tone="violet" className="ml-1">Sample</Badge>}
                </td>
                <td className="px-3 py-2.5 capitalize">{u.dataset_type}</td>
                <td className="px-3 py-2.5 text-xs text-slate-600">
                  {u.file_format.toUpperCase()}
                  {u.detected_layout && u.detected_layout !== u.file_format && <span className="block text-slate-400">{u.detected_layout}</span>}
                </td>
                <td className="whitespace-nowrap px-3 py-2.5 text-slate-600">{dateTime(u.uploaded_at)}</td>
                <td className="px-3 py-2.5">
                  <UploadStatusBadge status={u.status} />
                </td>
                <td className="px-3 py-2.5 text-right tabular-nums">
                  {u.accepted_rows} / <span className={u.rejected_rows ? "text-red-600" : ""}>{u.rejected_rows}</span>
                </td>
                {onDelete && (
                  <td className="px-3 py-2.5 text-right" onClick={(e) => e.stopPropagation()}>
                    <Button variant="ghost" onClick={() => onDelete(u)} title="Delete upload">
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </td>
                )}
              </tr>
              {open === u.id && (
                <tr className="bg-slate-50">
                  <td />
                  <td colSpan={onDelete ? 7 : 6} className="px-3 pb-4 pt-1">
                    <UploadDetails upload={u} />
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}
