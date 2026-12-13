import { createContext, useContext } from "react";

export type ToastKind = "success" | "error" | "info";

export interface AppContextValue {
  /** Incremented whenever data changes (upload, analysis, review) so pages refetch. */
  version: number;
  refresh: () => void;
  toast: (message: string, kind?: ToastKind) => void;
  navigate: (page: string, param?: string | number | null) => void;
  runAnalysis: (thresholds?: Record<string, Record<string, number>>) => Promise<boolean>;
  analysisRunning: boolean;
}

export const AppContext = createContext<AppContextValue | null>(null);

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp must be used inside AppContext");
  return ctx;
}
