"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  AlertTriangle,
  FileText,
  FileWarning,
  Loader2,
  Send,
  ShieldCheck,
  Trash2,
  UploadCloud,
} from "lucide-react";
import { portalGetResubmitInfo, portalSubmitResubmission } from "@/lib/api";
import {
  JURISDICTION_LABELS,
  PORTAL_FILE_SLOTS,
  type PortalSlotKey,
} from "@/lib/portal-constants";
import type {
  CaseCreatedResponse,
  PortalResubmitInfoOut,
  VendorFormPayload,
} from "@/lib/types";
import { PortalTracker } from "@/components/PortalTracker";

export default function PortalResubmitPage() {
  const params = useParams<{ token: string }>();
  const token = decodeURIComponent(params?.token || "");

  const [info, setInfo] = useState<PortalResubmitInfoOut | null>(null);
  const [form, setForm] = useState<VendorFormPayload | null>(null);
  const [files, setFiles] = useState<Partial<Record<PortalSlotKey, File | null>>>({});
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [resubmitted, setResubmitted] = useState<CaseCreatedResponse | null>(null);

  useEffect(() => {
    let active = true;
    portalGetResubmitInfo(token)
      .then((res) => {
        if (!active) return;
        setInfo(res);
        setForm({ ...res.safe_form_payload });
      })
      .catch((err) => {
        if (!active) return;
        setLoadError(
          err instanceof Error ? err.message : "Resubmission link is invalid or expired."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [token]);

  const setField = <K extends keyof VendorFormPayload>(
    key: K,
    val: VendorFormPayload[K]
  ) => {
    setForm((prev) => (prev ? { ...prev, [key]: val } : prev));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const res = await portalSubmitResubmission(token, form, files);
      setResubmitted(res);
    } catch (err) {
      setSubmitError(
        err instanceof Error ? err.message : "Failed to submit updated packet."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="bg-white border-b border-slate-200 sticky top-0 z-10">
        <div className="max-w-4xl mx-auto px-6 py-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-slate-900 text-white flex items-center justify-center">
              <ShieldCheck className="w-5 h-5" />
            </div>
            <div>
              <div className="text-sm font-bold text-slate-900">
                VendorGate Self-Service Resubmission
              </div>
              <div className="text-xs text-slate-500">
                Secure Document & Application Correction Link
              </div>
            </div>
          </div>
          <Link
            href="/portal/apply"
            className="text-xs font-medium text-slate-500 hover:text-slate-900"
          >
            New Application
          </Link>
        </div>
      </header>

      <main className="max-w-4xl mx-auto px-6 py-8">
        {loading ? (
          <div className="bg-white rounded-xl border border-slate-200 p-10 flex items-center justify-center gap-3 text-sm text-slate-600">
            <Loader2 className="w-5 h-5 animate-spin" />
            Validating secure resubmission link...
          </div>
        ) : loadError || !info || !form ? (
          <div className="bg-white rounded-2xl border border-rose-200 p-8 text-center max-w-lg mx-auto space-y-3">
            <AlertTriangle className="w-10 h-10 text-rose-500 mx-auto" />
            <h1 className="text-lg font-bold text-slate-900">
              Resubmission Link Unavailable
            </h1>
            <p className="text-xs text-slate-600">
              {loadError || "This secure link may have expired or already been used."}
            </p>
            <div className="pt-2">
              <Link
                href="/portal/apply"
                className="inline-flex rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
              >
                Return to Vendor Portal
              </Link>
            </div>
          </div>
        ) : resubmitted && resubmitted.stream_token ? (
          <PortalTracker
            caseId={resubmitted.case_id}
            runId={resubmitted.run_id}
            streamToken={resubmitted.stream_token}
            heading={`Resubmission v${resubmitted.version_number}: ${info.legal_name}`}
          />
        ) : (
          <form onSubmit={handleSubmit} className="space-y-6">
            {/* Context Header */}
            <div className="bg-white rounded-xl border border-amber-200 p-6 shadow-sm space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="text-xs font-mono text-slate-500">
                    Case {info.case_id} · {info.declared_jurisdiction}
                  </div>
                  <h1 className="text-xl font-bold text-slate-900 mt-0.5">
                    Action Required for {info.legal_name}
                  </h1>
                </div>
                <span className="rounded-full bg-amber-50 border border-amber-200 px-3 py-1 text-xs font-semibold text-amber-800">
                  {info.attempts_remaining} of {info.max_resubmissions} attempts left
                </span>
              </div>

              {info.pending_action_items.length > 0 && (
                <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-4 space-y-2">
                  <div className="flex items-center gap-1.5 text-xs font-bold text-amber-900">
                    <FileWarning className="w-4 h-4 text-amber-600" />
                    Items Requiring Attention
                  </div>
                  <ul className="space-y-1.5">
                    {info.pending_action_items.map((item, idx) => (
                      <li key={idx} className="text-xs text-amber-900">
                        <span className="font-semibold">{item.code}:</span> {item.summary}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            {submitError && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-800">
                {submitError}
              </div>
            )}

            {/* Corrected Form Fields */}
            <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm space-y-4">
              <div>
                <h2 className="text-sm font-bold uppercase tracking-wider text-slate-700">
                  Update Corrected Application Fields
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Sensitive identifiers are masked by default; leave unaffected masked fields untouched to keep existing verified values.
                </p>
              </div>
              {(() => {
                const labels =
                  JURISDICTION_LABELS[form.jurisdiction] || JURISDICTION_LABELS.US;
                return (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        {labels.taxLabel}
                      </label>
                      <input
                        value={form.tax_id}
                        onChange={(e) => setField("tax_id", e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        {labels.routingLabel}
                      </label>
                      <input
                        value={form.bank_routing_code}
                        onChange={(e) => setField("bank_routing_code", e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        {labels.accountLabel}
                      </label>
                      <input
                        value={form.bank_account_number}
                        onChange={(e) => setField("bank_account_number", e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Registered Address
                      </label>
                      <input
                        value={form.registered_address}
                        onChange={(e) => setField("registered_address", e.target.value)}
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                      />
                    </div>
                  </div>
                );
              })()}
            </div>

            {/* Replacement Documents */}
            <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm space-y-4">
              <div>
                <h2 className="text-sm font-bold uppercase tracking-wider text-slate-700">
                  Upload Replacement Documents (Only Where Needed)
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Unmodified files already on record are preserved automatically.
                </p>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {PORTAL_FILE_SLOTS.map((slot) => {
                  const newFile = files[slot.key] ?? null;
                  const existing = info.uploaded_slots.find(
                    (s) => s.slot_name === slot.key
                  );
                  return (
                    <div
                      key={slot.key}
                      className={`rounded-xl border p-4 ${
                        newFile
                          ? "border-emerald-300 bg-emerald-50/40"
                          : existing?.action_required
                          ? "border-amber-300 bg-amber-50/40"
                          : "border-slate-200 bg-slate-50/60"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="text-xs font-semibold text-slate-900">
                          {slot.title}
                        </div>
                        {existing?.action_required && !newFile && (
                          <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded bg-amber-100 text-amber-800">
                            Replacement Advised
                          </span>
                        )}
                      </div>
                      {existing && !newFile && (
                        <div className="text-[11px] text-slate-500 mt-1 truncate">
                          Current file: <span className="font-mono">{existing.filename}</span>
                        </div>
                      )}
                      {newFile ? (
                        <div className="mt-3 flex items-center justify-between rounded-lg bg-white border border-slate-200 px-3 py-2 text-xs">
                          <span className="flex items-center gap-1.5 font-medium text-slate-800 truncate">
                            <FileText className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                            <span className="truncate">{newFile.name}</span>
                          </span>
                          <button
                            type="button"
                            onClick={() =>
                              setFiles((prev) => ({ ...prev, [slot.key]: null }))
                            }
                            className="text-slate-400 hover:text-rose-600 ml-2 shrink-0"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ) : (
                        <label className="mt-3 flex items-center justify-center gap-2 rounded-lg bg-white border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer">
                          <UploadCloud className="w-4 h-4 text-slate-500" />
                          {existing ? "Replace File" : "Upload File"}
                          <input
                            type="file"
                            accept=".pdf,.png,.jpg,.jpeg,.webp"
                            className="hidden"
                            onChange={(e) => {
                              const picked = e.target.files?.[0] || null;
                              setFiles((prev) => ({ ...prev, [slot.key]: picked }));
                            }}
                          />
                        </label>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="flex justify-end">
              <button
                type="submit"
                disabled={submitting}
                className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-6 py-3 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-60 shadow-sm"
              >
                {submitting ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Send className="w-4 h-4" />
                )}
                Submit Corrected Application
              </button>
            </div>
          </form>
        )}
      </main>
    </div>
  );
}
