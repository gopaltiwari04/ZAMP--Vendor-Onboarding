"use client";

import { useState } from "react";
import {
  CheckCircle2,
  Loader2,
  Lock,
  Mail,
  Send,
  ShieldAlert,
} from "lucide-react";
import { resendCaseEmail } from "@/lib/api";
import type {
  EmailDeliveryOut,
  InternalEscalationAlert,
  OutboundEmailDraft,
} from "@/lib/types";

interface CommsSplitViewProps {
  caseId: string;
  decision: string | null;
  vendorEmail: OutboundEmailDraft | null;
  internalAlert: InternalEscalationAlert | null;
  emailDeliveries?: EmailDeliveryOut[];
  onEmailResent?: () => Promise<unknown> | void;
}

function deliveryStatusBadge(d: EmailDeliveryOut | undefined) {
  if (!d) {
    return (
      <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-white border border-slate-200 text-slate-600">
        Draft Only
      </span>
    );
  }
  if (d.status === "sent") {
    return (
      <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-700">
        Sent via {d.provider}
      </span>
    );
  }
  if (d.status === "logged") {
    return (
      <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-700">
        Logged Only
      </span>
    );
  }
  return (
    <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-rose-50 border border-rose-200 text-rose-700">
      Delivery Failed
    </span>
  );
}

export function CommsSplitView({
  caseId,
  decision,
  vendorEmail,
  internalAlert,
  emailDeliveries = [],
  onEmailResent,
}: CommsSplitViewProps) {
  const [resending, setResending] = useState(false);
  const [resendMsg, setResendMsg] = useState<string | null>(null);
  const [resendErr, setResendErr] = useState<string | null>(null);

  const vendorDeliveries = emailDeliveries.filter(
    (d) => d.email_type !== "internal_alert"
  );
  const latestVendorDelivery = vendorDeliveries[0];

  const handleResend = async () => {
    setResending(true);
    setResendMsg(null);
    setResendErr(null);
    try {
      const res = await resendCaseEmail(caseId);
      setResendMsg(
        `Email dispatched (${res.status} via ${res.provider}) to ${res.recipient}.`
      );
      if (onEmailResent) await onEmailResent();
    } catch (err) {
      setResendErr(err instanceof Error ? err.message : "Failed to resend email.");
    } finally {
      setResending(false);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
      {/* Left: Vendor-Facing Outbound Email */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden flex flex-col">
        <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50/70 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Mail className="w-4 h-4 text-slate-600" />
            <h3 className="text-sm font-bold text-slate-900">
              Vendor-Facing Outbound Email
            </h3>
          </div>
          <div className="flex items-center gap-2">
            {deliveryStatusBadge(latestVendorDelivery)}
            {vendorEmail && (
              <button
                type="button"
                onClick={handleResend}
                disabled={resending}
                className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-60"
              >
                {resending ? (
                  <Loader2 className="w-3 h-3 animate-spin" />
                ) : (
                  <Send className="w-3 h-3" />
                )}
                Resend
              </button>
            )}
          </div>
        </div>

        {resendMsg && (
          <div className="mx-5 mt-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
            {resendMsg}
          </div>
        )}
        {resendErr && (
          <div className="mx-5 mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
            {resendErr}
          </div>
        )}

        {vendorEmail ? (
          <div className="p-5 space-y-4 flex-1">
            <div className="space-y-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg p-3">
              <div>
                <span className="font-semibold text-slate-500">To: </span>
                <span className="font-mono text-slate-800">{vendorEmail.to_email}</span>
              </div>
              <div>
                <span className="font-semibold text-slate-500">Subject: </span>
                <span className="font-semibold text-slate-900">{vendorEmail.subject}</span>
              </div>
            </div>

            <div className="text-sm text-slate-700 whitespace-pre-wrap leading-relaxed bg-white border border-slate-100 rounded-lg p-3">
              {vendorEmail.body_markdown}
            </div>

            {vendorEmail.action_items && vendorEmail.action_items.length > 0 && (
              <div className="bg-amber-50/70 border border-amber-200 rounded-lg p-3.5">
                <div className="text-xs font-bold text-amber-900 uppercase tracking-wider mb-2">
                  Itemized Remediation Checklist
                </div>
                <ul className="space-y-1.5 text-xs text-amber-950 list-disc list-inside">
                  {vendorEmail.action_items.map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              </div>
            )}

            {emailDeliveries.length > 0 && (
              <div className="pt-3 border-t border-slate-100 space-y-1.5">
                <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                  Delivery Audit Log ({emailDeliveries.length})
                </div>
                <div className="space-y-1">
                  {emailDeliveries.slice(0, 5).map((d) => (
                    <div
                      key={d.id}
                      className="flex flex-wrap items-center justify-between gap-2 text-[11px] rounded border border-slate-100 bg-slate-50 px-2.5 py-1.5"
                    >
                      <span className="font-mono text-slate-700">
                        {d.email_type} → {d.recipient}
                      </span>
                      <span className="text-slate-500">
                        {d.status} ({d.provider}) ·{" "}
                        {new Date(d.sent_at).toLocaleTimeString()}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="p-6 text-xs text-slate-400 italic">
            Waiting for Stage 6 outbound communication draft...
          </div>
        )}
      </div>

      {/* Right: Internal Procurement / Fraud Escalation Alert */}
      <div
        className={`border rounded-xl shadow-sm overflow-hidden flex flex-col ${
          internalAlert
            ? "bg-rose-50/40 border-rose-200"
            : "bg-white border-slate-200"
        }`}
      >
        <div
          className={`px-5 py-3.5 border-b flex items-center justify-between ${
            internalAlert
              ? "border-rose-200 bg-rose-50"
              : "border-slate-200 bg-slate-50/70"
          }`}
        >
          <div className="flex items-center gap-2">
            {internalAlert ? (
              <ShieldAlert className="w-4 h-4 text-rose-600" />
            ) : (
              <CheckCircle2 className="w-4 h-4 text-emerald-600" />
            )}
            <h3 className="text-sm font-bold text-slate-900">
              Internal Procurement &amp; Risk Escalation
            </h3>
          </div>
          {internalAlert && (
            <span className="text-[11px] font-bold px-2 py-0.5 rounded bg-rose-600 text-white">
              {internalAlert.severity} ALERT
            </span>
          )}
        </div>

        {internalAlert ? (
          <div className="p-5 space-y-4 flex-1">
            <div className="bg-slate-900 text-slate-100 rounded-lg p-3 text-xs flex items-start gap-2.5">
              <Lock className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
              <div>
                <div className="font-bold text-white">Anti-Tipping-Off Policy Applied</div>
                <div className="text-slate-300 mt-0.5">
                  The vendor email on the left intentionally withholds internal watchlist hits, duplicate bank collisions, and fraud heuristics while this dossier preserves full forensic proof for Procurement Risk Ops.
                </div>
              </div>
            </div>

            <div className="bg-white border border-rose-200 rounded-lg p-3.5 space-y-2.5 text-xs">
              <div>
                <span className="font-semibold text-slate-500">Alert Subject: </span>
                <span className="font-bold text-rose-900">{internalAlert.subject}</span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {internalAlert.trigger_codes.map((c) => (
                  <span
                    key={c}
                    className="px-2 py-0.5 rounded bg-rose-100 text-rose-800 border border-rose-200 font-mono font-semibold text-[11px]"
                  >
                    {c}
                  </span>
                ))}
              </div>
              <div>
                <div className="font-semibold text-slate-700 mb-1">Forensic Summary</div>
                <p className="text-slate-800 leading-relaxed">{internalAlert.forensic_summary}</p>
              </div>
              <div className="pt-2 border-t border-rose-100">
                <div className="font-semibold text-slate-700 mb-0.5">Recommended Action</div>
                <p className="text-rose-900 font-medium">{internalAlert.recommended_action}</p>
              </div>
            </div>
          </div>
        ) : (
          <div className="p-6 flex flex-col justify-center items-start gap-2 text-xs text-slate-600">
            <div className="font-semibold text-slate-800">
              {decision === "Approved"
                ? "Vendor Activated — No Fraud Escalation Required"
                : decision === "Pending"
                ? "Awaiting Vendor Remediation — No Fraud Hard-Stop Triggered"
                : "Pending Stage 6 Completion"}
            </div>
            <p className="text-slate-500 leading-relaxed">
              Internal forensic escalation alerts are generated automatically when a submission hits a hard compliance or payment-fraud trigger (sanctions match, duplicate bank account, identity tampering, or severe beneficiary mismatch).
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
