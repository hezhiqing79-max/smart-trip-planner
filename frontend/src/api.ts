import type {
  Health,
  Plan,
  PlanRequest,
  PlanSummary,
  RefreshResult,
  TokenResponse,
} from "./types";

// Same-origin prefix, forwarded to process-trip by the Vite dev server or nginx.
const BASE = (import.meta.env.VITE_API_BASE ?? "/api").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** FastAPI errors are {"detail": string} or, for validation, {"detail": [{loc, msg}]}. */
function formatDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        const loc = Array.isArray(d?.loc) ? d.loc.filter((x: unknown) => x !== "body").join(".") : "";
        return loc ? `${loc}: ${d.msg}` : String(d?.msg ?? d);
      })
      .join("; ");
  }
  return JSON.stringify(detail);
}

interface Options {
  method?: string;
  body?: unknown;
  token?: string | null;
}

async function request<T>(path: string, { method = "GET", body, token }: Options = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;

  let res: Response;
  try {
    res = await fetch(BASE + path, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, "Cannot reach the API. Is the backend running on port 8000?");
  }
  if (res.status === 204) return undefined as T;

  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    /* non-JSON body, e.g. a proxy error page */
  }
  if (!res.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail;
    if (detail !== undefined) throw new ApiError(res.status, formatDetail(detail));
    if (res.status >= 500)
      throw new ApiError(res.status, "The API is not responding. Is the backend running on port 8000?");
    throw new ApiError(res.status, `${res.status} ${res.statusText}`);
  }
  return data as T;
}

export const api = {
  health: () => request<Health>("/health"),
  register: (username: string, password: string) =>
    request<{ username: string }>("/auth/register", { method: "POST", body: { username, password } }),
  login: (username: string, password: string) =>
    request<TokenResponse>("/auth/login", { method: "POST", body: { username, password } }),
  listPlans: (token: string) => request<PlanSummary[]>("/plans", { token }),
  getPlan: (token: string, id: number) => request<Plan>(`/plans/${id}`, { token }),
  createPlan: (token: string, body: PlanRequest) =>
    request<Plan>("/plans", { method: "POST", body, token }),
  refreshPlan: (token: string, id: number) =>
    request<RefreshResult>(`/plans/${id}/refresh`, { method: "POST", token }),
  deletePlan: (token: string, id: number) =>
    request<void>(`/plans/${id}`, { method: "DELETE", token }),
};
