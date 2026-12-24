const HERE = "http://careline.invalid";

/** Only allow redirects back into this site (blocks "//evil.com", "https://..." and what a browser would read as one of them). */
export function safeNext(value: unknown, fallback: string): string {
  if (typeof value !== "string" || !value.startsWith("/")) return fallback;
  try {
    const url = new URL(value, HERE);
    return url.origin === HERE ? url.pathname + url.search + url.hash : fallback;
  } catch {
    return fallback;
  }
}
