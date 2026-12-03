"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BookOpenCheck,
  Check,
  Copy,
  Database,
  ExternalLink,
  FilePlus2,
  LayoutDashboard,
  Loader2,
  LogOut,
  Settings,
  ShieldCheck,
} from "lucide-react";
import { useAuth } from "@/components/AuthContext";

const NAV_ITEMS = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard, adminOnly: false },
  { href: "/submit", label: "New Onboarding", icon: FilePlus2, adminOnly: false },
  { href: "/registry", label: "Registry & Watchlist", icon: Database, adminOnly: false },
  { href: "/policy", label: "Policy & Rules", icon: BookOpenCheck, adminOnly: false },
  { href: "/settings", label: "Settings & Webhooks", icon: Settings, adminOnly: true },
];

function isPublicPath(pathname: string): boolean {
  return (
    pathname === "/login" ||
    pathname === "/signup" ||
    pathname.startsWith("/portal")
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, loading, health, healthErr, logout } = useAuth();
  const [copiedPortalLink, setCopiedPortalLink] = useState(false);

  const publicRoute = isPublicPath(pathname);

  useEffect(() => {
    if (!publicRoute && !loading && !user) {
      const nextParam = pathname && pathname !== "/" ? `?next=${encodeURIComponent(pathname)}` : "";
      router.replace(`/login${nextParam}`);
    }
  }, [publicRoute, loading, user, pathname, router]);

  if (publicRoute) {
    return <>{children}</>;
  }

  if (loading || !user) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F8FAFC] text-slate-700">
        <div className="flex flex-col items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-slate-900 text-white flex items-center justify-center shadow-sm">
            <Loader2 className="w-5 h-5 animate-spin" />
          </div>
          <div className="text-sm font-medium text-slate-600">
            {loading ? "Verifying session..." : "Redirecting to sign in..."}
          </div>
        </div>
      </div>
    );
  }

  const handleCopyPortalLink = async () => {
    const portalUrl = `${window.location.origin}/portal/apply`;
    try {
      await navigator.clipboard.writeText(portalUrl);
      setCopiedPortalLink(true);
      setTimeout(() => setCopiedPortalLink(false), 2000);
    } catch {
      window.prompt("Copy public vendor intake link:", portalUrl);
    }
  };

  const handleLogout = async () => {
    await logout();
    router.replace("/login");
  };

  const visibleNav = NAV_ITEMS.filter(
    (item) => !item.adminOnly || user.role === "ops_admin"
  );

  return (
    <div className="min-h-screen flex bg-[#F8FAFC] text-slate-900">
      {/* Slim persistent left sidebar */}
      <aside className="w-64 shrink-0 bg-white border-r border-slate-200 flex flex-col justify-between sticky top-0 h-screen">
        <div className="overflow-y-auto">
          <div className="px-5 py-5 border-b border-slate-100 flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-slate-900 text-white flex items-center justify-center shadow-sm">
              <ShieldCheck className="w-5 h-5" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight text-slate-900">
                VendorGate Ops
              </div>
              <div className="text-[11px] font-medium text-slate-500">
                B2B Compliance Engine
              </div>
            </div>
          </div>

          <nav className="p-3 space-y-1">
            {visibleNav.map((item) => {
              const Icon = item.icon;
              const isActive =
                item.href === "/"
                  ? pathname === "/" || pathname.startsWith("/cases")
                  : pathname.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                    isActive
                      ? "bg-slate-900 text-white shadow-sm"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </nav>

          {/* Public Vendor Portal quick share */}
          <div className="px-3 pt-2 pb-3">
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Vendor Self-Service
                </span>
                <Link
                  href="/portal/apply"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-[11px] font-medium text-blue-600 hover:text-blue-700 inline-flex items-center gap-1"
                  title="Open Vendor Portal in new tab"
                >
                  Open
                  <ExternalLink className="w-3 h-3" />
                </Link>
              </div>
              <button
                type="button"
                onClick={handleCopyPortalLink}
                className="w-full flex items-center justify-center gap-1.5 rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 transition-colors"
              >
                {copiedPortalLink ? (
                  <>
                    <Check className="w-3.5 h-3.5 text-emerald-600" />
                    <span className="text-emerald-700">Portal Link Copied!</span>
                  </>
                ) : (
                  <>
                    <Copy className="w-3.5 h-3.5 text-slate-500" />
                    <span>Copy Vendor Intake Link</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </div>

        {/* Engine Status + User Profile Footer */}
        <div className="p-3 border-t border-slate-100 space-y-2.5 bg-white">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-700 flex items-center gap-1.5">
                <Activity className="w-3.5 h-3.5 text-slate-500" />
                Engine Status
              </span>
              {health ? (
                <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700">
                  <span className="w-2 h-2 rounded-full bg-emerald-500" />
                  Online
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 text-[11px] font-medium text-rose-700">
                  <span className="w-2 h-2 rounded-full bg-rose-500" />
                  Offline
                </span>
              )}
            </div>

            {health ? (
              <div className="text-[11px] text-slate-600 space-y-0.5 pt-1 border-t border-slate-200/70">
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">Model:</span>
                  <span className="font-mono text-slate-800 truncate">
                    {health.gemini_model}
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">DB / Store:</span>
                  <span className="font-medium text-slate-800">
                    {health.database_backend === "postgres" ? "Postgres" : "SQLite"} /{" "}
                    {health.storage_backend === "s3" ? "S3" : "Local"}
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500">Email Mode:</span>
                  <span className="font-mono text-slate-800">
                    {health.email_mode ?? "log_only"}
                  </span>
                </div>
              </div>
            ) : (
              <p className="text-[11px] text-rose-600 leading-snug pt-1">
                {healthErr || "Connecting to FastAPI..."}
              </p>
            )}
          </div>

          <div className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 flex items-center justify-between gap-2">
            <div className="min-w-0">
              <div className="text-xs font-semibold text-slate-900 truncate">
                {user.full_name}
              </div>
              <div className="text-[10px] text-slate-500 truncate">
                {user.role === "ops_admin" ? "Ops Admin" : "Reviewer"} · {user.email}
              </div>
            </div>
            <button
              type="button"
              onClick={handleLogout}
              title="Sign Out"
              className="p-1.5 rounded-md text-slate-500 hover:text-rose-600 hover:bg-rose-50 transition-colors shrink-0"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 min-w-0">
        <div className="max-w-7xl mx-auto px-6 py-6">{children}</div>
      </main>
    </div>
  );
}
