/**
 * Server-side calls to the backend (used by pages while they render).
 *
 * The browser's session cookie is forwarded so the backend knows who is asking.
 * Pages call the backend directly (CARELINE_API_URL), not through the /api proxy.
 */
import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";
import { ApiError, toApiError } from "./errors";

/** Where the backend runs. Server-only setting; defaults to the local dev backend. */
const BACKEND = process.env.CARELINE_API_URL ?? "http://127.0.0.1:8000";

const FORWARDED = ["careline_session", "careline_csrf", "careline_mother_session", "careline_mother_csrf", "careline_family_session", "careline_family_csrf"];

type Opts = { portal: "hospital" | "mother" | "family" | "admin"; allow404?: boolean };

async function backendFetch(path: string, opts: Opts): Promise<Response | null> {
  const jar = await cookies();
  const cookie = FORWARDED.map((n) => (jar.get(n) ? `${n}=${jar.get(n)!.value}` : "")).filter(Boolean).join("; ");
  const ua = (await headers()).get("user-agent") ?? "";
  const res = await fetch(`${BACKEND}/api/v1${path}`, {
    headers: { cookie, accept: "application/json", "user-agent": ua },
    cache: "no-store",
  });
  if (res.ok) return res;

  const err = await toApiError(res);
  const login = opts.portal === "hospital" ? "/login" : `/${opts.portal}/login`;
  // Not signed in, session expired, MFA still pending, or a password change is due → sign-in page.
  if (res.status === 401) redirect(`${login}?reason=${encodeURIComponent(err.message)}`);
  if (res.status === 403 && /password change/i.test(err.message)) redirect(`${login}?step=password`);
  // Signed in to the other portal (e.g. a mother's session on a hospital page), or lost facility access.
  if (res.status === 403 && /facility|administrator|admin|portal only/i.test(err.message)) {
    const reason = /portal only/i.test(err.message) ? "Please sign in to continue." : err.message;
    redirect(`${login}?reason=${encodeURIComponent(reason)}`);
  }
  if (res.status === 404 && opts.allow404) return null;
  throw new ApiError(res.status, err.message, err.fields);
}

export async function backendGet<T>(path: string, opts: Opts = { portal: "hospital" }): Promise<T> {
  const res = await backendFetch(path, opts);
  return (res ? await res.json() : null) as T;
}

/** One page of a list endpoint that supports limit/offset; the backend sends the full count in X-Total-Count. */
export async function backendPage<T>(path: string, page: number, pageSize: number, opts: Opts = { portal: "hospital" }): Promise<{ rows: T[]; total: number }> {
  const sep = path.includes("?") ? "&" : "?";
  const res = await backendFetch(`${path}${sep}limit=${pageSize}&offset=${(page - 1) * pageSize}`, opts);
  const rows = (res ? await res.json() : []) as T[];
  const total = Number(res?.headers.get("x-total-count"));
  return { rows, total: Number.isFinite(total) ? total : rows.length };
}
