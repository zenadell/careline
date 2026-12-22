/** An error answer from the CareLine backend, with a message that is safe to show. */
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    /** Field errors from a 422 answer: [{ field, message }]. */
    public fields: { field: string; message: string }[] = [],
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const FRIENDLY: Record<number, string> = {
  401: "Your session has ended. Please sign in again.",
  403: "You don't have permission to do that.",
  404: "Not found.",
  409: "That conflicts with existing data.",
  429: "Too many attempts. Please wait a moment and try again.",
};

/** Builds an ApiError from a failed fetch Response. Never throws. */
export async function toApiError(res: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    /* not JSON */
  }
  const b = body as { detail?: unknown; errors?: { field?: string; loc?: unknown[]; message?: string; msg?: string }[] } | null;
  const fields = (b?.errors ?? []).map((e) => ({
    field: String(e.field ?? (Array.isArray(e.loc) ? e.loc.slice(1).join(".") : "")),
    message: String(e.message ?? e.msg ?? "Invalid value").replace(/^Value error, /i, ""),
  }));
  const fieldText = fields.map((f) => (f.field ? `${f.field.replace(/[._]/g, " ")}: ${f.message}` : f.message)).join("; ");
  const detail = fieldText || (typeof b?.detail === "string" ? b.detail : FRIENDLY[res.status]);
  return new ApiError(res.status, detail || `Request failed (${res.status})`, fields);
}

export const errorMessage = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
