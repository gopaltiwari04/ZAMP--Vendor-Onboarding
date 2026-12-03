"use client";

import { useState } from "react";
import { AlertCircle, Loader2, Sparkles, Upload, X } from "lucide-react";
import { downloadPresetFiles, fetchDemoPresets, resubmitOnboardingCase } from "@/lib/api";
import { useAuth } from "@/components/AuthContext";
import type {
  DocumentSummary,
  GateFinding,
  VendorFormPayload,
} from "@/lib/types";

interface ResubmitDrawerProps {
  caseId: string;
  resubmissionCount: number;
  initialForm: VendorFormPayload;
  existingDocs: DocumentSummary[];
  findings: GateFinding[];
  onClose: () => void;
  onSuccess: (newRunId: string) => void;
}

const SLOTS = [
  { key: "tax_doc", label: "Tax Registration Document" },
  { key: "bank_doc", label: "Bank Verification Letter / Cheque" },
  { key: "compliance_doc", label: "Compliance / Insurance COI" },
  { key: "dba_doc", label: "DBA / Assumed Name Certificate (Optional)" },
] as const;

export function ResubmitDrawer({
  caseId,
  resubmissionCount,
  initialForm,
  existingDocs,
  findings,
  onClose,
  onSuccess,
}: ResubmitDrawerProps) {
  const { health } = useAuth();
  const [form, setForm] = useState<VendorFormPayload>({ ...initialForm });
  const [files, setFiles] = useState<
    Partial<Record<"tax_doc" | "bank_doc" | "compliance_doc" | "dba_doc", File | null>>
  >({});
  const [loadingPreset, setLoadingPreset] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const pendingFindings = findings.filter((f) => f.severity === "PENDING_TRIGGER");
  const failingRefText = pendingFindings
    .map((f) => `${f.field ?? ""} ${f.code} ${f.summary}`)
    .join(" ")
    .toLowerCase();

  const existingBySlot = Object.fromEntries(existingDocs.map((d) => [d.slot_name, d]));

  const isSlotHighlighted = (slotKey: string) => {
    if (failingRefText.includes(slotKey)) return true;
    if (slotKey === "bank_doc" && failingRefText.includes("invoice")) return true;
    if (slotKey === "compliance_doc" && (failingRefText.includes("expired") || failingRefText.includes("coi")))
      return true;
    if (slotKey === "dba_doc" && failingRefText.includes("dba")) return true;
    if (slotKey === "tax_doc" && failingRefText.includes("w-9")) return true;
    return false;
  };

  const handleLoadBrightScaleFix = async () => {
    setLoadingPreset(true);
    setError(null);
    try {
      const presets = await fetchDemoPresets();
      const fixPreset = presets.find((p) => p.id === "02b_edge1_brightscale_resubmit_us");
      if (!fixPreset) throw new Error("BrightScale resubmission preset not found.");
      const loadedFiles = await downloadPresetFiles(fixPreset);
      setForm({ ...fixPreset.form_payload });
      setFiles(loadedFiles);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load corrected BrightScale files.");
    } finally {
      setLoadingPreset(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const res = await resubmitOnboardingCase(caseId, form, files);
      onSuccess(res.run_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Resubmission failed.");
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex justify-end">
      <div className="bg-white w-full max-w-2xl h-full overflow-y-auto shadow-2xl border-l border-slate-200 flex flex-col">
        <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between sticky top-0 bg-white z-10">
          <div>
            <h2 className="text-base font-bold text-slate-900">
              Resubmit Fixes for {caseId}
            </h2>
            <p className="text-xs text-slate-500">
              Resubmission Attempt {resubmissionCount + 1} of 3 • Full pipeline re-validates on submit
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-6 flex-1">
          {/* Action items reminder */}
          {pendingFindings.length > 0 && (
            <div className="bg-amber-50 border border-amber-200 rounded-xl p-4">
              <div className="text-xs font-bold text-amber-900 uppercase tracking-wider mb-2 flex items-center gap-1.5">
                <AlertCircle className="w-4 h-4 text-amber-600" />
                Items Flagged for Remediation
              </div>
              <ul className="space-y-1 text-xs text-amber-950 list-disc list-inside">
                {pendingFindings.map((f, i) => (
                  <li key={i}>
                    <span className="font-mono font-semibold">[{f.code}]</span> {f.summary}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Quick-Load Corrected BrightScale Helper (only when demo tools enabled) */}
          {health?.demo_tools_enabled && (
            <div className="bg-indigo-50/70 border border-indigo-200 rounded-xl p-3.5 flex items-center justify-between gap-3">
              <div className="text-xs text-indigo-950">
                <div className="font-bold">Sandbox Helper — BrightScale Resubmission Packet</div>
                <div className="text-indigo-700">
                  Attaches real Chase Bank Letter, Renewed COI, and Texas DBA PDF + legal name.
                </div>
              </div>
              <button
                type="button"
                onClick={handleLoadBrightScaleFix}
                disabled={loadingPreset}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-700 text-white transition-colors shrink-0 disabled:opacity-60"
              >
                {loadingPreset ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Sparkles className="w-3.5 h-3.5" />
                )}
                Load Corrected BrightScale Packet
              </button>
            </div>
          )}

          {/* Editable Form Fields */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Legal Entity Name
              </label>
              <input
                type="text"
                value={form.legal_name}
                onChange={(e) => setForm({ ...form, legal_name: e.target.value })}
                className={`w-full px-3 py-2 rounded-lg border text-sm ${
                  failingRefText.includes("name") || failingRefText.includes("trade")
                    ? "border-amber-400 bg-amber-50/40"
                    : "border-slate-300"
                }`}
                required
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Trade Name / DBA
              </label>
              <input
                type="text"
                value={form.trade_name ?? ""}
                onChange={(e) => setForm({ ...form, trade_name: e.target.value || null })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Primary Tax ID
              </label>
              <input
                type="text"
                value={form.tax_id}
                onChange={(e) => setForm({ ...form, tax_id: e.target.value })}
                className={`w-full px-3 py-2 rounded-lg border text-sm font-mono ${
                  failingRefText.includes("tax_id") || failingRefText.includes("ein") || failingRefText.includes("gstin")
                    ? "border-amber-400 bg-amber-50/40"
                    : "border-slate-300"
                }`}
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Bank Routing (IFSC / ABA / BIC)
              </label>
              <input
                type="text"
                value={form.bank_routing_code}
                onChange={(e) => setForm({ ...form, bank_routing_code: e.target.value })}
                className={`w-full px-3 py-2 rounded-lg border text-sm font-mono ${
                  failingRefText.includes("routing") || failingRefText.includes("aba")
                    ? "border-amber-400 bg-amber-50/40"
                    : "border-slate-300"
                }`}
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Bank Account / IBAN
              </label>
              <input
                type="text"
                value={form.bank_account_number}
                onChange={(e) => setForm({ ...form, bank_account_number: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Bank Account Holder Name
              </label>
              <input
                type="text"
                value={form.bank_account_holder_name}
                onChange={(e) =>
                  setForm({ ...form, bank_account_holder_name: e.target.value })
                }
                className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
              />
            </div>
          </div>

          {/* Document Replacement Slots */}
          <div className="space-y-3">
            <div className="text-xs font-bold uppercase tracking-wider text-slate-500">
              Replace Failing or Missing Documents
            </div>
            {SLOTS.map(({ key, label }) => {
              const highlighted = isSlotHighlighted(key);
              const existing = existingBySlot[key];
              const replacement = files[key];
              return (
                <div
                  key={key}
                  className={`rounded-xl border p-3.5 flex items-center justify-between gap-3 ${
                    replacement
                      ? "border-emerald-300 bg-emerald-50/40"
                      : highlighted
                      ? "border-amber-300 bg-amber-50/40"
                      : "border-slate-200 bg-slate-50/60"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-bold text-slate-900">{label}</span>
                      {highlighted && !replacement && (
                        <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-amber-200 text-amber-900">
                          Action Required
                        </span>
                      )}
                      {replacement && (
                        <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-emerald-600 text-white">
                          Ready to Upload
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] font-mono text-slate-500 truncate mt-0.5">
                      {replacement
                        ? `New: ${replacement.name} (${(replacement.size / 1024).toFixed(1)} KB)`
                        : existing
                        ? `Current: ${existing.filename} (${existing.sha256_hash.slice(0, 8)}…)`
                        : "No file uploaded"}
                    </div>
                  </div>
                  <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-white border border-slate-300 hover:bg-slate-50 text-slate-700 cursor-pointer shrink-0">
                    <Upload className="w-3.5 h-3.5" />
                    {replacement ? "Change" : existing ? "Replace" : "Upload"}
                    <input
                      type="file"
                      accept=".pdf,.png,.jpg,.jpeg,.webp"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0] ?? null;
                        setFiles((prev) => ({ ...prev, [key]: f }));
                      }}
                    />
                  </label>
                </div>
              );
            })}
          </div>

          {error && (
            <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
              {error}
            </div>
          )}

          <div className="pt-4 border-t border-slate-200 flex items-center justify-end gap-3">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-lg text-sm font-medium text-slate-600 hover:bg-slate-100"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg text-sm font-semibold bg-slate-900 hover:bg-slate-800 text-white disabled:opacity-60"
            >
              {submitting && <Loader2 className="w-4 h-4 animate-spin" />}
              {`Submit Resubmission (v${resubmissionCount + 2})`}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
