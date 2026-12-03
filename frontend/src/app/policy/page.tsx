import { BookOpenCheck, CheckCircle2, Clock, ShieldAlert } from "lucide-react";

export default function PolicyPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900 flex items-center gap-2.5">
          <BookOpenCheck className="w-6 h-6 text-slate-700" />
          Operational Policy &amp; Validation Rules
        </h1>
        <p className="text-sm text-slate-500 mt-0.5">
          Explicit thresholds resolving onboarding ambiguity — synchronized directly with deterministic Gates G1–G6 and AI Stage 4 reasoning.
        </p>
      </div>

      {/* Precedence Banner */}
      <div className="bg-slate-900 text-white rounded-xl p-5 shadow-sm">
        <div className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-1">
          Stage 5 Deterministic Precedence Hierarchy
        </div>
        <div className="text-lg font-bold tracking-tight">
          REJECTED &gt; PENDING &gt; APPROVED
        </div>
        <p className="text-xs text-slate-300 mt-1 max-w-3xl">
          Code—not the LLM—executes final state transitions. Any single Reject Trigger forces Rejected (even if fixable Pending items exist). Pending cases support up to 3 resubmissions; failing on attempt 4 escalates automatically to Rejected.
        </p>
      </div>

      {/* Jurisdictions & Checksums */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-4">
        <h2 className="text-sm font-bold text-slate-900 uppercase tracking-wider">
          1. Supported Jurisdictions &amp; Mathematical Checksums
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
          <div className="bg-slate-50 border border-slate-200 rounded-lg p-4 space-y-2">
            <div className="font-bold text-slate-900 text-sm">India (IN)</div>
            <ul className="space-y-1.5 text-slate-700 list-disc list-inside">
              <li>
                <span className="font-semibold">GSTIN:</span> 15-char syntax, state <span className="font-mono">01–38</span>, <span className="font-semibold">Mod-36 check digit</span>, embedded PAN match.
              </li>
              <li>
                <span className="font-semibold">PAN Entity Check:</span> 4th char <span className="font-mono">P</span> (Individual) on a Private Limited / Corp entity triggers <span className="font-mono text-rose-700">REJECT</span>.
              </li>
              <li>
                <span className="font-semibold">Banking:</span> 11-char <span className="font-mono">IFSC</span> (<span className="font-mono">AAAA0XXXXXX</span>) + 9–18 digit account.
              </li>
            </ul>
          </div>

          <div className="bg-slate-50 border border-slate-200 rounded-lg p-4 space-y-2">
            <div className="font-bold text-slate-900 text-sm">United States (US)</div>
            <ul className="space-y-1.5 text-slate-700 list-disc list-inside">
              <li>
                <span className="font-semibold">EIN:</span> <span className="font-mono">XX-XXXXXXX</span> + valid IRS prefix list; SSN format (<span className="font-mono">XXX-XX-XXXX</span>) blocked on corporate entities.
              </li>
              <li>
                <span className="font-semibold">ABA Routing:</span> 9 digits validated with <span className="font-semibold">ABA Mod-10 checksum</span>.
              </li>
              <li>
                <span className="font-semibold">Docs:</span> Signed IRS W-9, Bank Letter / Voided Check, COI (ACORD 25).
              </li>
            </ul>
          </div>

          <div className="bg-slate-50 border border-slate-200 rounded-lg p-4 space-y-2">
            <div className="font-bold text-slate-900 text-sm">European Union (EU)</div>
            <ul className="space-y-1.5 text-slate-700 list-disc list-inside">
              <li>
                <span className="font-semibold">Supported States:</span> <span className="font-mono">DE, FR, NL, IE, ES, IT</span>.
              </li>
              <li>
                <span className="font-semibold">EU VAT:</span> Country prefix must match declared member state &amp; national pattern.
              </li>
              <li>
                <span className="font-semibold">IBAN &amp; BIC:</span> <span className="font-semibold">ISO 13616 Mod-97-10</span> checksum + country alignment on IBAN &amp; BIC.
              </li>
            </ul>
          </div>
        </div>
      </div>

      {/* Name Matching & Freshness */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-3">
          <h2 className="text-sm font-bold text-slate-900 uppercase tracking-wider">
            2. Legal Entity Name-Matching (4 Tiers)
          </h2>
          <div className="space-y-2.5 text-xs">
            <div className="p-3 rounded-lg bg-emerald-50/70 border border-emerald-200">
              <div className="font-bold text-emerald-900">Tier 1 &amp; 2 — Normalized &amp; Minor Variants → PASS</div>
              <div className="text-emerald-800 mt-0.5">
                Standardizes <span className="font-mono">Pvt. Ltd. ↔ Private Limited</span>, <span className="font-mono">&amp; ↔ AND</span>, <span className="font-mono">Inc ↔ Incorporated</span>, and AI-verified lexical equivalents with matching Tax ID.
              </div>
            </div>
            <div className="p-3 rounded-lg bg-amber-50/70 border border-amber-200">
              <div className="font-bold text-amber-900">Tier 3 — Trade Name / DBA Bridge → PASS if corroborated, else PENDING</div>
              <div className="text-amber-800 mt-0.5">
                If bank &amp; tax docs share the corporate legal name while submission uses a Trade Name, requires a DBA registration filing or official Trade Name field.
              </div>
            </div>
            <div className="p-3 rounded-lg bg-rose-50/70 border border-rose-200">
              <div className="font-bold text-rose-900">Tier 4 — Personal or Third-Party Account → REJECTED</div>
              <div className="text-rose-800 mt-0.5">
                Corporate entities cannot settle to an individual&apos;s personal bank account or an unrelated third-party company.
              </div>
            </div>
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl shadow-sm p-5 space-y-3">
          <h2 className="text-sm font-bold text-slate-900 uppercase tracking-wider">
            3. Document Freshness Windows
          </h2>
          <div className="divide-y divide-slate-100 text-xs">
            <div className="py-2.5 flex justify-between gap-4">
              <span className="font-semibold text-slate-800">Bank Verification Letter</span>
              <span className="font-mono text-slate-700">&lt;= 180 days (6 months)</span>
            </div>
            <div className="py-2.5 flex justify-between gap-4">
              <span className="font-semibold text-slate-800">Compliance / Insurance COI</span>
              <span className="font-mono text-slate-700">Non-expired (WARN if &lt;= 30d left)</span>
            </div>
            <div className="py-2.5 flex justify-between gap-4">
              <span className="font-semibold text-slate-800">IRS Form W-9</span>
              <span className="font-mono text-slate-700">Signed + dated &lt;= 365 days</span>
            </div>
            <div className="py-2.5 flex justify-between gap-4">
              <span className="font-semibold text-slate-800">Extraction Confidence / Legibility</span>
              <span className="font-mono text-slate-700">Legibility &gt;= 0.65, Fields &gt;= 0.75</span>
            </div>
            <div className="py-2.5 flex justify-between gap-4">
              <span className="font-semibold text-rose-700">Future-Dated / Cancelled Tax Cert</span>
              <span className="font-mono font-semibold text-rose-700">Immediate REJECT (Tamper)</span>
            </div>
          </div>
        </div>
      </div>

      {/* Pending vs Rejected Decision Matrix */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="bg-white border border-amber-200 rounded-xl shadow-sm p-5">
          <div className="flex items-center gap-2 text-sm font-bold text-amber-900 mb-3">
            <Clock className="w-4 h-4 text-amber-600" />
            Pending Triggers (Fixable via Resubmission)
          </div>
          <ul className="space-y-1.5 text-xs text-slate-700 list-disc list-inside">
            <li>Missing required field or mandatory document slot</li>
            <li>Wrong document attached (e.g., invoice uploaded instead of bank letter)</li>
            <li>Low legibility (&lt; 0.65) or low extraction confidence (&lt; 0.75)</li>
            <li>Single-jurisdiction Tax ID / ABA / IBAN checksum typo</li>
            <li>Stale bank letter (&gt; 180d), expired COI, or unsigned/stale W-9</li>
            <li>Unverified Trade Name / DBA or unchanged failing file on resubmit</li>
          </ul>
        </div>

        <div className="bg-white border border-rose-200 rounded-xl shadow-sm p-5">
          <div className="flex items-center gap-2 text-sm font-bold text-rose-900 mb-3">
            <ShieldAlert className="w-4 h-4 text-rose-600" />
            Rejected Triggers (Hard Compliance / Fraud Stops)
          </div>
          <ul className="space-y-1.5 text-xs text-slate-700 list-disc list-inside">
            <li>OFAC / EU / Internal Fraud Watchlist hit (exact ID or &gt;= 0.90 fuzzy match)</li>
            <li>Duplicate bank account already active under a different legal entity</li>
            <li>Corporate entity paired with personal or unrelated third-party bank account</li>
            <li>Cross-jurisdiction conflict (e.g., India vendor with German IBAN)</li>
            <li>Cross-document Tax ID conflict or personal PAN on Pvt Ltd entity</li>
            <li>Future-dated document, tampering signal, or &gt;= 3 failed resubmissions</li>
          </ul>
        </div>
      </div>

      <div className="bg-emerald-50/70 border border-emerald-200 rounded-xl p-4 flex items-center gap-3 text-xs text-emerald-900">
        <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
        <span>
          <strong>No Silent Self-Correction:</strong> Even when an uploaded PDF has the valid ID, any discrepancy against the submitted form flags <span className="font-mono">Pending</span> rather than mutating vendor-entered records.
        </span>
      </div>
    </div>
  );
}
