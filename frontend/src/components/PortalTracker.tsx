"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileWarning,
  Loader2,
  MailCheck,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { getPortalStreamUrl, portalFetchRunStatus } from "@/lib/api";
import type { PortalRunStatusOut } from "@/lib/types";

interface PortalTrackerProps {
  caseId: string;
  runId: string;
  streamToken: string;
  heading?: string;
  onStartNew?: () => void;
  startNewLabel?: string;
}

const STREAM_EVENTS = [
  "stage_started",
  "stage_completed",
  "gate_evaluated",
  "ai_extraction_completed",
  "ai_reasoning_completed",
  "decision_made",
  "email_drafted",
  "run_completed",
  "run_failed",
];

export function PortalTracker({
  caseId,
  runId,
  streamToken,
  heading = "Application Submitted",
  onStartNew,
  startNewLabel = "Submit Another Application",
}: PortalTrackerProps) {
  const [status, setStatus] = useState<PortalRunStatusOut | null>(null);
  const [events, setEvents] = useState<Array<{ stage: string; message: string }>>([]);
  const [pollError, setPollError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    let pollTimer: ReturnType<typeof setInterval> | null = null;

    const loadStatus = async () => {
      try {
        const res = await portalFetchRunStatus(runId, streamToken);
        if (!active) return;
        setStatus(res);
        setPollError(null);
        if (res.run_status === "completed" || res.run_status === "failed") {
          if (pollTimer) clearInterval(pollTimer);
        }
      } catch (err) {
        if (active) {
          setPollError(err instanceof Error ? err.message : "Unable to check status.");
        }
      }
    };

    loadStatus();
    pollTimer = setInterval(loadStatus, 1800);

    const es = new EventSource(getPortalStreamUrl(runId, streamToken));
    const handleEvent = (ev: MessageEvent) => {
      if (!active) return;
      try {
        const data = JSON.parse(ev.data);
        setEvents((prev) => {
          const msg = String(data.message || "");
          if (prev.some((p) => p.message === msg)) return prev;
          return [...prev, { stage: String(data.stage || "pipeline"), message: msg }];
        });
        if (data.event_type === "run_completed" || data.event_type === "run_failed") {
          loadStatus();
          es.close();
        }
      } catch {
        // ignore parse issues
      }
    };

    for (const evName of STREAM_EVENTS) {
      es.addEventListener(evName, handleEvent as EventListener);
    }

    return () => {
      active = false;
      if (pollTimer) clearInterval(pollTimer);
      es.close();
    };
  }, [runId, streamToken]);

  const isTerminal = status?.run_status === "completed" || status?.run_status === "failed";
  const decision = status?.final_decision || status?.status;

  return (
    <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-6 sm:p-8 space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-5">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Tracking Reference
          </div>
          <h2 className="text-xl font-bold text-slate-900 mt-0.5">{heading}</h2>
          <div className="mt-1 inline-flex items-center gap-2 rounded-md bg-slate-100 px-2.5 py-1 text-xs font-mono text-slate-700">
            Case ID: {caseId}
          </div>
        </div>

        {!isTerminal ? (
          <span className="inline-flex items-center gap-2 rounded-full bg-blue-50 border border-blue-200 px-3 py-1 text-xs font-semibold text-blue-700">
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
            Automated Verification In Progress
          </span>
        ) : decision === "Approved" ? (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 border border-emerald-200 px-3 py-1 text-xs font-semibold text-emerald-700">
            <CheckCircle2 className="w-4 h-4" />
            Approved
          </span>
        ) : decision === "Pending" ? (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 border border-amber-200 px-3 py-1 text-xs font-semibold text-amber-800">
            <Clock className="w-4 h-4" />
            Action Required
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-rose-50 border border-rose-200 px-3 py-1 text-xs font-semibold text-rose-700">
            <ShieldAlert className="w-4 h-4" />
            Compliance Decision Issued
          </span>
        )}
      </div>

      {pollError && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
          Status sync notice: {pollError}
        </div>
      )}

      {/* Live Progress Events while running */}
      {!isTerminal && (
        <div className="space-y-3">
          <div className="text-xs font-semibold text-slate-700">
            Live Verification Updates
          </div>
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-2 max-h-60 overflow-y-auto">
            {events.length === 0 ? (
              <div className="flex items-center gap-2 text-xs text-slate-500">
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                Ingesting encrypted files and verifying tax/bank compliance...
              </div>
            ) : (
              events.map((ev, idx) => (
                <div key={idx} className="flex items-start gap-2 text-xs text-slate-700">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                  <span>{ev.message}</span>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* Terminal Outcome Views (Vendor-safe!) */}
      {isTerminal && status?.run_status === "failed" && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-5 space-y-2">
          <div className="flex items-center gap-2 text-sm font-semibold text-rose-900">
            <AlertCircle className="w-4 h-4" />
            Verification Encountered a Temporary Error
          </div>
          <p className="text-xs text-rose-800">
            {status.error_message ||
              "We could not complete automated processing at this moment. Please try submitting again."}
          </p>
        </div>
      )}

      {isTerminal && decision === "Approved" && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-5 space-y-3">
          <div className="flex items-center gap-2 text-base font-bold text-emerald-900">
            <ShieldCheck className="w-5 h-5 text-emerald-600" />
            Your Organization Is Approved for Onboarding
          </div>
          {status?.vendor_code && (
            <div className="inline-block rounded-lg bg-white border border-emerald-200 px-3 py-1.5 text-xs font-semibold text-emerald-900">
              Assigned Vendor Code:{" "}
              <span className="font-mono text-emerald-700">{status.vendor_code}</span>
            </div>
          )}
          <div className="text-xs text-slate-700 whitespace-pre-line leading-relaxed bg-white/80 rounded-lg border border-emerald-100 p-3.5">
            {status?.vendor_message ||
              "A confirmation email with your onboarding details has been sent to your primary contact."}
          </div>
        </div>
      )}

      {isTerminal && decision === "Pending" && (
        <div className="space-y-4">
          <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-5 space-y-3">
            <div className="flex items-center gap-2 text-base font-bold text-amber-900">
              <FileWarning className="w-5 h-5 text-amber-600" />
              Additional Information or Document Fixes Needed
            </div>
            <p className="text-xs text-amber-900">
              Please review the items flagged below and upload corrected documentation using your secure resubmission link.
            </p>
            {status?.pending_action_items && status.pending_action_items.length > 0 && (
              <ul className="space-y-1.5 pt-1">
                {status.pending_action_items.map((item, idx) => (
                  <li
                    key={idx}
                    className="rounded-lg bg-white border border-amber-200 px-3 py-2 text-xs text-slate-800"
                  >
                    <span className="font-semibold text-amber-900">{item.code}:</span>{" "}
                    {item.summary}
                  </li>
                ))}
              </ul>
            )}
          </div>

          {status?.resubmit_token && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4">
              <div className="flex items-center gap-2 text-xs text-slate-700">
                <MailCheck className="w-4 h-4 text-slate-600 shrink-0" />
                <span>
                  A single-use resubmission link was also dispatched to your contact email.
                </span>
              </div>
              <Link
                href={`/portal/resubmit/${encodeURIComponent(status.resubmit_token)}`}
                className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
              >
                Fix & Resubmit Now
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            </div>
          )}
        </div>
      )}

      {isTerminal && decision === "Rejected" && (
        <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-5 space-y-3">
          <div className="flex items-center gap-2 text-base font-bold text-rose-900">
            <ShieldAlert className="w-5 h-5 text-rose-600" />
            Onboarding Application Not Approved
          </div>
          <div className="text-xs text-slate-700 whitespace-pre-line leading-relaxed bg-white rounded-lg border border-rose-200 p-4">
            {status?.vendor_message ||
              "Based on our automated compliance policy checks, we are unable to complete vendor onboarding at this time. For questions, please contact procurement compliance referencing your tracking ID."}
          </div>
        </div>
      )}

      {isTerminal && onStartNew && (
        <div className="pt-2 border-t border-slate-100 flex justify-end">
          <button
            type="button"
            onClick={onStartNew}
            className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            {startNewLabel}
          </button>
        </div>
      )}
    </div>
  );
}
