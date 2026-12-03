"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  CheckCircle2,
  Download,
  FileDiff,
  History,
  Loader2,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  UserCheck,
} from "lucide-react";
import {
  API_BASE_URL,
  downloadAuthorizedFile,
  fetchCaseDetail,
  getRunStreamUrl,
  revealCasePII,
  submitCaseReview,
} from "@/lib/api";
import type {
  AuditEventOut,
  CaseDetailOut,
  FindingSeverity,
  GateFinding,
  RevealedPIIOut,
  ReviewAction,
} from "@/lib/types";
import { CommsSplitView } from "@/components/CommsSplitView";
import { ExtractionInspector } from "@/components/ExtractionInspector";
import { PipelineStepper } from "@/components/PipelineStepper";
import { ResubmitDrawer } from "@/components/ResubmitDrawer";
import {
  JurisdictionBadge,
  SeverityBadge,
  StatusPill,
} from "@/components/StatusPill";

const SEVERITY_ORDER: Record<FindingSeverity, number> = {
  REJECT_TRIGGER: 0,
  PENDING_TRIGGER: 1,
  WARN: 2,
  PASS: 3,
};

type TabKey = "findings" | "extraction" | "comms" | "audit";

export default function CaseDetailPage() {
  const params = useParams<{ caseId: string }>();
  const caseId = params.caseId;

  const [detail, setDetail] = useState<CaseDetailOut | null>(null);
  const [liveEvents, setLiveEvents] = useState<AuditEventOut[]>([]);
  const [selectedVersionNum, setSelectedVersionNum] = useState<number | null>(null);
  const [activeTab, setActiveTab] = useState<TabKey>("findings");
  const [streamMode, setStreamMode] = useState<"sse" | "polling" | "done" | "error">("done");
  const [showResubmit, setShowResubmit] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [revealedPII, setRevealedPII] = useState<RevealedPIIOut | null>(null);
  const [revealingPii, setRevealingPii] = useState(false);
  const [reviewRationale, setReviewRationale] = useState("");
  const [submittingReview, setSubmittingReview] = useState<ReviewAction | null>(null);
  const [reviewFeedback, setReviewFeedback] = useState<string | null>(null);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [auditFilter, setAuditFilter] = useState<"all" | "human">("all");

  const eventSourceRef = useRef<EventSource | null>(null);

  const handleRevealPii = useCallback(async () => {
    setRevealingPii(true);
    try {
      const data = await revealCasePII(caseId);
      setRevealedPII(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reveal PII.");
    } finally {
      setRevealingPii(false);
    }
  }, [caseId]);

  const handleReviewSubmit = async (action: ReviewAction) => {
    if (!reviewRationale.trim()) {
      setReviewError("A rationale / compliance note is required for all manual actions.");
      return;
    }
    setSubmittingReview(action);
    setReviewError(null);
    setReviewFeedback(null);
    try {
      const res = await submitCaseReview(caseId, action, reviewRationale.trim());
      setReviewRationale("");
      setReviewFeedback(
        `Action recorded (${action.replace("_", " ")}). Current status: ${res.status}.`
      );
      await refreshDetail();
    } catch (err) {
      setReviewError(err instanceof Error ? err.message : "Compliance review failed.");
    } finally {
      setSubmittingReview(null);
    }
  };

  const refreshDetail = useCallback(async () => {
    try {
      const data = await fetchCaseDetail(caseId);
      setDetail(data);
      setError(null);
      setSelectedVersionNum((prev) =>
        prev === null ? data.current_version : prev
      );
      return data;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load case.");
      return null;
    } finally {
      setLoading(false);
    }
  }, [caseId]);

  useEffect(() => {
    refreshDetail();
  }, [refreshDetail]);

  const latestRun = detail?.runs[detail.runs.length - 1] ?? null;

  // Direct browser EventSource connection to FastAPI SSE stream with polling fallback
  useEffect(() => {
    if (!latestRun) return;
    if (latestRun.status !== "running") {
      setStreamMode("done");
      return;
    }

    let cancelled = false;
    let pollTimer: ReturnType<typeof setInterval> | null = null;
    const runId = latestRun.run_id;

    const startPollingFallback = () => {
      if (cancelled || pollTimer) return;
      setStreamMode("polling");
      pollTimer = setInterval(async () => {
        const updated = await refreshDetail();
        const r = updated?.runs.find((x) => x.run_id === runId);
        if (r && r.status !== "running") {
          setStreamMode("done");
          if (pollTimer) clearInterval(pollTimer);
        }
      }, 1500);
    };

    try {
      setStreamMode("sse");
      const es = new EventSource(getRunStreamUrl(runId, 0), {
        withCredentials: true,
      });
      eventSourceRef.current = es;

      const handleEvent = (ev: MessageEvent) => {
        if (cancelled) return;
        try {
          const parsed: AuditEventOut = JSON.parse(ev.data);
          setLiveEvents((prev) =>
            prev.some((x) => x.event_id === parsed.event_id)
              ? prev
              : [...prev, parsed]
          );
          if (
            parsed.event_type === "doc_extracted" ||
            parsed.event_type === "decision_made" ||
            parsed.event_type === "comms_drafted"
          ) {
            refreshDetail();
          }
          if (
            parsed.event_type === "run_completed" ||
            parsed.event_type === "run_failed"
          ) {
            setStreamMode("done");
            es.close();
            refreshDetail();
          }
        } catch {
          // ignore malformed event
        }
      };

      const eventTypes = [
        "state_changed",
        "stage_started",
        "doc_extracted",
        "gate_evaluated",
        "ai_reasoning_completed",
        "decision_made",
        "comms_drafted",
        "run_completed",
        "run_failed",
      ];
      for (const et of eventTypes) {
        es.addEventListener(et, handleEvent);
      }

      es.onerror = () => {
        es.close();
        if (!cancelled) {
          startPollingFallback();
        }
      };
    } catch {
      startPollingFallback();
    }

    return () => {
      cancelled = true;
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
      if (pollTimer) clearInterval(pollTimer);
    };
  }, [latestRun?.run_id, latestRun?.status, refreshDetail]);

  const activeVersion = useMemo(() => {
    if (!detail) return null;
    const vNum = selectedVersionNum ?? detail.current_version;
    return (
      detail.versions.find((v) => v.version_number === vNum) ??
      detail.versions[detail.versions.length - 1]
    );
  }, [detail, selectedVersionNum]);

  const activeRun = useMemo(() => {
    if (!detail || !activeVersion) return null;
    return (
      detail.runs.find((r) => r.version_id === activeVersion.version_id) ??
      detail.runs[detail.runs.length - 1]
    );
  }, [detail, activeVersion]);

  const mergedEvents = useMemo(() => {
    const persisted = detail?.audit_events ?? [];
    const byId = new Map<number, AuditEventOut>();
    for (const e of persisted) byId.set(e.event_id, e);
    for (const e of liveEvents) byId.set(e.event_id, e);
    return Array.from(byId.values()).sort((a, b) => a.event_id - b.event_id);
  }, [detail?.audit_events, liveEvents]);

  const sortedFindings: GateFinding[] = useMemo(() => {
    const raw = activeRun?.deterministic_findings_json ?? [];
    return [...raw].sort(
      (a, b) => (SEVERITY_ORDER[a.severity] ?? 9) - (SEVERITY_ORDER[b.severity] ?? 9)
    );
  }, [activeRun?.deterministic_findings_json]);

  if (loading && !detail) {
    return (
      <div className="p-12 text-center text-sm text-slate-500">
        Loading onboarding workspace for {caseId}...
      </div>
    );
  }

  if (error && !detail) {
    return (
      <div className="space-y-4">
        <Link href="/" className="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900">
          <ArrowLeft className="w-4 h-4" /> Back to Dashboard
        </Link>
        <div className="p-5 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">
          {error}
        </div>
      </div>
    );
  }

  if (!detail || !activeVersion) return null;

  const isPending = detail.status === "Pending";
  const displayStatus = activeRun?.status === "failed" ? "Failed" : detail.status;

  return (
    <div className="space-y-6">
      {/* Header Bar */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex items-center gap-2 text-xs text-slate-500">
            <Link href="/" className="inline-flex items-center gap-1 hover:text-slate-900 font-medium">
              <ArrowLeft className="w-3.5 h-3.5" /> Dashboard
            </Link>
            <span>/</span>
            <span className="font-mono text-slate-700">{detail.case_id}</span>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-xl font-bold text-slate-900">{detail.legal_name}</h1>
            <JurisdictionBadge jurisdiction={detail.declared_jurisdiction} />
            <StatusPill status={displayStatus} />
            {detail.review_source === "manual" ? (
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
                <UserCheck className="w-3.5 h-3.5" />
                Manual {detail.status}
                {detail.reviewed_by_email ? ` (${detail.reviewed_by_email})` : ""}
              </span>
            ) : detail.status === "Approved" ? (
              <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-slate-100 text-slate-700 border border-slate-200">
                Auto-Approved
              </span>
            ) : null}
            {detail.vendor_code && (
              <span className="px-2.5 py-0.5 rounded-full text-xs font-mono font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                {detail.vendor_code}
              </span>
            )}
          </div>

          <div className="text-xs text-slate-500 flex flex-wrap items-center gap-3">
            <span>Entity: <span className="font-mono text-slate-700">{detail.entity_type}</span></span>
            <span>•</span>
            <span>Contact: <span className="text-slate-700">{detail.contact_email}</span></span>
            <span>•</span>
            <span>Resubmissions: <span className="font-mono text-slate-700">{detail.resubmission_count}/3</span></span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {/* Version Selector Pills */}
          {detail.versions.length > 0 && (
            <div className="inline-flex items-center bg-slate-100 p-1 rounded-lg border border-slate-200">
              {detail.versions.map((v) => (
                <button
                  key={v.version_id}
                  type="button"
                  onClick={() => setSelectedVersionNum(v.version_number)}
                  className={`px-2.5 py-1 rounded-md text-xs font-mono font-semibold transition-colors ${
                    activeVersion.version_number === v.version_number
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-500 hover:text-slate-800"
                  }`}
                >
                  v{v.version_number}
                </button>
              ))}
            </div>
          )}

          <button
            type="button"
            onClick={() =>
              downloadAuthorizedFile(
                `${API_BASE_URL}/api/cases/${encodeURIComponent(detail.case_id)}/export`,
                `${detail.case_id}_audit.json`
              ).catch((err) =>
                setError(err instanceof Error ? err.message : "Export failed.")
              )
            }
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold bg-white border border-slate-200 hover:bg-slate-50 text-slate-700"
          >
            <Download className="w-3.5 h-3.5" />
            Export Audit JSON
          </button>

          <button
            type="button"
            onClick={() => refreshDetail()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold bg-white border border-slate-200 hover:bg-slate-50 text-slate-700"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>

          {isPending && (
            <button
              type="button"
              onClick={() => setShowResubmit(true)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-semibold bg-amber-600 hover:bg-amber-700 text-white shadow-sm"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Resubmit Fixes ({detail.resubmission_count}/3 used)
            </button>
          )}
        </div>
      </div>

      {/* Live 6-Stage Pipeline Stepper */}
      <PipelineStepper
        run={activeRun}
        events={mergedEvents}
        streamMode={
          activeRun?.run_id === latestRun?.run_id ? streamMode : "done"
        }
      />

      {activeRun?.error_message && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-900 flex items-start justify-between gap-4">
          <div>
            <div className="font-bold flex items-center gap-1.5">
              <ShieldAlert className="w-4 h-4 text-rose-600 shrink-0" />
              Pipeline Execution Halted
            </div>
            <p className="text-xs text-rose-800 mt-1 font-mono break-words">
              {activeRun.error_message}
            </p>
            <p className="text-xs text-rose-700 mt-1.5">
              Verify `GEMINI_API_KEY`, fallback model configuration, or retry with a fresh submission once upstream quota/service is available.
            </p>
          </div>
          <Link
            href="/submit"
            className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-white border border-rose-300 text-rose-700 hover:bg-rose-100 shrink-0"
          >
            New Submission
          </Link>
        </div>
      )}

      {/* Workspace Tabs */}
      <div className="border-b border-slate-200 flex flex-wrap gap-1">
        {[
          { key: "findings", label: `Decision & Findings (${sortedFindings.length})` },
          { key: "extraction", label: `Extraction Inspector (${activeVersion.documents.length} docs)` },
          { key: "comms", label: "Outbound Email & Risk Alerts" },
          { key: "audit", label: `Audit Timeline & Diff (${mergedEvents.length})` },
        ].map((tab) => (
          <button
            key={tab.key}
            type="button"
            onClick={() => setActiveTab(tab.key as TabKey)}
            className={`px-4 py-2.5 text-xs font-semibold border-b-2 transition-colors ${
              activeTab === tab.key
                ? "border-slate-900 text-slate-900"
                : "border-transparent text-slate-500 hover:text-slate-800"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab 1: Decision & Findings */}
      {activeTab === "findings" && (
        <div className="space-y-5">
          {/* AI Reasoning Summary & Tier Cards */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="lg:col-span-2 bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
              <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                <Sparkles className="w-4 h-4 text-indigo-600" />
                Executive Reasoning Summary
              </div>
              <p className="text-sm text-slate-800 leading-relaxed">
                {activeRun?.ai_summary ||
                  (activeRun?.status === "running"
                    ? "Running Gemini semantic & forensic cross-referencing..."
                    : "No summary recorded.")}
              </p>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-3">
              <div className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Entity Name &amp; Address Verdict
              </div>
              {activeRun?.ai_reasoning_json ? (
                <div className="space-y-2 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-semibold text-slate-900 bg-slate-100 px-2 py-1 rounded">
                      {activeRun.ai_reasoning_json.name_match_verdict}
                    </span>
                    <span className="font-mono text-slate-600">
                      {Math.round(activeRun.ai_reasoning_json.name_match_confidence * 100)}% conf
                    </span>
                  </div>
                  <p className="text-slate-600">
                    {activeRun.ai_reasoning_json.name_match_explanation}
                  </p>
                  <div className="pt-2 border-t border-slate-100 flex items-center gap-2">
                    {activeRun.ai_reasoning_json.address_consistent ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                    ) : (
                      <ShieldAlert className="w-4 h-4 text-amber-600 shrink-0" />
                    )}
                    <span className="text-slate-700">
                      {activeRun.ai_reasoning_json.address_explanation}
                    </span>
                  </div>
                </div>
              ) : (
                <div className="text-xs text-slate-400 italic">Awaiting Stage 4...</div>
              )}
            </div>
          </div>

          {/* Sorted Rule & Forensic Findings Table */}
          <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50/70">
              <h3 className="text-sm font-bold text-slate-900">
                Rule Gates (G1–G6) &amp; Forensic Findings
              </h3>
              <p className="text-xs text-slate-500">
                Ordered by policy precedence: Reject Triggers → Pending Triggers → Warnings → Passed Gates.
              </p>
            </div>
            <div className="divide-y divide-slate-100">
              {sortedFindings.length === 0 ? (
                <div className="p-6 text-xs text-slate-400 italic">
                  Waiting for deterministic gate results...
                </div>
              ) : (
                sortedFindings.map((f, idx) => (
                  <div
                    key={`${f.gate_id}-${f.code}-${idx}`}
                    className={`p-4 flex flex-wrap items-start justify-between gap-3 ${
                      f.severity === "REJECT_TRIGGER"
                        ? "bg-rose-50/40"
                        : f.severity === "PENDING_TRIGGER"
                        ? "bg-amber-50/30"
                        : ""
                    }`}
                  >
                    <div className="space-y-1 min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <SeverityBadge severity={f.severity} />
                        <span className="font-mono text-xs font-bold text-slate-700">
                          {f.gate_id}
                        </span>
                        <span className="text-xs font-semibold text-slate-900">
                          {f.gate_name}
                        </span>
                        <span className="font-mono text-[11px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">
                          {f.code}
                        </span>
                        {f.field && (
                          <span className="font-mono text-[11px] text-slate-400">
                            field: {f.field}
                          </span>
                        )}
                      </div>
                      <p className="text-sm text-slate-700">{f.summary}</p>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Compliance Review Actions (Human-in-the-Loop) */}
          <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                  <UserCheck className="w-4 h-4 text-indigo-600" />
                  Compliance Review &amp; Manual Override (HITL)
                </h3>
                <p className="text-xs text-slate-500">
                  Every override or note requires a written rationale and appends an immutable entry to the audit log.
                </p>
              </div>
              {detail.reviewed_at && (
                <span className="text-[11px] font-mono text-slate-500">
                  Last reviewed by {detail.reviewed_by_email} at{" "}
                  {new Date(detail.reviewed_at).toLocaleString()}
                </span>
              )}
            </div>

            {reviewFeedback && (
              <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs font-medium text-emerald-800">
                {reviewFeedback}
              </div>
            )}
            {reviewError && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs font-medium text-rose-800">
                {reviewError}
              </div>
            )}

            <textarea
              rows={2}
              value={reviewRationale}
              onChange={(e) => setReviewRationale(e.target.value)}
              placeholder="Enter compliance rationale, exception approval note, or clarification instructions (required)..."
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-slate-900 focus:outline-none focus:ring-2 focus:ring-slate-900/15"
            />

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={submittingReview !== null}
                onClick={() => handleReviewSubmit("manual_approve")}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 px-3.5 py-2 text-xs font-semibold text-white disabled:opacity-60"
              >
                {submittingReview === "manual_approve" && (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                )}
                Manual Approve
              </button>
              <button
                type="button"
                disabled={submittingReview !== null}
                onClick={() => handleReviewSubmit("request_clarification")}
                className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 px-3.5 py-2 text-xs font-semibold text-white disabled:opacity-60"
              >
                {submittingReview === "request_clarification" && (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                )}
                Request Clarification (Send Link)
              </button>
              <button
                type="button"
                disabled={submittingReview !== null}
                onClick={() => handleReviewSubmit("confirm_reject")}
                className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 px-3.5 py-2 text-xs font-semibold text-white disabled:opacity-60"
              >
                {submittingReview === "confirm_reject" && (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                )}
                Confirm Reject
              </button>
              <button
                type="button"
                disabled={submittingReview !== null}
                onClick={() => handleReviewSubmit("add_note")}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 px-3.5 py-2 text-xs font-semibold text-slate-700 disabled:opacity-60"
              >
                {submittingReview === "add_note" && (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                )}
                Add Internal Note
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Tab 2: Extraction Inspector */}
      {activeTab === "extraction" && (
        <ExtractionInspector
          caseId={detail.case_id}
          form={activeVersion.form_payload_json}
          documents={activeVersion.documents}
          piiMasked={detail.pii_masked ?? true}
          revealedPII={revealedPII}
          onRevealPii={handleRevealPii}
          revealingPii={revealingPii}
        />
      )}

      {/* Tab 3: Comms & Internal Alert Split View */}
      {activeTab === "comms" && (
        <CommsSplitView
          caseId={detail.case_id}
          decision={activeRun?.final_decision ?? null}
          vendorEmail={activeRun?.outbound_vendor_email_json ?? null}
          internalAlert={activeRun?.internal_alert_json ?? null}
          emailDeliveries={detail.email_deliveries ?? []}
          onEmailResent={refreshDetail}
        />
      )}

      {/* Tab 4: Audit Timeline & Version Diff */}
      {activeTab === "audit" && (
        <div className="space-y-5">
          {activeVersion.diff_from_previous_json && (
            <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5">
              <div className="flex items-center gap-2 text-sm font-bold text-slate-900 mb-3">
                <FileDiff className="w-4 h-4 text-indigo-600" />
                Resubmission Delta (v{activeVersion.version_number - 1} → v
                {activeVersion.version_number})
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                <div className="bg-slate-50 border border-slate-200 rounded-lg p-3.5">
                  <div className="font-bold text-slate-700 mb-2">Form Field Changes</div>
                  {Object.keys(activeVersion.diff_from_previous_json.field_changes ?? {})
                    .length === 0 ? (
                    <div className="text-slate-400 italic">No form fields modified</div>
                  ) : (
                    <div className="space-y-1.5">
                      {Object.entries(
                        activeVersion.diff_from_previous_json.field_changes ?? {}
                      ).map(([field, chg]) => (
                        <div key={field} className="font-mono">
                          <span className="font-semibold text-slate-800">{field}:</span>{" "}
                          <span className="text-rose-600 line-through">
                            {String(chg.from ?? "null")}
                          </span>{" "}
                          →{" "}
                          <span className="text-emerald-700 font-semibold">
                            {String(chg.to ?? "null")}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="bg-slate-50 border border-slate-200 rounded-lg p-3.5">
                  <div className="font-bold text-slate-700 mb-2">
                    Document SHA-256 Replacements
                  </div>
                  {Object.keys(activeVersion.diff_from_previous_json.document_changes ?? {})
                    .length === 0 ? (
                    <div className="text-slate-400 italic">No documents replaced</div>
                  ) : (
                    <div className="space-y-1.5">
                      {Object.entries(
                        activeVersion.diff_from_previous_json.document_changes ?? {}
                      ).map(([slot, chg]) => (
                        <div key={slot} className="font-mono">
                          <span className="font-semibold text-slate-800">{slot}:</span>{" "}
                          {chg.filename} (
                          <span className="text-emerald-700">
                            {chg.to_hash.slice(0, 10)}…
                          </span>
                          )
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}

          <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50/70 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <History className="w-4 h-4 text-slate-600" />
                <h3 className="text-sm font-bold text-slate-900">
                  Immutable Audit Log (All Versions)
                </h3>
              </div>
              <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-xs">
                <button
                  type="button"
                  onClick={() => setAuditFilter("all")}
                  className={`px-2.5 py-1 rounded-md font-medium ${
                    auditFilter === "all"
                      ? "bg-slate-900 text-white"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  All Events
                </button>
                <button
                  type="button"
                  onClick={() => setAuditFilter("human")}
                  className={`px-2.5 py-1 rounded-md font-medium ${
                    auditFilter === "human"
                      ? "bg-slate-900 text-white"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  Human Review &amp; Security
                </button>
              </div>
            </div>
            <div className="divide-y divide-slate-100">
              {mergedEvents
                .filter((ev) =>
                  auditFilter === "human"
                    ? ["manual_review", "pii_viewed", "email_resent"].includes(ev.event_type)
                    : true
                )
                .map((ev) => (
                <div
                  key={ev.event_id}
                  className="px-4 py-3 flex flex-wrap items-start justify-between gap-2 text-xs hover:bg-slate-50/70"
                >
                  <div className="flex items-start gap-2.5 min-w-0 flex-1">
                    <span className="font-mono text-slate-400 shrink-0">
                      #{ev.event_id}
                    </span>
                    <span className="font-mono px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-700 shrink-0">
                      {ev.stage}
                    </span>
                    <span className="font-mono text-indigo-700 shrink-0">
                      {ev.event_type}
                    </span>
                    <span className="text-slate-800">{ev.message}</span>
                  </div>
                  <div className="font-mono text-slate-400 shrink-0">
                    {ev.actor} • {new Date(ev.timestamp).toLocaleTimeString()}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Resubmission Drawer */}
      {showResubmit && (
        <ResubmitDrawer
          caseId={detail.case_id}
          resubmissionCount={detail.resubmission_count}
          initialForm={detail.versions[detail.versions.length - 1].form_payload_json}
          existingDocs={detail.versions[detail.versions.length - 1].documents}
          findings={latestRun?.deterministic_findings_json ?? []}
          onClose={() => setShowResubmit(false)}
          onSuccess={async (newRunId) => {
            setShowResubmit(false);
            setSelectedVersionNum(null);
            await refreshDetail();
            setStreamMode("sse");
            void newRunId;
          }}
        />
      )}
    </div>
  );
}
