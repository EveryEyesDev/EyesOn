// Backend calls from the browser. They go to /api/... on the same domain and
// Next.js forwards them to FastAPI (next.config.ts, rewrites): the session
// cookie travels on its own, there is no need to handle it here.

export type ApiResult<T> = { ok: true; data: T } | { ok: false; status: number; message: string };

export async function send<T = null>(
  method: "GET" | "POST" | "PATCH" | "PUT" | "DELETE",
  path: string,
  body?: unknown,
): Promise<ApiResult<T>> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    return { ok: false, status: 0, message: "Il server non risponde, riprova tra poco" };
  }

  if (response.ok) {
    const data = response.status === 204 ? null : await response.json();
    return { ok: true, data: data as T };
  }
  const payload = await response.json().catch(() => null);
  return { ok: false, status: response.status, message: errorMessage(response.status, payload) };
}

function errorMessage(status: number, payload: { detail?: unknown } | null): string {
  // The backend already writes its messages in Italian, meant for the user.
  if (typeof payload?.detail === "string") return payload.detail;
  // 422: a field breaks the rules (e.g. password too short).
  if (status === 422) return "Controlla i dati inseriti";
  return "Qualcosa è andato storto, riprova";
}
