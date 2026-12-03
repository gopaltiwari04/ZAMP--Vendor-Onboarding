import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import type { FindingSeverity } from "@/lib/types";

export function StatusPill({ status }: { status: string }) {
  const map: Record<string, { bg: string; icon: React.ReactNode }> = {
    Approved: {
      bg: "bg-emerald-50 text-emerald-700 border-emerald-200",
      icon: <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />,
    },
    Pending: {
      bg: "bg-amber-50 text-amber-800 border-amber-200",
      icon: <Clock className="w-3.5 h-3.5 text-amber-600" />,
    },
    Rejected: {
      bg: "bg-rose-50 text-rose-700 border-rose-200",
      icon: <XCircle className="w-3.5 h-3.5 text-rose-600" />,
    },
    Failed: {
      bg: "bg-rose-50 text-rose-700 border-rose-200",
      icon: <XCircle className="w-3.5 h-3.5 text-rose-600" />,
    },
    Validating: {
      bg: "bg-indigo-50 text-indigo-700 border-indigo-200",
      icon: <Loader2 className="w-3.5 h-3.5 text-indigo-600 animate-spin" />,
    },
    Submitted: {
      bg: "bg-indigo-50 text-indigo-700 border-indigo-200",
      icon: <Loader2 className="w-3.5 h-3.5 text-indigo-600 animate-spin" />,
    },
    Resubmitted: {
      bg: "bg-indigo-50 text-indigo-700 border-indigo-200",
      icon: <Loader2 className="w-3.5 h-3.5 text-indigo-600 animate-spin" />,
    },
  };

  const style = map[status] ?? {
    bg: "bg-slate-100 text-slate-700 border-slate-200",
    icon: null,
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold border ${style.bg}`}
    >
      {style.icon}
      {status}
    </span>
  );
}

export function SeverityBadge({ severity }: { severity: FindingSeverity }) {
  const map: Record<FindingSeverity, { cls: string; label: string; icon: React.ReactNode }> = {
    PASS: {
      cls: "bg-emerald-50 text-emerald-700 border-emerald-200",
      label: "PASS",
      icon: <CheckCircle2 className="w-3 h-3" />,
    },
    WARN: {
      cls: "bg-amber-50 text-amber-700 border-amber-200",
      label: "WARN",
      icon: <AlertTriangle className="w-3 h-3" />,
    },
    PENDING_TRIGGER: {
      cls: "bg-amber-100 text-amber-900 border-amber-300",
      label: "PENDING",
      icon: <Clock className="w-3 h-3" />,
    },
    REJECT_TRIGGER: {
      cls: "bg-rose-100 text-rose-800 border-rose-300",
      label: "REJECT",
      icon: <ShieldAlert className="w-3 h-3" />,
    },
  };

  const s = map[severity];
  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-bold tracking-wide border ${s.cls}`}
    >
      {s.icon}
      {s.label}
    </span>
  );
}

export function JurisdictionBadge({ jurisdiction }: { jurisdiction: string }) {
  const colors: Record<string, string> = {
    IN: "bg-blue-50 text-blue-700 border-blue-200",
    US: "bg-slate-100 text-slate-700 border-slate-300",
    EU: "bg-violet-50 text-violet-700 border-violet-200",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-mono font-semibold border ${
        colors[jurisdiction] ?? "bg-slate-100 text-slate-600 border-slate-200"
      }`}
    >
      {jurisdiction}
    </span>
  );
}
