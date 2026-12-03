"use client";

import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  Plus,
  RotateCcw,
  Send,
  ShieldAlert,
  Trash2,
  Webhook,
  XCircle,
} from "lucide-react";
import {
  createWebhook,
  deleteWebhook,
  fetchWebhooks,
  resetDemoWorkspace,
  testWebhook,
} from "@/lib/api";
import { useAuth } from "@/components/AuthContext";
import type { WebhookDeliveryOut, WebhookEndpointOut } from "@/lib/types";

const AVAILABLE_EVENTS = [
  "case.approved",
  "case.pending",
  "case.rejected",
  "case.resubmitted",
];

export default function SettingsPage() {
  const { user, health } = useAuth();
  const [endpoints, setEndpoints] = useState<WebhookEndpointOut[]>([]);
  const [deliveries, setDeliveries] = useState<WebhookDeliveryOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [newUrl, setNewUrl] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newSecret, setNewSecret] = useState("");
  const [selectedEvents, setSelectedEvents] = useState<string[]>([
    ...AVAILABLE_EVENTS,
  ]);
  const [creating, setCreating] = useState(false);
  const [testingId, setTestingId] = useState<string | null>(null);
  const [resetting, setResetting] = useState(false);

  const loadWebhooks = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchWebhooks();
      setEndpoints(data.endpoints);
      setDeliveries(data.deliveries);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load webhooks.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (user?.role === "ops_admin") {
      loadWebhooks();
    } else {
      setLoading(false);
    }
  }, [user]);

  if (user?.role !== "ops_admin") {
    return (
      <div className="bg-white rounded-xl border border-slate-200 p-8 text-center max-w-lg mx-auto mt-12 space-y-3">
        <ShieldAlert className="w-10 h-10 text-amber-500 mx-auto" />
        <h1 className="text-lg font-bold text-slate-900">Ops Admin Access Required</h1>
        <p className="text-sm text-slate-600">
          Your account role (<span className="font-mono">{user?.role}</span>) is
          restricted to case review. Contact an Ops Admin to configure webhooks or
          workspace settings.
        </p>
      </div>
    );
  }

  const toggleEvent = (ev: string) => {
    setSelectedEvents((prev) =>
      prev.includes(ev) ? prev.filter((item) => item !== ev) : [...prev, ev]
    );
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newUrl.trim()) return;
    if (selectedEvents.length === 0) {
      setError("Select at least one webhook event.");
      return;
    }
    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      await createWebhook({
        url: newUrl.trim(),
        description: newDesc.trim(),
        events: selectedEvents,
        signing_secret: newSecret.trim() || undefined,
      });
      setNewUrl("");
      setNewDesc("");
      setNewSecret("");
      setNotice("Webhook endpoint registered.");
      await loadWebhooks();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create webhook.");
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async (id: string) => {
    setError(null);
    setNotice(null);
    try {
      await deleteWebhook(id);
      setNotice("Webhook endpoint deleted.");
      await loadWebhooks();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete webhook.");
    }
  };

  const handleTest = async (id: string) => {
    setTestingId(id);
    setError(null);
    setNotice(null);
    try {
      const delivery = await testWebhook(id);
      setNotice(
        delivery.success
          ? `Test webhook delivered successfully (HTTP ${delivery.http_status}).`
          : `Test delivery recorded failure: ${delivery.error_message || `HTTP ${delivery.http_status}`}`
      );
      await loadWebhooks();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to dispatch test webhook.");
    } finally {
      setTestingId(null);
    }
  };

  const handleResetDemo = async () => {
    if (
      !window.confirm(
        "Reset all onboarding cases, uploaded test runs, and re-seed reference registry data? User accounts and webhooks are preserved."
      )
    ) {
      return;
    }
    setResetting(true);
    setError(null);
    setNotice(null);
    try {
      await resetDemoWorkspace();
      setNotice("Demo workspace reset and reference vendors re-seeded.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reset failed.");
    } finally {
      setResetting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          Settings, Webhooks & Integrations
        </h1>
        <p className="text-sm text-slate-500 mt-0.5">
          Manage HMAC-SHA256 signed ERP webhooks and environment runtime controls.
        </p>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {notice}
        </div>
      )}

      {/* Runtime Environment Overview */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
        <h2 className="text-sm font-semibold text-slate-900 mb-3">
          Deployment Runtime Profile
        </h2>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-slate-500">Environment</div>
            <div className="font-semibold text-slate-900 mt-0.5 font-mono">
              {health?.environment || "development"}
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-slate-500">Database</div>
            <div className="font-semibold text-slate-900 mt-0.5 uppercase">
              {health?.database_backend || "sqlite"}
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-slate-500">Object Storage</div>
            <div className="font-semibold text-slate-900 mt-0.5 uppercase">
              {health?.storage_backend || "local"}
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-slate-500">Email Transport</div>
            <div className="font-semibold text-slate-900 mt-0.5 font-mono">
              {health?.email_mode || "log_only"}
            </div>
          </div>
        </div>
      </div>

      {/* Add Webhook Endpoint */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
        <div className="flex items-center gap-2">
          <Webhook className="w-4 h-4 text-slate-700" />
          <h2 className="text-base font-semibold text-slate-900">
            Outbound Webhook Endpoints
          </h2>
        </div>

        <form onSubmit={handleCreate} className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
          <div className="md:col-span-5">
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Target URL
            </label>
            <input
              type="url"
              required
              value={newUrl}
              onChange={(e) => setNewUrl(e.target.value)}
              placeholder="https://erp.example.com/webhooks/vendorgate"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-slate-900/15"
            />
          </div>
          <div className="md:col-span-3">
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Description
            </label>
            <input
              type="text"
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              placeholder="NetSuite ERP Sync"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-slate-900/15"
            />
          </div>
          <div className="md:col-span-2">
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Signing Secret (Opt)
            </label>
            <input
              type="text"
              value={newSecret}
              onChange={(e) => setNewSecret(e.target.value)}
              placeholder="Auto-default"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-slate-900/15"
            />
          </div>
          <div className="md:col-span-2">
            <button
              type="submit"
              disabled={creating}
              className="w-full inline-flex items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
            >
              {creating ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
              Add Hook
            </button>
          </div>
          <div className="md:col-span-12 flex flex-wrap items-center gap-3 pt-1">
            <span className="text-xs font-medium text-slate-600">Subscribed events:</span>
            {AVAILABLE_EVENTS.map((ev) => (
              <label key={ev} className="inline-flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={selectedEvents.includes(ev)}
                  onChange={() => toggleEvent(ev)}
                  className="rounded border-slate-300"
                />
                <span className="font-mono">{ev}</span>
              </label>
            ))}
          </div>
        </form>

        {/* Registered Endpoints */}
        {loading ? (
          <div className="py-6 text-center text-sm text-slate-500">Loading webhooks...</div>
        ) : endpoints.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-200 p-6 text-center text-xs text-slate-500">
            No outbound webhooks configured yet. Add an HTTPS URL above to receive signed <code className="font-mono">X-VendorGate-Signature</code> events.
          </div>
        ) : (
          <div className="divide-y divide-slate-100 border border-slate-200 rounded-lg">
            {endpoints.map((ep) => (
              <div key={ep.id} className="p-3.5 flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold text-slate-900 font-mono truncate">
                      {ep.url}
                    </span>
                    <span className="text-[11px] px-2 py-0.5 rounded bg-slate-100 text-slate-600 font-mono">
                      {ep.id}
                    </span>
                  </div>
                  <div className="text-xs text-slate-500 mt-0.5">
                    {ep.description || "No description"} · Events:{" "}
                    <span className="font-mono">{ep.events.join(", ")}</span>
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => handleTest(ep.id)}
                    disabled={testingId === ep.id}
                    className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    {testingId === ep.id ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <Send className="w-3.5 h-3.5" />
                    )}
                    Send Test Event
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(ep.id)}
                    className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-100"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Recent Deliveries */}
      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden shadow-sm">
        <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-900">
            Recent Webhook Deliveries
          </h2>
          <span className="text-xs text-slate-500">Latest 30 dispatches</span>
        </div>
        {deliveries.length === 0 ? (
          <div className="p-6 text-center text-xs text-slate-500">
            No webhook deliveries recorded yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-500 uppercase tracking-wider text-[11px]">
                <tr>
                  <th className="py-2.5 px-4">Status</th>
                  <th className="py-2.5 px-4">Event</th>
                  <th className="py-2.5 px-4">Case</th>
                  <th className="py-2.5 px-4">HTTP</th>
                  <th className="py-2.5 px-4">Details</th>
                  <th className="py-2.5 px-4">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {deliveries.map((d) => (
                  <tr key={d.id}>
                    <td className="py-2.5 px-4">
                      {d.success ? (
                        <span className="inline-flex items-center gap-1 text-emerald-700 font-medium">
                          <CheckCircle2 className="w-3.5 h-3.5" /> OK
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-rose-700 font-medium">
                          <XCircle className="w-3.5 h-3.5" /> Failed
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-slate-800">{d.event_type}</td>
                    <td className="py-2.5 px-4 font-mono text-slate-600">{d.case_id || "—"}</td>
                    <td className="py-2.5 px-4 font-mono">{d.http_status ?? "—"}</td>
                    <td className="py-2.5 px-4 text-slate-600 max-w-xs truncate">
                      {d.error_message || `${d.attempt_count} attempt(s)`}
                    </td>
                    <td className="py-2.5 px-4 text-slate-500">
                      {new Date(d.delivered_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Sandbox / Demo Reset Tool (only visible when ENABLE_DEMO_TOOLS=true) */}
      {health?.demo_tools_enabled && (
        <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-5 flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-sm font-semibold text-amber-900">
              <AlertTriangle className="w-4 h-4 text-amber-600" />
              Sandbox Demo Workspace Reset
            </div>
            <p className="text-xs text-amber-800">
              Enabled via <code className="font-mono">ENABLE_DEMO_TOOLS=true</code>. Clears all test onboarding cases and restores clean seeded master registry & watchlist records.
            </p>
          </div>
          <button
            type="button"
            onClick={handleResetDemo}
            disabled={resetting}
            className="inline-flex items-center gap-2 rounded-lg border border-amber-400 bg-white px-4 py-2 text-xs font-semibold text-amber-900 hover:bg-amber-100 disabled:opacity-60"
          >
            {resetting ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <RotateCcw className="w-3.5 h-3.5" />
            )}
            Reset Demo Workspace
          </button>
        </div>
      )}
    </div>
  );
}
