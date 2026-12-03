"use client";

import { useEffect, useState } from "react";
import { Building2, Download, RefreshCw, ShieldAlert } from "lucide-react";
import { API_BASE_URL, downloadAuthorizedFile, fetchRegistry } from "@/lib/api";
import type { RegistryResponse } from "@/lib/types";
import { JurisdictionBadge } from "@/components/StatusPill";

export default function RegistryPage() {
  const [data, setData] = useState<RegistryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const res = await fetchRegistry();
      setData(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load registry.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Vendor Master Registry &amp; Sanctions Watchlist
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Gate G5 checks every new submission against active Vendor Master bank accounts (preventing BEC/payment diversion) and watchlist entities.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() =>
              downloadAuthorizedFile(
                `${API_BASE_URL}/api/registry/export.csv`,
                "vendor_master_registry.csv"
              ).catch((err) =>
                setError(err instanceof Error ? err.message : "CSV export failed.")
              )
            }
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-medium bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 shadow-sm"
          >
            <Download className="w-4 h-4" />
            Export CSV
          </button>
          <button
            type="button"
            onClick={load}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-medium bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 shadow-sm"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">
          {error}
        </div>
      )}

      {/* Vendor Master Registry */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 bg-slate-50/70 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Building2 className="w-4 h-4 text-emerald-600" />
            <h2 className="text-sm font-bold text-slate-900">
              Active Vendor Master Registry ({data?.vendor_master_registry.length ?? 0})
            </h2>
          </div>
          <span className="text-xs text-slate-500">
            Auto-updated whenever an onboarding run reaches Approved
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50/50 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                <th className="py-3 px-4">Vendor Code</th>
                <th className="py-3 px-4">Legal Name</th>
                <th className="py-3 px-4">Jurisdiction</th>
                <th className="py-3 px-4">Tax ID</th>
                <th className="py-3 px-4">Routing / BIC</th>
                <th className="py-3 px-4">Account / IBAN</th>
                <th className="py-3 px-4">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {(data?.vendor_master_registry ?? []).map((v) => (
                <tr key={v.vendor_code} className="hover:bg-slate-50/70">
                  <td className="py-3 px-4 font-mono font-semibold text-emerald-700">
                    {v.vendor_code}
                  </td>
                  <td className="py-3 px-4 font-semibold text-slate-900">
                    {v.legal_name}
                  </td>
                  <td className="py-3 px-4">
                    <JurisdictionBadge jurisdiction={v.jurisdiction} />
                  </td>
                  <td className="py-3 px-4 font-mono text-slate-700">{v.tax_id}</td>
                  <td className="py-3 px-4 font-mono text-slate-700">
                    {v.bank_routing_code || "—"}
                  </td>
                  <td className="py-3 px-4 font-mono text-slate-700">
                    {v.iban || v.bank_account_number || "—"}
                  </td>
                  <td className="py-3 px-4">
                    <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 font-semibold">
                      {v.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Sanctions & Fraud Watchlist */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 bg-rose-50/60 flex items-center gap-2">
          <ShieldAlert className="w-4 h-4 text-rose-600" />
          <h2 className="text-sm font-bold text-slate-900">
            Sanctions &amp; Internal Fraud Watchlist ({data?.sanctions_watchlist.length ?? 0})
          </h2>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50/50 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                <th className="py-3 px-4">Entry ID</th>
                <th className="py-3 px-4">Entity &amp; Aliases</th>
                <th className="py-3 px-4">Source List</th>
                <th className="py-3 px-4">Flagged IDs</th>
                <th className="py-3 px-4">Reason</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {(data?.sanctions_watchlist ?? []).map((w) => (
                <tr key={w.entry_id} className="hover:bg-rose-50/30">
                  <td className="py-3 px-4 font-mono font-semibold text-rose-700">
                    {w.entry_id}
                  </td>
                  <td className="py-3 px-4">
                    <div className="font-semibold text-slate-900">{w.entity_name}</div>
                    {w.aliases.length > 0 && (
                      <div className="text-[11px] text-slate-500 mt-0.5">
                        Aliases: {w.aliases.join(", ")}
                      </div>
                    )}
                  </td>
                  <td className="py-3 px-4 font-mono">
                    <span className="px-2 py-0.5 rounded bg-rose-100 text-rose-800 border border-rose-200 font-semibold">
                      {w.source_list}
                    </span>
                  </td>
                  <td className="py-3 px-4 font-mono text-slate-700">
                    <div>Tax: {w.tax_id || "—"}</div>
                    <div>Acct: {w.bank_account_number || "—"}</div>
                  </td>
                  <td className="py-3 px-4 text-slate-700 max-w-md">{w.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
