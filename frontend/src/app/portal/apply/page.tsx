"use client";

import { useState } from "react";
import Link from "next/link";
import {
  CheckCircle2,
  FileText,
  Loader2,
  Send,
  ShieldCheck,
  Trash2,
  UploadCloud,
} from "lucide-react";
import { portalSubmitOnboarding } from "@/lib/api";
import {
  EMPTY_PORTAL_FORM,
  JURISDICTION_LABELS,
  PORTAL_FILE_SLOTS,
  type PortalSlotKey,
} from "@/lib/portal-constants";
import type { CaseCreatedResponse, VendorFormPayload } from "@/lib/types";
import { PortalTracker } from "@/components/PortalTracker";

export default function PortalApplyPage() {
  const [form, setForm] = useState<VendorFormPayload>(EMPTY_PORTAL_FORM);
  const [files, setFiles] = useState<Partial<Record<PortalSlotKey, File | null>>>({});
  const [dragSlot, setDragSlot] = useState<PortalSlotKey | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<CaseCreatedResponse | null>(null);

  const labels = JURISDICTION_LABELS[form.jurisdiction] || JURISDICTION_LABELS.US;

  const setField = <K extends keyof VendorFormPayload>(
    key: K,
    val: VendorFormPayload[K]
  ) => {
    setForm((prev) => ({ ...prev, [key]: val }));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!files.tax_doc || !files.bank_doc || !files.compliance_doc) {
      setError(
        "Please upload all 3 required verification documents (Tax, Bank, and Compliance)."
      );
      return;
    }
    setSubmitting(true);
    try {
      const payload: VendorFormPayload = {
        ...form,
        trade_name: form.trade_name?.trim() || null,
        eu_country_code:
          form.jurisdiction === "EU" ? form.eu_country_code?.trim().toUpperCase() || null : null,
        secondary_tax_id:
          form.jurisdiction === "IN" ? form.secondary_tax_id?.trim().toUpperCase() || null : null,
        gst_exempt: form.jurisdiction === "IN" ? Boolean(form.gst_exempt) : false,
      };
      const res = await portalSubmitOnboarding(payload, files);
      setCreated(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit application.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleReset = () => {
    setCreated(null);
    setForm(EMPTY_PORTAL_FORM);
    setFiles({});
    setError(null);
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
                VendorGate Self-Service Portal
              </div>
              <div className="text-xs text-slate-500">
                External Supplier Onboarding & KYC Submission
              </div>
            </div>
          </div>
          <Link
            href="/login"
            className="text-xs font-medium text-slate-500 hover:text-slate-900"
          >
            Procurement Team Sign In →
          </Link>
        </div>
      </header>

      <main className="max-w-4xl mx-auto px-6 py-8">
        {created && created.stream_token ? (
          <PortalTracker
            caseId={created.case_id}
            runId={created.run_id}
            streamToken={created.stream_token}
            heading={`Onboarding Application: ${form.legal_name}`}
            onStartNew={handleReset}
          />
        ) : (
          <form onSubmit={handleSubmit} className="space-y-6">
            <div className="space-y-1">
              <h1 className="text-2xl font-bold tracking-tight text-slate-900">
                Supplier Onboarding Application
              </h1>
              <p className="text-sm text-slate-500">
                Complete your organization profile and attach tax, banking, and compliance verification documents for automated review.
              </p>
            </div>

            {error && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-800">
                {error}
              </div>
            )}

            {/* Honeypot anti-bot field hidden off-screen */}
            <div aria-hidden="true" className="hidden">
              <label htmlFor="website_hp">Leave blank</label>
              <input
                id="website_hp"
                name="website_hp"
                tabIndex={-1}
                autoComplete="off"
                value={form.website_hp || ""}
                onChange={(e) => setField("website_hp", e.target.value)}
              />
            </div>

            {/* Section 1: Business Identity */}
            <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm space-y-4">
              <h2 className="text-sm font-bold uppercase tracking-wider text-slate-700">
                1. Organization & Tax Identity
              </h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Registered Legal Name *
                  </label>
                  <input
                    required
                    value={form.legal_name}
                    onChange={(e) => setField("legal_name", e.target.value)}
                    placeholder="Meridian Precision Components Pvt. Ltd."
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    DBA / Trade Name (if applicable)
                  </label>
                  <input
                    value={form.trade_name || ""}
                    onChange={(e) => setField("trade_name", e.target.value || null)}
                    placeholder="Optional"
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Tax Jurisdiction *
                  </label>
                  <select
                    value={form.jurisdiction}
                    onChange={(e) => setField("jurisdiction", e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
                  >
                    <option value="US">United States (US)</option>
                    <option value="IN">India (IN)</option>
                    <option value="EU">European Union (EU)</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Entity Type *
                  </label>
                  <select
                    value={form.entity_type}
                    onChange={(e) => setField("entity_type", e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
                  >
                    <option value="corporation">Corporation (Inc / Corp / GmbH / BV)</option>
                    <option value="llc">Limited Liability Company (LLC)</option>
                    <option value="private_limited">Private Limited (Pvt. Ltd.)</option>
                    <option value="partnership">Partnership / LLP</option>
                    <option value="sole_proprietorship">Sole Proprietorship / Individual</option>
                  </select>
                </div>

                {form.jurisdiction === "EU" && (
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      EU Country Code (2-letter) *
                    </label>
                    <input
                      required
                      maxLength={2}
                      value={form.eu_country_code || ""}
                      onChange={(e) =>
                        setField("eu_country_code", e.target.value.toUpperCase())
                      }
                      placeholder="DE"
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono uppercase"
                    />
                  </div>
                )}

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    {labels.taxLabel} *
                  </label>
                  <input
                    required
                    value={form.tax_id}
                    onChange={(e) => setField("tax_id", e.target.value)}
                    placeholder={labels.taxPlaceholder}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
                  />
                </div>

                {labels.secondaryTaxLabel && (
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      {labels.secondaryTaxLabel}
                    </label>
                    <input
                      value={form.secondary_tax_id || ""}
                      onChange={(e) =>
                        setField("secondary_tax_id", e.target.value || null)
                      }
                      placeholder="AABCM4821D"
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono uppercase"
                    />
                  </div>
                )}

                {form.jurisdiction === "IN" && form.entity_type === "sole_proprietorship" && (
                  <div className="sm:col-span-2">
                    <label className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={Boolean(form.gst_exempt)}
                        onChange={(e) => setField("gst_exempt", e.target.checked)}
                        className="rounded border-slate-300"
                      />
                      Sole Proprietor is GST-Exempt (PAN-only verification)
                    </label>
                  </div>
                )}

                <div className="sm:col-span-2">
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Registered Business Address *
                  </label>
                  <input
                    required
                    value={form.registered_address}
                    onChange={(e) => setField("registered_address", e.target.value)}
                    placeholder="Plot 42, Peenya Industrial Area, Bengaluru 560058"
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              </div>
            </div>

            {/* Section 2: Primary Contact & Payout Banking */}
            <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm space-y-4">
              <h2 className="text-sm font-bold uppercase tracking-wider text-slate-700">
                2. Primary Contact & Payout Bank Account
              </h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Contact Full Name *
                  </label>
                  <input
                    required
                    value={form.contact_name}
                    onChange={(e) => setField("contact_name", e.target.value)}
                    placeholder="Priya Nair"
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Contact Email (for decision & updates) *
                  </label>
                  <input
                    required
                    type="email"
                    value={form.contact_email}
                    onChange={(e) => setField("contact_email", e.target.value)}
                    placeholder="finance@vendor.com"
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Bank Account Holder Name *
                  </label>
                  <input
                    required
                    value={form.bank_account_holder_name}
                    onChange={(e) => setField("bank_account_holder_name", e.target.value)}
                    placeholder="Exact name matching legal entity"
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Bank Name *
                  </label>
                  <input
                    required
                    value={form.bank_name}
                    onChange={(e) => setField("bank_name", e.target.value)}
                    placeholder="HDFC Bank / JPMorgan Chase / Deutsche Bank"
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    {labels.routingLabel} *
                  </label>
                  <input
                    required
                    value={form.bank_routing_code}
                    onChange={(e) => setField("bank_routing_code", e.target.value)}
                    placeholder={labels.routingPlaceholder}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    {labels.accountLabel} *
                  </label>
                  <input
                    required
                    value={form.bank_account_number}
                    onChange={(e) => setField("bank_account_number", e.target.value)}
                    placeholder="Account number / IBAN"
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
                  />
                </div>
              </div>
            </div>

            {/* Section 3: Verification Documents */}
            <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-bold uppercase tracking-wider text-slate-700">
                  3. Verification Documents
                </h2>
                <span className="text-[11px] text-slate-500">
                  PDF, PNG, JPEG, or WebP · Max 15 MB per file
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {PORTAL_FILE_SLOTS.map((slot) => {
                  const file = files[slot.key] ?? null;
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
                        isDragging
                          ? "border-slate-900 bg-slate-100"
                          : file
                          ? "border-emerald-300 bg-emerald-50/40"
                          : "border-slate-300 bg-slate-50/50"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="text-xs font-semibold text-slate-900">
                            {slot.title} {slot.required ? "*" : ""}
                          </div>
                          <div className="text-[11px] text-slate-500 mt-0.5">
                            {slot.hint}
                          </div>
                        </div>
                        {file && <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />}
                      </div>

                      {file ? (
                        <div className="mt-3 flex items-center justify-between rounded-lg bg-white border border-slate-200 px-3 py-2 text-xs">
                          <span className="flex items-center gap-1.5 font-medium text-slate-800 truncate">
                            <FileText className="w-3.5 h-3.5 text-slate-500 shrink-0" />
                            <span className="truncate">{file.name}</span>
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
                          Choose File or Drag & Drop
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
                Submit Onboarding Application
              </button>
            </div>
          </form>
        )}
      </main>
    </div>
  );
}
