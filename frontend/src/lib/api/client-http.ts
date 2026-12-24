/**
 * Browser-side calls to the backend, through the Next.js proxy at /api
 * (see rewrites in next.config.ts). Same origin, so the httpOnly session
 * cookie travels automatically; every change also sends the CSRF token.
 */
import { toApiError } from "./errors";

function csrf(path: string): string {
  // Mothers and their family have their own sign-in, separate from the clinic's.
  const portal = /^\/(mother|family)\//.exec(path)?.[1];
  const m = document.cookie.match(new RegExp(`(?:^|; )careline_${portal ? `${portal}_` : ""}csrf=([^;]+)`));
  return m ? decodeURIComponent(m[1]) : "";
}

export async function call<T>(method: "GET" | "POST" | "PUT" | "PATCH", path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { accept: "application/json" };
  if (body !== undefined) headers["content-type"] = "application/json";
  if (method !== "GET") headers["x-csrf-token"] = csrf(path);
  const res = await fetch(`/api/v1${path}`, {
    method,
    headers,
    credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw await toApiError(res);
  return (await res.json()) as T;
}
