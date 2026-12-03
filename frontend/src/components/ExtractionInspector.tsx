"use client";

import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  FileText,
  Loader2,
  Lock,
  Unlock,
  X,
} from "lucide-react";
import { getDocumentUrl } from "@/lib/api";
import type {
  DocumentSummary,
  ExtractedDocumentData,
  ExtractedFieldValue,
  RevealedPIIOut,
  VendorFormPayload,
} from "@/lib/types";

interface ExtractionInspectorProps {
  caseId: string;
  form: VendorFormPayload;
  documents: DocumentSummary[];
  piiMasked?: boolean;
  revealedPII?: RevealedPIIOut | null;
  onRevealPii?: () => Promise<void>;
  revealingPii?: boolean;
}

function confBadge(conf: number | undefined) {
  if (conf === undefined || conf === 0) {
    return <span className="text-[11px] font-mono text-slate-400">—</span>;
  }
  const pct = Math.round(conf * 100);
  const cls =
    pct >= 85
      ? "bg-emerald-50 text-emerald-700 border-emerald-200"
      : pct >= 75
      ? "bg-amber-50 text-amber-700 border-amber-200"
      : "bg-rose-50 text-rose-700 border-rose-200";
  return (
    <span className={`px-1.5 py-0.5 rounded text-[11px] font-mono font-semibold border ${cls}`}>
      {pct}%
    </span>
  );
}

function firstPopulated(
  docs: DocumentSummary[],
  getter: (d: DocumentSummary) => ExtractedFieldValue | undefined
): { doc: DocumentSummary | null; field: ExtractedFieldValue | null } {
  for (const d of docs) {
    const f = getter(d);
    if (f?.value) return { doc: d, field: f };
  }
  return { doc: null, field: null };
}

export function ExtractionInspector({
  caseId,
  form,
  documents,
  piiMasked = false,
  revealedPII = null,
  onRevealPii,
  revealingPii = false,
}: ExtractionInspectorProps) {
  const [previewDoc, setPreviewDoc] = useState<DocumentSummary | null>(null);

  const effectiveForm: VendorFormPayload = revealedPII
    ? {
        ...form,
        tax_id: revealedPII.tax_id ?? form.tax_id,
        secondary_tax_id: revealedPII.secondary_tax_id ?? form.secondary_tax_id,
        bank_routing_code: revealedPII.bank_routing_code ?? form.bank_routing_code,
        bank_account_number:
          revealedPII.bank_account_number ?? form.bank_account_number,
      }
    : form;

  const getExtracted = (doc: DocumentSummary | undefined): ExtractedDocumentData | null => {
    if (!doc) return null;
    if (revealedPII?.documents_extracted?.[doc.slot_name]) {
      return revealedPII.documents_extracted[doc.slot_name];
    }
    return doc.extracted_json;
  };

  const bySlot = Object.fromEntries(documents.map((d) => [d.slot_name, d]));
  const taxDoc = bySlot["tax_doc"];
  const bankDoc = bySlot["bank_doc"];
  const compDoc = bySlot["compliance_doc"];

  const nameMatch = firstPopulated([bankDoc, taxDoc].filter(Boolean) as DocumentSummary[], (d) =>
    d.slot_name === "bank_doc"
      ? getExtracted(d)?.bank_account_holder_name
      : getExtracted(d)?.legal_name
  );
  const taxLegalMatch = getExtracted(taxDoc)?.legal_name;
  const taxIdExt = getExtracted(taxDoc)?.tax_id;
  const secTaxExt = getExtracted(taxDoc)?.secondary_tax_id;
  const routingExt = getExtracted(bankDoc)?.bank_routing_code;
  const bankExt = getExtracted(bankDoc);
  const acctExt = bankExt?.iban?.value ? bankExt.iban : bankExt?.bank_account_number;
  const addrExt = firstPopulated([taxDoc, bankDoc, compDoc].filter(Boolean) as DocumentSummary[], (d) =>
    getExtracted(d)?.address
  );

  const comparisonRows = [
    {
      label: "Legal Name (Tax Doc)",
      formVal: effectiveForm.legal_name,
      ext: taxLegalMatch,
      source: taxDoc?.slot_name ?? "tax_doc",
    },
    {
      label: "Account Holder (Bank Doc)",
      formVal: effectiveForm.bank_account_holder_name,
      ext: nameMatch.field ?? undefined,
      source: bankDoc?.slot_name ?? "bank_doc",
    },
    {
      label: "Primary Tax ID",
      formVal: effectiveForm.tax_id,
      ext: taxIdExt,
      source: taxDoc?.slot_name ?? "tax_doc",
    },
    {
      label: "Secondary Tax ID / PAN",
      formVal: effectiveForm.secondary_tax_id || "—",
      ext: secTaxExt,
      source: taxDoc?.slot_name ?? "tax_doc",
    },
    {
      label: "Bank Routing (IFSC / ABA / BIC)",
      formVal: effectiveForm.bank_routing_code,
      ext: routingExt,
      source: bankDoc?.slot_name ?? "bank_doc",
    },
    {
      label: "Bank Account / IBAN",
      formVal: effectiveForm.bank_account_number,
      ext: acctExt,
      source: bankDoc?.slot_name ?? "bank_doc",
    },
    {
      label: "Registered Address",
      formVal: effectiveForm.registered_address,
      ext: addrExt.field ?? undefined,
      source: addrExt.doc?.slot_name ?? "tax_doc",
    },
    {
      label: "Bank Letter Issue Date",
      formVal: "Must be <= 180 days",
      ext: getExtracted(bankDoc)?.issue_date,
      source: bankDoc?.slot_name ?? "bank_doc",
    },
    {
      label: "Compliance Expiry Date",
      formVal: "Must not be expired",
      ext: getExtracted(compDoc)?.expiry_date,
      source: compDoc?.slot_name ?? "compliance_doc",
    },
  ];

  return (
    <div className="space-y-5">
      {/* Uploaded Documents Strip */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {documents.map((doc) => {
          const leg = doc.legibility_score ?? 0;
          const flags = doc.visual_anomaly_flags_json ?? [];
          const isLowLeg = leg > 0 && leg < 0.65;
          return (
            <div
              key={doc.doc_id}
              className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm flex flex-col justify-between"
            >
              <div>
                <div className="flex items-start justify-between gap-2 mb-2">
                  <div>
                    <span className="text-[11px] font-mono uppercase font-semibold text-slate-400">
                      {doc.slot_name}
                    </span>
                    <div className="text-sm font-semibold text-slate-900 truncate max-w-[200px]" title={doc.filename}>
                      {doc.filename}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => setPreviewDoc(doc)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-semibold bg-slate-100 hover:bg-slate-200 text-slate-700 transition-colors shrink-0"
                  >
                    <Eye className="w-3.5 h-3.5" />
                    Preview
                  </button>
                </div>

                <div className="flex flex-wrap items-center gap-1.5 mb-3">
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 border border-indigo-200 text-[11px] font-mono font-semibold">
                    <FileText className="w-3 h-3" />
                    {doc.classified_type ?? "Processing..."}
                  </span>
                  {doc.extracted_json?.signature_present === false && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 text-[11px] font-semibold">
                      Unsigned
                    </span>
                  )}
                </div>

                {doc.legibility_score !== null && (
                  <div className="mb-2">
                    <div className="flex justify-between text-[11px] mb-1">
                      <span className="text-slate-500">Legibility Score</span>
                      <span className={`font-mono font-semibold ${isLowLeg ? "text-rose-600" : "text-slate-800"}`}>
                        {Math.round(leg * 100)}%
                      </span>
                    </div>
                    <div className="w-full h-1.5 bg-slate-100 rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full ${
                          isLowLeg ? "bg-rose-500" : leg >= 0.85 ? "bg-emerald-500" : "bg-amber-500"
                        }`}
                        style={{ width: `${Math.round(leg * 100)}%` }}
                      />
                    </div>
                  </div>
                )}

                {flags.length > 0 && (
                  <div className="flex flex-wrap gap-1 mt-2">
                    {flags.map((fl) => (
                      <span
                        key={fl}
                        className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[11px] font-mono bg-amber-50 text-amber-800 border border-amber-200"
                      >
                        <AlertTriangle className="w-3 h-3" />
                        {fl}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <div className="mt-3 pt-2 border-t border-slate-100 text-[11px] font-mono text-slate-400 flex justify-between">
                <span>SHA-256: {doc.sha256_hash.slice(0, 12)}…</span>
                <span>{(doc.file_size_bytes / 1024).toFixed(1)} KB</span>
              </div>
            </div>
          );
        })}
      </div>

      {/* Side-by-Side Comparison Table */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50/70 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-bold text-slate-900">
              Side-by-Side Form vs. AI-Extracted Document Inspector
            </h3>
            <p className="text-xs text-slate-500">
              Compares submitted vendor details against Gemini multimodal extractions and verbatim document quotes.
            </p>
          </div>
          {revealedPII ? (
            <span className="inline-flex items-center gap-1.5 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800">
              <Unlock className="w-3.5 h-3.5" />
              Unmasked PII Shown · Access Logged
            </span>
          ) : piiMasked && onRevealPii ? (
            <button
              type="button"
              onClick={onRevealPii}
              disabled={revealingPii}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-60 shadow-sm"
            >
              {revealingPii ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Lock className="w-3.5 h-3.5 text-slate-500" />
              )}
              Reveal Full PII (Audited)
            </button>
          ) : null}
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-200 text-[11px] font-semibold uppercase tracking-wider text-slate-500 bg-slate-50/50">
                <th className="py-2.5 px-4">Field</th>
                <th className="py-2.5 px-4">Submitted Form Value</th>
                <th className="py-2.5 px-4">Extracted Document Value</th>
                <th className="py-2.5 px-4">Conf.</th>
                <th className="py-2.5 px-4">Verbatim Evidence Quote</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {comparisonRows.map((row) => {
                const extVal = row.ext?.value ?? null;
                const matchesCleanly =
                  extVal &&
                  row.formVal &&
                  !row.formVal.startsWith("Must ") &&
                  extVal.trim().toLowerCase() === row.formVal.trim().toLowerCase();
                return (
                  <tr key={row.label} className="hover:bg-slate-50/60">
                    <td className="py-3 px-4 font-semibold text-slate-800 whitespace-nowrap">
                      {row.label}
                      <div className="text-[10px] font-mono font-normal text-slate-400">
                        {row.source}
                      </div>
                    </td>
                    <td className="py-3 px-4 font-mono text-slate-700 max-w-xs break-words">
                      {row.formVal || "—"}
                    </td>
                    <td className="py-3 px-4 font-mono max-w-xs break-words">
                      {extVal ? (
                        <span className="inline-flex items-center gap-1.5 text-slate-900">
                          {matchesCleanly && (
                            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                          )}
                          {extVal}
                        </span>
                      ) : (
                        <span className="text-slate-400 italic">Not extracted</span>
                      )}
                    </td>
                    <td className="py-3 px-4 whitespace-nowrap">
                      {confBadge(row.ext?.confidence)}
                    </td>
                    <td className="py-3 px-4 text-slate-500 max-w-sm">
                      {row.ext?.evidence_quote ? (
                        <span className="italic">&ldquo;{row.ext.evidence_quote}&rdquo;</span>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Document Preview Modal */}
      {previewDoc && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-xl border border-slate-200 shadow-2xl w-full max-w-4xl max-h-[90vh] flex flex-col overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
              <div>
                <div className="text-sm font-bold text-slate-900">{previewDoc.filename}</div>
                <div className="text-xs text-slate-500 font-mono">
                  {previewDoc.slot_name} • {previewDoc.classified_type} • {previewDoc.mime_type}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setPreviewDoc(null)}
                className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="flex-1 bg-slate-100 p-4 overflow-auto flex items-center justify-center min-h-[500px]">
              {previewDoc.mime_type.startsWith("image/") ? (
                <img
                  src={getDocumentUrl(caseId, previewDoc.doc_id)}
                  alt={previewDoc.filename}
                  className="max-w-full max-h-[72vh] rounded shadow border border-slate-200 bg-white"
                />
              ) : (
                <iframe
                  src={getDocumentUrl(caseId, previewDoc.doc_id)}
                  title={previewDoc.filename}
                  className="w-full h-[72vh] rounded border border-slate-200 bg-white"
                />
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
