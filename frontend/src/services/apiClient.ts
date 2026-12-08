/**
 * Cliente HTTP hacia el gateway de TSupp (/api/v1/...).
 * ------------------------------------------------------------
 * - En Docker, el frontend y la API comparten origen (el gateway), así que
 *   las rutas son relativas: /api/v1/...
 * - En desarrollo (`npm run dev`), Vite redirige /api al gateway
 *   (ver vite.config.ts → TSUPP_GATEWAY_URL).
 * - El único dato que se guarda en el navegador es el token de sesión, en
 *   sessionStorage (se borra al cerrar el navegador). Todo lo demás vive en
 *   los servicios del backend.
 */

const TOKEN_KEY = "tsupp.token";
const API_BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;
  detail: unknown;
  code?: string;

  constructor(status: number, detail: unknown, message?: string, code?: string) {
    super(message ?? (typeof detail === "string" ? detail : `Error ${status}`));
    this.status = status;
    this.detail = detail;
    this.code = code;
  }
}

// --- Token (sessionStorage: se borra al cerrar el navegador) ---
export function getToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null) {
  try {
    if (token) sessionStorage.setItem(TOKEN_KEY, token);
    else sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    /* sin almacenamiento */
  }
}

/** Se llama cuando el backend responde 401 (sesión vencida o revocada). */
const unauthorizedListeners = new Set<() => void>();
export function onUnauthorized(listener: () => void) {
  unauthorizedListeners.add(listener);
  return () => {
    unauthorizedListeners.delete(listener);
  };
}

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  /** false para endpoints públicos (login). */
  auth?: boolean;
  signal?: AbortSignal;
}

async function parse(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function fail(response: Response, data: unknown, auth: boolean): never {
  if (response.status === 401 && auth) {
    setToken(null);
    unauthorizedListeners.forEach((listener) => listener());
  }
  const body = data as { detail?: unknown; error?: { message?: string; code?: string } } | null;
  throw new ApiError(response.status, body?.detail ?? data, body?.error?.message, body?.error?.code);
}

function authHeaders(auth: boolean): Record<string, string> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const token = auth ? getToken() : null;
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, auth = true, signal } = options;
  const headers = authHeaders(auth);
  if (body !== undefined) headers["Content-Type"] = "application/json";

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiError(0, "No se pudo conectar con el servidor de TSupp.");
  }
  const data = await parse(response);
  if (!response.ok) fail(response, data, auth);
  return data as T;
}

/** Sube archivos como multipart/form-data (campo "files"). */
export async function apiUpload<T>(path: string, files: readonly File[]): Promise<T> {
  const form = new FormData();
  files.forEach((file) => form.append("files", file, file.name));
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { method: "POST", headers: authHeaders(true), body: form });
  } catch {
    throw new ApiError(0, "No se pudo conectar con el servidor de TSupp.");
  }
  const data = await parse(response);
  if (!response.ok) fail(response, data, true);
  return data as T;
}

/** Envía un formulario multipart arbitrario (p. ej. archivo + campos). */
export async function apiForm<T>(path: string, form: FormData): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { method: "POST", headers: authHeaders(true), body: form });
  } catch {
    throw new ApiError(0, "No se pudo conectar con el servidor de TSupp.");
  }
  const data = await parse(response);
  if (!response.ok) fail(response, data, true);
  return data as T;
}

/** Descarga un adjunto protegido (requiere el token) y lo abre en una pestaña nueva. */
export async function openProtectedFile(url: string, filename: string): Promise<void> {
  const response = await fetch(`${API_BASE}${url}`, { headers: authHeaders(true) });
  if (!response.ok) fail(response, await parse(response), true);
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.target = "_blank";
  link.rel = "noopener";
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
}

/** Mensaje legible para mostrar en pantalla a partir de un error de la API. */
export function errorMessage(error: unknown, fallback = "No se pudo completar la acción. Inténtalo de nuevo."): string {
  if (error instanceof ApiError) {
    if (error.status === 0) return error.message;
    if (error.status === 503) return "Un servicio de TSupp no está disponible en este momento. Inténtalo en unos minutos.";
    if (error.status === 409) return "La acción no es válida en el estado actual del ticket. Actualiza la página.";
    if (error.status === 413) return "Los archivos superan el tamaño o la cantidad permitidos.";
    if (error.status === 422) return "Revisa los datos capturados.";
  }
  return fallback;
}
