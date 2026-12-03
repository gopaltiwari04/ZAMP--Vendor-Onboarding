"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileText,
  Loader2,
  Send,
  Sparkles,
  Trash2,
  UploadCloud,
} from "lucide-react";
import {
  createOnboardingCase,
  downloadPresetFiles,
  fetchDemoPresets,
} from "@/lib/api";
import { useAuth } from "@/components/AuthContext";
import type { DemoPreset, VendorFormPayload } from "@/lib/types";

const EMPTY_FORM: VendorFormPayload = {
  legal_name: "",
  trade_name: null,
  entity_type: "corporation",
  jurisdiction: "US",
  eu_country_code: null,
  registered_address: "",
  contact_name: "",
  contact_email: "",
  tax_id: "",
  secondary_tax_id: null,
  bank_account_holder_name: "",
  bank_name: "",
  bank_routing_code: "",
  bank_account_number: "",
};

const FILE_SLOTS = [
  {
    key: "tax_doc",
    title: "Tax Registration Document",
    hint: "GST REG-06 / PAN Card / IRS Form W-9 / EU VAT Certificate",
    required: true,
  },
  {
    key: "bank_doc",
    title: "Bank Verification Letter / Cancelled Cheque",
    hint: "Issued within last 180 days (PDF, PNG, or JPG)",
    required: true,
  },
  {
    key: "compliance_doc",
    title: "Compliance / Insurance Certificate",
    hint: "ACORD 25 COI, ISO 9001/27001, SOC 2 (non-expired)",
    required: true,
  },
  {
    key: "dba_doc",
    title: "DBA / Assumed Name Filing (Optional)",
    hint: "Required only if operating under a trade name differing from legal name",
    required: false,
  },
] as const;

type SlotKey = (typeof FILE_SLOTS)[number]["key"];

export default function SubmitOnboardingPage() {
  const router = useRouter();
  const { health } = useAuth();
  const [presets, setPresets] = useState<DemoPreset[]>([]);
  const [activePreset, setActivePreset] = useState<DemoPreset | null>(null);
  const [loadingPresetId, setLoadingPresetId] = useState<string | null>(null);
  const [demoBarOpen, setDemoBarOpen] = useState(false);

  const [form, setForm] = useState<VendorFormPayload>(EMPTY_FORM);
  const [files, setFiles] = useState<Partial<Record<SlotKey, File | null>>>({});
  const [dragSlot, setDragSlot] = useState<SlotKey | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!health?.demo_tools_enabled) {
      setPresets([]);
      return;
    }
    fetchDemoPresets()
      .then((all) => setPresets(all.filter((p) => !p.is_resubmission_preset)))
      .catch(() => setPresets([]));
  }, [health?.demo_tools_enabled]);

  const handleLoadPreset = async (preset: DemoPreset) => {
    setLoadingPresetId(preset.id);
    setError(null);
    try {
      const loadedFiles = await downloadPresetFiles(preset);
      setForm({ ...preset.form_payload });
      setFiles(loadedFiles);
      setActivePreset(preset);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load demo packet.");
    } finally {
      setLoadingPresetId(null);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const created = await createOnboardingCase(form, files);
      router.push(`/cases/${created.case_id}?run=${created.run_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Submission failed.");
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          New Vendor Onboarding Submission
        </h1>
        <p className="text-sm text-slate-500 mt-0.5">
          Submit structured vendor details and supporting documents, or load a real synthetic PDF/PNG test packet to verify live.
        </p>
      </div>

      {/* Collapsible Sandbox Demo Bar (only when ENABLE_DEMO_TOOLS=true) */}
      {health?.demo_tools_enabled && (
        <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
          <button
            type="button"
            onClick={() => setDemoBarOpen((prev) => !prev)}
            className="w-full px-4 py-3 flex items-center justify-between text-left hover:bg-slate-50 transition-colors"
          >
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-600">
              <Sparkles className="w-4 h-4 text-indigo-600" />
              Sandbox / Sample Test Packets ({presets.length})
              {activePreset && (
                <span className="ml-2 normal-case font-medium text-indigo-700 bg-indigo-50 border border-indigo-200 px-2 py-0.5 rounded-full">
                  Loaded: {activePreset.short_label}
                </span>
              )}
            </div>
            <span className="inline-flex items-center gap-1 text-xs font-medium text-slate-500">
              {demoBarOpen ? (
                <>
                  Hide <ChevronUp className="w-4 h-4" />
                </>
              ) : (
                <>
                  Expand <ChevronDown className="w-4 h-4" />
                </>
              )}
            </span>
          </button>

          {demoBarOpen && (
            <div className="p-4 pt-0 border-t border-slate-100 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5 mt-3">
              {presets.map((p) => {
                const isSelected = activePreset?.id === p.id;
                const isBusy = loadingPresetId === p.id;
                const pillColor =
                  p.expected_decision === "Approved"
                    ? "text-emerald-700 bg-emerald-50 border-emerald-200"
                    : p.expected_decision === "Pending"
                    ? "text-amber-700 bg-amber-50 border-amber-200"
                    : "text-rose-700 bg-rose-50 border-rose-200";
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => handleLoadPreset(p)}
                    disabled={loadingPresetId !== null}
                    className={`text-left p-3 rounded-xl border transition-all flex flex-col justify-between ${
                      isSelected
                        ? "border-slate-900 bg-slate-900 text-white shadow-sm"
                        : "border-slate-200 bg-slate-50/70 hover:bg-white hover:border-slate-300 text-slate-800"
                    }`}
                  >
                    <div>
                      <div className="flex items-center justify-between gap-1 mb-1">
                        <span className="text-xs font-bold leading-snug">
                          {p.short_label}
                        </span>
                        {isBusy && <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />}
                      </div>
                      <p
                        className={`text-[11px] leading-snug line-clamp-2 ${
                          isSelected ? "text-slate-300" : "text-slate-500"
                        }`}
                      >
                        {p.description}
                      </p>
                    </div>
                    <div className="mt-2 pt-2 border-t border-current/10 flex items-center justify-between text-[10px] font-semibold">
                      <span className="font-mono">{p.jurisdiction}</span>
                      <span
                        className={`px-1.5 py-0.5 rounded border ${
                          isSelected ? "bg-white/15 text-white border-white/20" : pillColor
                        }`}
                      >
                        Target: {p.expected_decision}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Main Submission Form */}
      <form onSubmit={handleSubmit} className="space-y-6">
        <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-6 space-y-6">
          {/* Section 1: Legal Entity & Jurisdiction */}
          <div>
            <h2 className="text-sm font-bold text-slate-900 uppercase tracking-wider mb-4">
              1. Entity &amp; Jurisdiction Details
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div className="md:col-span-2">
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Legal Entity Name *
                </label>
                <input
                  type="text"
                  required
                  value={form.legal_name}
                  onChange={(e) => setForm({ ...form, legal_name: e.target.value })}
                  placeholder="e.g., Meridian Precision Components Pvt. Ltd."
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm focus:ring-2 focus:ring-slate-900/10 focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Trade Name / DBA (Optional)
                </label>
                <input
                  type="text"
                  value={form.trade_name ?? ""}
                  onChange={(e) =>
                    setForm({ ...form, trade_name: e.target.value || null })
                  }
                  placeholder="Operating DBA if any"
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Entity Type *
                </label>
                <select
                  value={form.entity_type}
                  onChange={(e) => setForm({ ...form, entity_type: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm bg-white"
                >
                  <option value="private_limited">Private Limited (Pvt Ltd)</option>
                  <option value="corporation">Corporation (Inc / Corp)</option>
                  <option value="llc">Limited Liability Company (LLC)</option>
                  <option value="partnership">Partnership / LLP</option>
                  <option value="sole_proprietorship">Sole Proprietorship</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Declared Jurisdiction *
                </label>
                <select
                  value={form.jurisdiction}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      jurisdiction: e.target.value,
                      eu_country_code: e.target.value === "EU" ? form.eu_country_code || "DE" : null,
                    })
                  }
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm bg-white"
                >
                  <option value="IN">India (IN)</option>
                  <option value="US">United States (US)</option>
                  <option value="EU">European Union (EU)</option>
                  <option value="OTHER">Other (Unsupported Test)</option>
                </select>
              </div>

              {form.jurisdiction === "EU" && (
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    EU Member State *
                  </label>
                  <select
                    value={form.eu_country_code ?? "DE"}
                    onChange={(e) =>
                      setForm({ ...form, eu_country_code: e.target.value })
                    }
                    className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm bg-white"
                  >
                    <option value="DE">Germany (DE)</option>
                    <option value="FR">France (FR)</option>
                    <option value="NL">Netherlands (NL)</option>
                    <option value="IE">Ireland (IE)</option>
                    <option value="ES">Spain (ES)</option>
                    <option value="IT">Italy (IT)</option>
                  </select>
                </div>
              )}

              <div className="md:col-span-3">
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Registered Business Address *
                </label>
                <input
                  type="text"
                  required
                  value={form.registered_address}
                  onChange={(e) =>
                    setForm({ ...form, registered_address: e.target.value })
                  }
                  placeholder="Street, City, State/Province, Postal Code, Country"
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Primary Contact Name *
                </label>
                <input
                  type="text"
                  required
                  value={form.contact_name}
                  onChange={(e) => setForm({ ...form, contact_name: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Contact Email *
                </label>
                <input
                  type="email"
                  required
                  value={form.contact_email}
                  onChange={(e) => setForm({ ...form, contact_email: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
                />
              </div>
            </div>
          </div>

          <hr className="border-slate-100" />

          {/* Section 2: Tax & Banking Identifiers */}
          <div>
            <h2 className="text-sm font-bold text-slate-900 uppercase tracking-wider mb-4">
              2. Tax &amp; Banking Identifiers (Tamper-Editable)
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Primary Tax ID ({form.jurisdiction === "IN" ? "GSTIN" : form.jurisdiction === "US" ? "EIN" : "EU VAT"})
                </label>
                <input
                  type="text"
                  value={form.tax_id}
                  onChange={(e) => setForm({ ...form, tax_id: e.target.value })}
                  placeholder={
                    form.jurisdiction === "IN"
                      ? "15-char GSTIN"
                      : form.jurisdiction === "US"
                      ? "XX-XXXXXXX"
                      : "DE123456789"
                  }
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm font-mono"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Secondary Tax ID / PAN (IN)
                </label>
                <input
                  type="text"
                  value={form.secondary_tax_id ?? ""}
                  onChange={(e) =>
                    setForm({ ...form, secondary_tax_id: e.target.value || null })
                  }
                  placeholder="10-char PAN (optional outside IN)"
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm font-mono"
                />
                {form.jurisdiction === "IN" && form.entity_type === "sole_proprietorship" && (
                  <label className="mt-2 inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={Boolean(form.gst_exempt)}
                      onChange={(e) =>
                        setForm({ ...form, gst_exempt: e.target.checked })
                      }
                      className="rounded border-slate-300"
                    />
                    GST-Exempt Sole Proprietor (PAN-only)
                  </label>
                )}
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

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Bank Name
                </label>
                <input
                  type="text"
                  value={form.bank_name}
                  onChange={(e) => setForm({ ...form, bank_name: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Routing Code ({form.jurisdiction === "IN" ? "IFSC" : form.jurisdiction === "US" ? "ABA 9-Digit" : "BIC/SWIFT"})
                </label>
                <input
                  type="text"
                  value={form.bank_routing_code}
                  onChange={(e) =>
                    setForm({ ...form, bank_routing_code: e.target.value })
                  }
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm font-mono"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  {form.jurisdiction === "EU" ? "IBAN" : "Bank Account Number"}
                </label>
                <input
                  type="text"
                  value={form.bank_account_number}
                  onChange={(e) =>
                    setForm({ ...form, bank_account_number: e.target.value })
                  }
                  className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm font-mono"
                />
              </div>
            </div>
          </div>

          <hr className="border-slate-100" />

          {/* Section 3: Drag-and-Drop Document Slots */}
          <div>
            <h2 className="text-sm font-bold text-slate-900 uppercase tracking-wider mb-4">
              3. Supporting Verification Documents (PDF, PNG, JPEG, WebP)
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {FILE_SLOTS.map((slot) => {
                const file = files[slot.key];
                const isDragging = dragSlot === slot.key;
                return (
                  <div
                    key={slot.key}
                    onDragOver={(e) => {
                      e.preventDefault();
                      setDragSlot(slot.key);
                    }}
                    onDragLeave={() => setDragSlot(null)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setDragSlot(null);
                      const dropped = e.dataTransfer.files?.[0];
                      if (dropped) {
                        setFiles((prev) => ({ ...prev, [slot.key]: dropped }));
                      }
                    }}
                    className={`rounded-xl border-2 border-dashed p-4 transition-colors ${
                      file
                        ? "border-emerald-300 bg-emerald-50/40"
                        : isDragging
                        ? "border-indigo-400 bg-indigo-50/60"
                        : "border-slate-200 bg-slate-50/50 hover:border-slate-300"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <div className="text-xs font-bold text-slate-900 flex items-center gap-1.5">
                          {slot.title}
                          {slot.required ? (
                            <span className="text-rose-600">*</span>
                          ) : (
                            <span className="text-[10px] font-normal text-slate-400">
                              Optional
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-500 mt-0.5">{slot.hint}</div>
                      </div>
                      {file && (
                        <button
                          type="button"
                          onClick={() =>
                            setFiles((prev) => ({ ...prev, [slot.key]: null }))
                          }
                          className="p-1 rounded text-slate-400 hover:text-rose-600"
                          title="Remove file"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      )}
                    </div>

                    <div className="mt-3 flex items-center justify-between gap-2">
                      {file ? (
                        <div className="flex items-center gap-2 text-xs text-emerald-800 font-mono truncate">
                          <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                          <span className="truncate">{file.name}</span>
                          <span className="text-emerald-600 shrink-0">
                            ({(file.size / 1024).toFixed(1)} KB)
                          </span>
                        </div>
                      ) : (
                        <div className="flex items-center gap-1.5 text-xs text-slate-400">
                          <FileText className="w-4 h-4" />
                          Drop PDF/PNG here or browse
                        </div>
                      )}

                      <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-white border border-slate-300 hover:bg-slate-50 text-slate-700 cursor-pointer shrink-0 shadow-sm">
                        <UploadCloud className="w-3.5 h-3.5" />
                        {file ? "Replace" : "Choose File"}
                        <input
                          type="file"
                          accept=".pdf,.png,.jpg,.jpeg,.webp"
                          className="hidden"
                          onChange={(e) => {
                            const f = e.target.files?.[0] ?? null;
                            setFiles((prev) => ({ ...prev, [slot.key]: f }));
                          }}
                        />
                      </label>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {error && (
            <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">
              {error}
            </div>
          )}

          <div className="pt-2 flex items-center justify-between border-t border-slate-100">
            <span className="text-xs text-slate-500">
              Executes Stages 1–6 live via FastAPI &amp; Gemini 2.5 Flash and streams SSE progress immediately.
            </span>
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-2 px-6 py-2.5 rounded-lg text-sm font-semibold bg-slate-900 hover:bg-slate-800 text-white shadow-sm disabled:opacity-60"
            >
              {submitting ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Send className="w-4 h-4" />
              )}
              {submitting ? "Submitting & Starting Run..." : "Submit Vendor Onboarding"}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
