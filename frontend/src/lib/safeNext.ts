/** Only allow redirects back into this site (blocks "//evil.com" and "https://..."). */
export function safeNext(value: unknown, fallback: string): string {
  return typeof value === "string" && value.startsWith("/") && !value.startsWith("//") && !value.startsWith("/\\") ? value : fallback;
}
