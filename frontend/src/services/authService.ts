/**
 * Autenticación contra el servicio identity (a través del gateway).
 * ------------------------------------------------------------
 *   POST /api/v1/auth/login            → JWT
 *   GET  /api/v1/auth/me               → datos del usuario (incluye aviso de privacidad)
 *   POST /api/v1/auth/me/privacidad    → registra la aceptación del aviso
 *   POST /api/v1/auth/logout           → revoca la sesión
 * El bloqueo tras intentos fallidos lo aplica identity (5 intentos / 15 min).
 * Por seguridad responde siempre "credenciales inválidas", sin decir si la
 * cuenta está bloqueada.
 */
import { ApiError, apiFetch, getToken, onUnauthorized, setToken } from "./apiClient";

export interface User {
  id: string;
  name: string;
  email: string;
  role: "employee" | "agent" | "supervisor";
  area: string;
  sede?: string;
  privacyAccepted: boolean;
}

export type LoginResult =
  | { ok: true; user: User; privacyAccepted: boolean }
  | { ok: false; reason: "invalid"; attemptsLeft: number }
  | { ok: false; reason: "locked"; unlockAt: number };

/** Copia del perfil durante la sesión (sessionStorage; la fuente de verdad es identity). */
const SESSION_KEY = "tsupp.session";

interface BackendUser {
  id: string;
  name: string;
  email: string;
  role: "employee" | "support_agent" | "supervisor";
  is_active: boolean;
  privacy_accepted: boolean;
}

const ROLE_MAP: Record<BackendUser["role"], User["role"]> = {
  employee: "employee",
  support_agent: "agent",
  supervisor: "supervisor",
};

const AREA_BY_ROLE: Record<User["role"], string> = {
  employee: "Cuenta institucional",
  agent: "Soporte técnico",
  supervisor: "Supervisión",
};

function readSession(): User | null {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY);
    return raw ? (JSON.parse(raw) as User) : null;
  } catch {
    return null;
  }
}

function saveSession(user: User | null) {
  try {
    if (user) sessionStorage.setItem(SESSION_KEY, JSON.stringify(user));
    else sessionStorage.removeItem(SESSION_KEY);
  } catch {
    /* sin almacenamiento */
  }
}

function toUser(me: BackendUser): User {
  const role = ROLE_MAP[me.role] ?? "employee";
  return { id: me.id, name: me.name, email: me.email, role, area: AREA_BY_ROLE[role], privacyAccepted: me.privacy_accepted };
}

/** Si el backend invalida la sesión, se borra también el perfil guardado. */
onUnauthorized(() => saveSession(null));

export async function login(email: string, password: string): Promise<LoginResult> {
  try {
    const { access_token } = await apiFetch<{ access_token: string }>("/api/v1/auth/login", {
      method: "POST",
      body: { email: email.trim(), password },
      auth: false,
    });
    setToken(access_token);
    const user = toUser(await apiFetch<BackendUser>("/api/v1/auth/me"));
    saveSession(user);
    return { ok: true, user, privacyAccepted: user.privacyAccepted };
  } catch (err) {
    setToken(null);
    if (err instanceof ApiError && (err.status === 401 || err.status === 422)) {
      return { ok: false, reason: "invalid", attemptsLeft: 3 };
    }
    if (err instanceof ApiError && err.status === 429) {
      return { ok: false, reason: "locked", unlockAt: Date.now() + 60_000 };
    }
    throw err;
  }
}

export function getCurrentUser(): User | null {
  return getToken() ? readSession() : null;
}

/** Vuelve a leer el perfil desde identity (p. ej. al recargar la página). */
export async function refreshCurrentUser(): Promise<User | null> {
  if (!getToken()) return null;
  try {
    const user = toUser(await apiFetch<BackendUser>("/api/v1/auth/me"));
    saveSession(user);
    return user;
  } catch {
    return null;
  }
}

export function logout() {
  if (getToken()) {
    // Revoca la sesión en identity; si falla, igual se cierra localmente.
    apiFetch("/api/v1/auth/logout", { method: "POST" }).catch(() => undefined);
  }
  setToken(null);
  saveSession(null);
}

export function hasAcceptedPrivacy(): boolean {
  return readSession()?.privacyAccepted ?? false;
}

export async function acceptPrivacyNotice(): Promise<void> {
  const user = toUser(await apiFetch<BackendUser>("/api/v1/auth/me/privacidad", { method: "POST" }));
  saveSession(user);
}

/** Cierra la sesión local (se usaba para "reiniciar la demo"). */
export function resetDemoState() {
  logout();
}
