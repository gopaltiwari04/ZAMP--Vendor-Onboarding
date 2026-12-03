import type {
  AuthResponse,
  CaseCreatedResponse,
  CaseDetailOut,
  CaseSummaryOut,
  DemoPreset,
  EmailDeliveryOut,
  HealthResponse,
  PortalResubmitInfoOut,
  PortalRunStatusOut,
  RegistryResponse,
  RevealedPIIOut,
  ReviewAction,
  UserOut,
  VendorFormPayload,
  WebhookDeliveryOut,
  WebhookEndpointOut,
} from "./types";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") || "http://localhost:8000";

const TOKEN_STORAGE_KEY = "vg_access_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (token) {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // ignore storage failures
  }
}

function authHeaders(extra?: Record<string, string>): Record<string, string> {
  const headers: Record<string, string> = { ...(extra ?? {}) };
  const tok = getStoredToken();
  if (tok) headers["Authorization"] = `Bearer ${tok}`;
  return headers;
}

async function apiFetch(input: string, init: RequestInit = {}): Promise<Response> {
  return fetch(input, {
    ...init,
    credentials: "include",
    cache: "no-store",
    headers: authHeaders(init.headers as Record<string, string> | undefined),
  });
}

async function parseError(res: Response): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data.detail === "string") return data.detail;
    if (data.detail) return JSON.stringify(data.detail);
  } catch {
    // ignore JSON parse errors
  }
  return `Request failed with HTTP ${res.status}`;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const res = await fetch(`${API_BASE_URL}/api/health`, { cache: "no-store" });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

// --- Auth ---
export async function authSignup(payload: {
  email: string;
  full_name: string;
  organization_name: string;
  password: string;
}): Promise<AuthResponse> {
  const res = await apiFetch(`${API_BASE_URL}/api/auth/signup`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseError(res));
  const data: AuthResponse = await res.json();
  setStoredToken(data.access_token);
  return data;
}

export async function authLogin(email: string, password: string): Promise<AuthResponse> {
  const res = await apiFetch(`${API_BASE_URL}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) throw new Error(await parseError(res));
  const data: AuthResponse = await res.json();
  setStoredToken(data.access_token);
  return data;
}

export async function authDemoLogin(): Promise<AuthResponse> {
  const res = await apiFetch(`${API_BASE_URL}/api/auth/demo-login`, {
    method: "POST",
  });
  if (!res.ok) throw new Error(await parseError(res));
  const data: AuthResponse = await res.json();
  setStoredToken(data.access_token);
  return data;
}

export async function authLogout(): Promise<void> {
  try {
    await apiFetch(`${API_BASE_URL}/api/auth/logout`, { method: "POST" });
  } finally {
    setStoredToken(null);
  }
}

export async function fetchMe(): Promise<UserOut | null> {
  const res = await apiFetch(`${API_BASE_URL}/api/auth/me`);
  if (res.status === 401) {
    setStoredToken(null);
    return null;
  }
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

// --- Internal Ops ---
export async function fetchCases(status?: string): Promise<CaseSummaryOut[]> {
  const url = new URL(`${API_BASE_URL}/api/cases`);
  if (status && status !== "ALL") url.searchParams.set("status", status);
  const res = await apiFetch(url.toString());
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function fetchCaseDetail(caseId: string): Promise<CaseDetailOut> {
  const res = await apiFetch(`${API_BASE_URL}/api/cases/${encodeURIComponent(caseId)}`);
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function fetchRegistry(): Promise<RegistryResponse> {
  const res = await apiFetch(`${API_BASE_URL}/api/registry`);
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function fetchDemoPresets(): Promise<DemoPreset[]> {
  const res = await apiFetch(`${API_BASE_URL}/api/demo-presets`);
  if (!res.ok) throw new Error(await parseError(res));
  const data = await res.json();
  return data.presets ?? [];
}

export async function downloadPresetFiles(
  preset: DemoPreset
): Promise<Record<string, File>> {
  const entries = Object.entries(preset.files);
  const loaded = await Promise.all(
    entries.map(async ([slot, meta]) => {
      const res = await apiFetch(`${API_BASE_URL}${meta.download_url}`);
      if (!res.ok) {
        throw new Error(`Failed to fetch demo file ${meta.filename}: ${res.status}`);
      }
      const blob = await res.blob();
      const file = new File([blob], meta.filename, { type: meta.mime_type });
      return [slot, file] as const;
    })
  );
  return Object.fromEntries(loaded);
}

export async function createOnboardingCase(
  formPayload: VendorFormPayload,
  files: Partial<Record<"tax_doc" | "bank_doc" | "compliance_doc" | "dba_doc", File | null>>
): Promise<CaseCreatedResponse> {
  const fd = new FormData();
  fd.append("form_json", JSON.stringify(formPayload));
  for (const slot of ["tax_doc", "bank_doc", "compliance_doc", "dba_doc"] as const) {
    const f = files[slot];
    if (f) fd.append(slot, f);
  }
  const res = await apiFetch(`${API_BASE_URL}/api/cases`, {
    method: "POST",
    body: fd,
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function resubmitOnboardingCase(
  caseId: string,
  formPayload: VendorFormPayload,
  files: Partial<Record<"tax_doc" | "bank_doc" | "compliance_doc" | "dba_doc", File | null>>
): Promise<CaseCreatedResponse> {
  const fd = new FormData();
  fd.append("form_json", JSON.stringify(formPayload));
  for (const slot of ["tax_doc", "bank_doc", "compliance_doc", "dba_doc"] as const) {
    const f = files[slot];
    if (f) fd.append(slot, f);
  }
  const res = await apiFetch(
    `${API_BASE_URL}/api/cases/${encodeURIComponent(caseId)}/resubmit`,
    {
      method: "POST",
      body: fd,
    }
  );
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function submitCaseReview(
  caseId: string,
  action: ReviewAction,
  rationale: string
): Promise<{ status: string; vendor_code?: string; review_source?: string }> {
  const res = await apiFetch(
    `${API_BASE_URL}/api/cases/${encodeURIComponent(caseId)}/review`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, rationale }),
    }
  );
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function revealCasePII(caseId: string): Promise<RevealedPIIOut> {
  const res = await apiFetch(
    `${API_BASE_URL}/api/cases/${encodeURIComponent(caseId)}/reveal-pii`,
    { method: "POST" }
  );
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function resendCaseEmail(caseId: string): Promise<EmailDeliveryOut> {
  const res = await apiFetch(
    `${API_BASE_URL}/api/cases/${encodeURIComponent(caseId)}/emails/resend`,
    { method: "POST" }
  );
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function downloadAuthorizedFile(url: string, filename: string): Promise<void> {
  const res = await apiFetch(url);
  if (!res.ok) throw new Error(await parseError(res));
  const blob = await res.blob();
  const objUrl = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = objUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(objUrl);
}

// --- Webhooks & Admin Tools ---
export async function fetchWebhooks(): Promise<{
  endpoints: WebhookEndpointOut[];
  deliveries: WebhookDeliveryOut[];
}> {
  const res = await apiFetch(`${API_BASE_URL}/api/webhooks`);
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function createWebhook(payload: {
  url: string;
  description: string;
  events: string[];
  signing_secret?: string;
}): Promise<WebhookEndpointOut> {
  const res = await apiFetch(`${API_BASE_URL}/api/webhooks`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function deleteWebhook(id: string): Promise<void> {
  const res = await apiFetch(`${API_BASE_URL}/api/webhooks/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
  if (!res.ok) throw new Error(await parseError(res));
}

export async function testWebhook(id: string): Promise<WebhookDeliveryOut> {
  const res = await apiFetch(`${API_BASE_URL}/api/webhooks/${encodeURIComponent(id)}/test`, {
    method: "POST",
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function resetDemoWorkspace(): Promise<void> {
  const res = await apiFetch(`${API_BASE_URL}/api/demo/reset`, { method: "POST" });
  if (!res.ok) throw new Error(await parseError(res));
}

// --- Public Vendor Portal ---
export async function portalSubmitOnboarding(
  formPayload: VendorFormPayload,
  files: Partial<Record<"tax_doc" | "bank_doc" | "compliance_doc" | "dba_doc", File | null>>
): Promise<CaseCreatedResponse> {
  const fd = new FormData();
  fd.append("form_json", JSON.stringify(formPayload));
  for (const slot of ["tax_doc", "bank_doc", "compliance_doc", "dba_doc"] as const) {
    const f = files[slot];
    if (f) fd.append(slot, f);
  }
  const res = await fetch(`${API_BASE_URL}/api/portal/submissions`, {
    method: "POST",
    body: fd,
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function portalFetchRunStatus(
  runId: string,
  streamToken: string
): Promise<PortalRunStatusOut> {
  const url = `${API_BASE_URL}/api/portal/runs/${encodeURIComponent(runId)}/status?token=${encodeURIComponent(streamToken)}`;
  const res = await fetch(url, { cache: "no-store" });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function portalGetResubmitInfo(token: string): Promise<PortalResubmitInfoOut> {
  const res = await fetch(
    `${API_BASE_URL}/api/portal/resubmit/${encodeURIComponent(token)}`,
    { cache: "no-store" }
  );
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function portalSubmitResubmission(
  token: string,
  formPayload: VendorFormPayload,
  files: Partial<Record<"tax_doc" | "bank_doc" | "compliance_doc" | "dba_doc", File | null>>
): Promise<CaseCreatedResponse> {
  const fd = new FormData();
  fd.append("form_json", JSON.stringify(formPayload));
  for (const slot of ["tax_doc", "bank_doc", "compliance_doc", "dba_doc"] as const) {
    const f = files[slot];
    if (f) fd.append(slot, f);
  }
  const res = await fetch(
    `${API_BASE_URL}/api/portal/resubmit/${encodeURIComponent(token)}`,
    {
      method: "POST",
      body: fd,
    }
  );
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export function getDocumentUrl(caseId: string, docId: string): string {
  const base = `${API_BASE_URL}/api/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(docId)}`;
  const tok = getStoredToken();
  return tok ? `${base}?token=${encodeURIComponent(tok)}` : base;
}

export function getRunStreamUrl(runId: string, afterEventId = 0): string {
  const url = new URL(`${API_BASE_URL}/api/runs/${encodeURIComponent(runId)}/stream`);
  if (afterEventId > 0) url.searchParams.set("after_event_id", String(afterEventId));
  const tok = getStoredToken();
  if (tok) url.searchParams.set("token", tok);
  return url.toString();
}

export function getPortalStreamUrl(runId: string, streamToken: string): string {
  const url = new URL(`${API_BASE_URL}/api/portal/runs/${encodeURIComponent(runId)}/stream`);
  url.searchParams.set("token", streamToken);
  return url.toString();
}
