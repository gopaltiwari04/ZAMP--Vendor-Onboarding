"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  Radio,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import type { AuditEventOut, GateFinding, ValidationRunOut } from "@/lib/types";

interface PipelineStepperProps {
  run: ValidationRunOut | null;
  events: AuditEventOut[];
  streamMode: "sse" | "polling" | "done" | "error";
}

const STAGES = [
  { key: "intake", label: "1. Intake & Triage", subtitle: "Hash & Schema" },
  { key: "extraction", label: "2. Multimodal AI", subtitle: "Classify & Extract" },
  { key: "deterministic_gates", label: "3. Rule Gates", subtitle: "G1–G6 Policy" },
  { key: "ai_reasoning", label: "4. AI Forensics", subtitle: "Name & Coherence" },
  { key: "decision", label: "5. Decision Engine", subtitle: "Strict Precedence" },
  { key: "outbound_comms", label: "6. Outbound Comms", subtitle: "Email & Alerts" },
] as const;

type StageVisualStatus = "queued" | "running" | "passed" | "warn" | "pending" | "rejected" | "failed";

function formatDurationMs(ms: number | null): string {
  if (ms === null || ms < 0) return "";
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

export function PipelineStepper({ run, events, streamMode }: PipelineStepperProps) {
  const findings: GateFinding[] = run?.deterministic_findings_json ?? [];
  const runEvents = run ? events.filter((e) => e.run_id === run.run_id) : events;

  const eventsByStage: Record<string, AuditEventOut[]> = {};
  for (const ev of runEvents) {
    if (!eventsByStage[ev.stage]) eventsByStage[ev.stage] = [];
    eventsByStage[ev.stage].push(ev);
  }

  const getStageStatus = (idx: number, stageKey: string): StageVisualStatus => {
    const stageEvs = eventsByStage[stageKey] ?? [];
    const hasFailed = runEvents.some((e) => e.event_type === "run_failed" && e.stage === stageKey);
    if (hasFailed) return "failed";

    const laterStarted = STAGES.slice(idx + 1).some(
      (s) => (eventsByStage[s.key]?.length ?? 0) > 0
    );
    const isCompleted = run?.status === "completed";
    const isFailed = run?.status === "failed" || runEvents.some((e) => e.event_type === "run_failed");

    if (stageEvs.length === 0) {
      return isCompleted ? "passed" : "queued";
    }

    if (isFailed && !laterStarted) {
      return "failed";
    }

    if (!laterStarted && !isCompleted && !isFailed && run?.status === "running") {
      return "running";
    }

    if (stageKey === "deterministic_gates") {
      if (findings.some((f) => f.gate_id.startsWith("G") && f.severity === "REJECT_TRIGGER"))
        return "rejected";
      if (findings.some((f) => f.gate_id.startsWith("G") && f.severity === "PENDING_TRIGGER"))
        return "pending";
      if (findings.some((f) => f.gate_id.startsWith("G") && f.severity === "WARN"))
        return "warn";
    }

    if (stageKey === "ai_reasoning") {
      if (findings.some((f) => f.gate_id.startsWith("AI-") && f.severity === "REJECT_TRIGGER"))
        return "rejected";
      if (findings.some((f) => f.gate_id.startsWith("AI-") && f.severity === "PENDING_TRIGGER"))
        return "pending";
    }

    if (stageKey === "decision" && run?.final_decision) {
      if (run.final_decision === "Rejected") return "rejected";
      if (run.final_decision === "Pending") return "pending";
    }

    return "passed";
  };

  const getStageMs = (idx: number, stageKey: string): number | null => {
    const stageEvs = eventsByStage[stageKey] ?? [];
    if (stageEvs.length === 0) return null;
    const startTs = new Date(stageEvs[0].timestamp).getTime();
    let endTs = new Date(stageEvs[stageEvs.length - 1].timestamp).getTime();
    for (let j = idx + 1; j < STAGES.length; j++) {
      const nextEvs = eventsByStage[STAGES[j].key];
      if (nextEvs && nextEvs.length > 0) {
        endTs = Math.max(endTs, new Date(nextEvs[0].timestamp).getTime());
        break;
      }
    }
    return Math.max(0, endTs - startTs);
  };

  const latestEvents = runEvents.slice(-5).reverse();

  return (
    <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
        <div>
          <h2 className="text-sm font-bold text-slate-900 uppercase tracking-wider">
            Live 6-Stage Verification Pipeline
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Run ID: <span className="font-mono text-slate-700">{run?.run_id ?? "—"}</span>
          </p>
        </div>

        <div className="flex items-center gap-2">
          {streamMode === "sse" && run?.status === "running" && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
              <Radio className="w-3.5 h-3.5 animate-pulse" />
              Streaming SSE Live
            </span>
          )}
          {streamMode === "polling" && run?.status === "running" && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-50 text-amber-700 border border-amber-200">
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              Polling Fallback Active
            </span>
          )}
          {run?.status === "completed" && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-slate-100 text-slate-700 border border-slate-200">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
              Pipeline Complete
            </span>
          )}
          {run?.status === "failed" && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-rose-50 text-rose-700 border border-rose-200">
              <XCircle className="w-3.5 h-3.5 text-rose-600" />
              Pipeline Failed
            </span>
          )}
        </div>
      </div>

      {/* 6-Stage Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
        {STAGES.map((stage, idx) => {
          const st = getStageStatus(idx, stage.key);
          const ms = getStageMs(idx, stage.key);
          const styles: Record<StageVisualStatus, { card: string; icon: React.ReactNode; badge: string }> = {
            queued: {
              card: "bg-slate-50 border-slate-200 text-slate-500",
              icon: <Clock className="w-4 h-4 text-slate-400" />,
              badge: "Queued",
            },
            running: {
              card: "bg-indigo-50/70 border-indigo-300 text-indigo-900 ring-2 ring-indigo-500/20",
              icon: <Loader2 className="w-4 h-4 text-indigo-600 animate-spin" />,
              badge: "Running",
            },
            passed: {
              card: "bg-emerald-50/50 border-emerald-200 text-emerald-950",
              icon: <CheckCircle2 className="w-4 h-4 text-emerald-600" />,
              badge: "Passed",
            },
            warn: {
              card: "bg-amber-50/50 border-amber-200 text-amber-950",
              icon: <AlertTriangle className="w-4 h-4 text-amber-600" />,
              badge: "Warning",
            },
            pending: {
              card: "bg-amber-50 border-amber-300 text-amber-950",
              icon: <Clock className="w-4 h-4 text-amber-600" />,
              badge: "Action Needed",
            },
            rejected: {
              card: "bg-rose-50 border-rose-300 text-rose-950",
              icon: <ShieldAlert className="w-4 h-4 text-rose-600" />,
              badge: "Blocked",
            },
            failed: {
              card: "bg-rose-50 border-rose-300 text-rose-950",
              icon: <XCircle className="w-4 h-4 text-rose-600" />,
              badge: "Error",
            },
          };

          const cur = styles[st];
          return (
            <div
              key={stage.key}
              className={`rounded-lg border p-3 transition-all ${cur.card}`}
            >
              <div className="flex items-center justify-between mb-1.5">
                {cur.icon}
                <span className="text-[11px] font-mono opacity-80">
                  {ms !== null ? formatDurationMs(ms) : cur.badge}
                </span>
              </div>
              <div className="text-xs font-bold leading-snug">{stage.label}</div>
              <div className="text-[11px] opacity-75 mt-0.5">{stage.subtitle}</div>
            </div>
          );
        })}
      </div>

      {/* Live Execution Feed (Latest 5 Events) */}
      {latestEvents.length > 0 && (
        <div className="mt-4 pt-4 border-t border-slate-100">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-2">
            Recent Stage Events
          </div>
          <div className="space-y-1.5">
            {latestEvents.map((ev) => (
              <div
                key={ev.event_id}
                className="flex items-start justify-between gap-3 text-xs bg-slate-50 rounded-md px-3 py-1.5 border border-slate-100"
              >
                <div className="flex items-start gap-2 min-w-0">
                  <span className="font-mono text-[11px] text-slate-400 shrink-0">
                    #{ev.event_id}
                  </span>
                  <span className="font-mono text-[11px] px-1.5 py-0.5 rounded bg-white border border-slate-200 text-slate-600 shrink-0">
                    {ev.stage}
                  </span>
                  <span className="text-slate-700 truncate" title={ev.message}>
                    {ev.message}
                  </span>
                </div>
                <span className="font-mono text-[11px] text-slate-400 shrink-0">
                  {new Date(ev.timestamp).toLocaleTimeString()}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
