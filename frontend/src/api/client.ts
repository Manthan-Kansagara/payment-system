export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

// The redirect checkout leaves this page, so the demo token must survive a reload.
// The real auth system keeps tokens in memory and uses an httpOnly refresh cookie.
const TOKEN = "shop-token";

export const hasToken = () => sessionStorage.getItem(TOKEN) !== null;

export function setToken(token: string | null) {
  if (token) sessionStorage.setItem(TOKEN, token);
  else sessionStorage.removeItem(TOKEN);
}

export async function api<T = void>(
  method: "GET" | "POST",
  path: string,
  body?: unknown,
  extra: Record<string, string> = {},
): Promise<T> {
  const headers: Record<string, string> = { ...extra };
  const token = sessionStorage.getItem(TOKEN);
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "offline", "Cannot reach the shop. Check your connection");
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new ApiError(
      response.status,
      data?.code ?? "unknown",
      data?.message ??
        (response.status === 429
          ? "Too many tries at once. Wait a few seconds"
          : "Something went wrong. Try again"),
    );
  }
  const text = await response.text();
  return (text ? JSON.parse(text) : undefined) as T;
}
