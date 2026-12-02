export class HttpError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly details?: unknown
  ) {
    super(message);
  }
}

export function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

export async function readJsonBody<T extends Record<string, unknown>>(req: Request): Promise<T> {
  let parsed: unknown;
  try {
    parsed = await req.json();
  } catch {
    throw new HttpError(400, "INVALID_JSON", "Request body must be valid JSON.");
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new HttpError(400, "INVALID_BODY", "Request body must be a JSON object.");
  }
  return parsed as T;
}

export function requireString(obj: Record<string, unknown>, key: string, maxLen = 512): string {
  const val = obj[key];
  if (typeof val !== "string" || val.trim().length === 0) {
    throw new HttpError(400, "VALIDATION_ERROR", `Field '${key}' must be a non-empty string.`);
  }
  if (val.length > maxLen) {
    throw new HttpError(400, "VALIDATION_ERROR", `Field '${key}' exceeds max length (${maxLen}).`);
  }
  return val.trim();
}

export function optionalString(obj: Record<string, unknown>, key: string): string | null {
  const val = obj[key];
  if (val === undefined || val === null || val === "") return null;
  if (typeof val !== "string") {
    throw new HttpError(400, "VALIDATION_ERROR", `Field '${key}' must be a string or null.`);
  }
  return val.trim();
}
