/**
 * Notificaciones y preferencias (servicio tickets) y derechos ARCO (servicio identity).
 * ------------------------------------------------------------
 * FR-14: el empleado recibe un aviso cada vez que su ticket cambia de estado
 * o recibe una respuesta. Los avisos los genera el servicio tickets.
 */
import { apiFetch } from "./apiClient";

export type NotificationType = "estado" | "respuesta" | "resuelto" | "aviso_global";

export interface AppNotification {
  id: string;
  type: NotificationType;
  tag: string;          // ej. "TI / Redes"
  title: string;
  ticketId?: string;    // se resalta dentro del título
  body: string;
  quote?: string;       // fragmento del mensaje del técnico
  domain?: "ti" | "edificio"; // para filtrar por dominio
  at: string;
  read: boolean;
}

export const TYPE_LABEL: Record<NotificationType, string> = {
  estado: "Cambios de estado",
  respuesta: "Respuestas técnicas",
  resuelto: "Tickets resueltos",
  aviso_global: "Avisos generales",
};

/** Copia en memoria para el contador de la campana (se actualiza al consultar la API). */
let cache: AppNotification[] = [];

function changed() {
  // Avisa a la barra inferior y a la campana para actualizar el contador.
  window.dispatchEvent(new Event("notifications-changed"));
}

export async function getNotifications(): Promise<AppNotification[]> {
  cache = await apiFetch<AppNotification[]>("/api/v1/notificaciones");
  changed();
  return [...cache];
}

/** Se usa para el punto rojo de la campana (sin esperar). */
export function unreadCount(): number {
  return cache.filter((n) => !n.read).length;
}

/** Actualiza el contador en segundo plano (p. ej. al cargar el menú). */
export function refreshUnread(): void {
  getNotifications().catch(() => undefined);
}

export function markRead(id: string) {
  cache = cache.map((n) => (n.id === id ? { ...n, read: true } : n));
  changed();
  apiFetch(`/api/v1/notificaciones/${encodeURIComponent(id)}/leida`, { method: "POST" }).catch(() => undefined);
}

export function markAllRead() {
  cache = cache.map((n) => ({ ...n, read: true }));
  changed();
  apiFetch("/api/v1/notificaciones/leer-todas", { method: "POST" }).catch(() => undefined);
}

// ---------------- Preferencias ----------------

export interface Preferences {
  emailCopy: boolean;
  push: boolean;
  /** Recordatorios cuando un ticket espera tu respuesta (versión web). */
  reminders: boolean;
}

const DEFAULT_PREFS: Preferences = { emailCopy: true, push: false, reminders: true };
let prefsCache: Preferences = DEFAULT_PREFS;

/** Valor actual en memoria (para el primer render); `loadPreferences` lo trae del servidor. */
export function getPreferences(): Preferences {
  return prefsCache;
}

export async function loadPreferences(): Promise<Preferences> {
  prefsCache = { ...DEFAULT_PREFS, ...(await apiFetch<Preferences>("/api/v1/notificaciones/preferencias")) };
  return prefsCache;
}

export function savePreferences(prefs: Preferences) {
  prefsCache = prefs;
  apiFetch("/api/v1/notificaciones/preferencias", { method: "PUT", body: prefs }).catch(() => undefined);
}

/**
 * Pide permiso al navegador para mostrar notificaciones.
 * Las notificaciones push reales necesitan el backend; esto solo pide el permiso.
 */
export async function requestPushPermission(): Promise<"granted" | "denied" | "unsupported"> {
  if (!("Notification" in window)) return "unsupported";
  if (Notification.permission === "granted") return "granted";
  if (Notification.permission === "denied") return "denied";
  const result = await Notification.requestPermission();
  return result === "granted" ? "granted" : "denied";
}

// ---------------- Derechos ARCO ----------------

export type ArcoRight = "acceso" | "rectificacion" | "cancelacion" | "oposicion";

export const ARCO_LABEL: Record<ArcoRight, { title: string; help: string }> = {
  acceso: { title: "Acceso", help: "Conocer qué datos tuyos tiene el sistema." },
  rectificacion: { title: "Rectificación", help: "Corregir datos incorrectos o incompletos." },
  cancelacion: { title: "Cancelación", help: "Pedir que se eliminen tus datos." },
  oposicion: { title: "Oposición", help: "Oponerte a un uso específico de tus datos." },
};

/** Registra la solicitud ARCO en identity; devuelve el folio. La atiende la Unidad de Transparencia. */
export async function submitArcoRequest(right: ArcoRight, detail: string): Promise<string> {
  const result = await apiFetch<{ folio: string }>("/api/v1/privacidad/arco", {
    method: "POST",
    body: { right, detail: detail.trim() },
  });
  return result.folio;
}
