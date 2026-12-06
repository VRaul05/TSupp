/**
 * Solicitudes y tickets del empleado.
 * ------------------------------------------------------------
 * Consume el servicio `tickets` (vía gateway, /api/v1). Los catálogos, tipos
 * y ayudantes de presentación se quedan aquí; los datos viven en el backend.
 */
import { ApiError, apiFetch, apiUpload } from "./apiClient";

// ---------------- Catálogos ----------------

export type CategoryId = "ti" | "edificio" | "otro";

export interface Category {
  id: CategoryId;
  title: string;
  description: string;
}

export const CATEGORIES: Category[] = [
  {
    id: "ti",
    title: "Tecnología / TI",
    description:
      "Computadoras, red Wi-Fi, software institucional, cuentas y acceso, o impresoras.",
  },
  {
    id: "edificio",
    title: "Edificio / Instalaciones",
    description:
      "Iluminación, salones, mobiliario, climatización, fontanería, cerraduras o accesos físicos.",
  },
  {
    id: "otro",
    title: "Otro / No estoy seguro",
    description: "Un supervisor clasificará tu solicitud manualmente.",
  },
];

/** Los íconos se eligen en la pantalla (ver SubcategorySelect). */
export interface Subcategory {
  id: string;
  label: string;
}

export const SUBCATEGORIES: Record<Exclude<CategoryId, "otro">, Subcategory[]> = {
  ti: [
    { id: "red", label: "Red / Wi-Fi" },
    { id: "computadora", label: "Computadora" },
    { id: "software", label: "Software" },
    { id: "cuenta", label: "Cuenta y contraseña" },
    { id: "impresora", label: "Impresora" },
    { id: "vpn", label: "VPN y acceso remoto" },
  ],
  edificio: [
    { id: "iluminacion", label: "Iluminación / eléctrico" },
    { id: "climatizacion", label: "Aire acondicionado / clima" },
    { id: "plomeria", label: "Plomería / fontanería" },
    { id: "mobiliario", label: "Mobiliario" },
    { id: "cerraduras", label: "Cerraduras y accesos" },
    { id: "salones", label: "Salones / espacios" },
    { id: "limpieza", label: "Limpieza y mantenimiento general" },
  ],
};

export const SINCE_OPTIONS = [
  "Hace unos minutos",
  "Hoy",
  "Ayer",
  "Esta semana",
  "Hace más de una semana",
] as const;

export type Scope = "individual" | "area" | "unknown";

export type Impact = "bloqueante" | "parcial" | "bajo";

export const IMPACT_OPTIONS: { id: Impact; label: string; description: string }[] = [
  { id: "bloqueante", label: "Bloqueante — No puedo realizar mis actividades", description: "Detiene por completo tareas importantes y no hay alternativa." },
  { id: "parcial", label: "Parcial — Puedo continuar con alternativas", description: "El trabajo sigue, pero más lento o con soluciones temporales." },
  { id: "bajo", label: "Bajo / Consulta — No afecta mi trabajo inmediato", description: "Solicitud preventiva o consulta de un procedimiento." },
];

export const IMPACT_LABEL: Record<Impact, string> = {
  bloqueante: "Bloqueante",
  parcial: "Parcial",
  bajo: "Bajo",
};

export const SCOPE_OPTIONS: { id: Scope; label: string }[] = [
  { id: "individual", label: "Solo a mi equipo / individual" },
  { id: "area", label: "A varios compañeros / área completa" },
  { id: "unknown", label: "No estoy seguro" },
];

// ---------------- Reglas de evidencias ----------------

export const MAX_FILES = 5;
export const MAX_FILE_MB = 10;
export const ALLOWED_EXTENSIONS = ["jpg", "jpeg", "png", "pdf", "txt", "log", "docx"];

/** Devuelve el motivo del rechazo o `null` si el archivo es válido. */
export function validateFile(file: File): string | null {
  const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
  if (!ALLOWED_EXTENSIONS.includes(ext)) {
    return "No se pudo adjuntar: formato no permitido";
  }
  if (file.size > MAX_FILE_MB * 1024 * 1024) {
    return `No se pudo adjuntar: el archivo supera ${MAX_FILE_MB} MB`;
  }
  return null;
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

// ---------------- Solicitudes y tickets ----------------
//
// Flujo (FR-06 a FR-09):
//   1. Al enviar el formulario se crea una SOLICITUD (status "autoservicio").
//   2. La IA sugiere soluciones.
//   3a. Si se resolvió → la solicitud queda "resuelta_autoservicio" (NO hay ticket).
//   3b. Si no → se crea un TICKET para un técnico con todo lo que ya se intentó.

export interface AttachmentMeta {
  name: string;
  size: number;
  type: string;
}

export type RequestStatus = "autoservicio" | "resuelta_autoservicio" | "escalada";

export interface SupportRequest {
  id: string;                 // ej. "INC-4821"
  category: CategoryId;
  subcategory?: string;
  since?: string;
  scope?: Scope;
  errorMessage?: string;
  location?: string;
  impact?: Impact;
  inventoryTag?: string;
  title: string;
  description: string;
  attachments: AttachmentMeta[];
  status: RequestStatus;
  createdAt: string;
  resolvedAt?: string;
  ticketId?: string;          // si se escaló
  feedback?: Feedback;
}

export interface Feedback {
  rating: number;             // 1 a 5
  comment: string;
  aspects: string[];
}

/**
 * Estados del ticket que ve el EMPLEADO.
 * El ciclo interno (FR-17) es: Nuevo → Clasificado → Priorizado → En cola →
 * Asignado → En proceso → Resuelto → Cerrado. Para el empleado se agrupan así:
 *   recibido            = Nuevo, Clasificado, Priorizado
 *   en_cola             = En cola, Asignado
 *   en_proceso          = En proceso
 *   esperando_respuesta = En proceso, pero el técnico necesita algo del empleado
 *   resuelto            = Resuelto (el empleado confirma o reabre, FR-15)
 *   cerrado             = Cerrado
 *   cancelado           = el empleado lo canceló
 */
export type TicketStatus =
  | "recibido"
  | "en_cola"
  | "en_proceso"
  | "esperando_respuesta"
  | "resuelto"
  | "cerrado"
  | "cancelado";

export const TICKET_STATUS: Record<TicketStatus, { label: string; open: boolean }> = {
  recibido: { label: "Recibido", open: true },
  en_cola: { label: "En cola", open: true },
  en_proceso: { label: "En proceso", open: true },
  esperando_respuesta: { label: "Esperando tu respuesta", open: true },
  resuelto: { label: "Resuelto", open: true }, // sigue activo hasta que el empleado confirme
  cerrado: { label: "Cerrado", open: false },
  cancelado: { label: "Cancelado", open: false },
};

export type Priority = "baja" | "media" | "alta" | "critica";

export const PRIORITY_LABEL: Record<Priority, string> = {
  baja: "Baja",
  media: "Media",
  alta: "Alta",
  critica: "Crítica",
};

/** Una entrada de la conversación / bitácora del ticket (FR-16). */
export interface TicketEvent {
  id: string;
  kind: "sistema" | "supervisor" | "tecnico" | "empleado";
  author: string;
  text: string;
  at: string;
  attachments?: string[];
}

export interface Ticket {
  id: string;                 // ej. "TK-1082"
  requestId?: string;
  title: string;
  description: string;
  category: CategoryId;
  subcategory?: string;
  location?: string;
  impact?: Impact;
  inventoryTag?: string;
  status: TicketStatus;
  priority?: Priority;
  createdAt: string;
  updatedAt: string;
  queuePosition?: number;
  statusNote?: string;
  technician?: { name: string; team: string };
  /** Lo que el técnico pidió (solo en "esperando_respuesta"). */
  pendingAction?: string;
  responseDeadlineHours?: number;
  attachments: string[];
  attemptedSteps?: number;    // sugerencias que el empleado probó
  suggestionIds?: string[];   // sugerencias de la IA que se mostraron
  estimatedResponse?: string; // siempre es un ESTIMADO (FR-12)
  events: TicketEvent[];
  /** Solución que registró el técnico al marcarlo como resuelto. */
  resolution?: Resolution;
  resolvedAt?: string;
  closedAt?: string;
  closedBy?: "empleado" | "automatico";
  serviceRating?: { rating: number; comment: string };
  reopenCount?: number;
  /** URL de descarga de cada archivo por nombre (servicio tickets). */
  fileUrls?: Record<string, string>;
}

export interface Resolution {
  technician: string;
  team: string;
  at: string;
  text: string;
  attachments: AttachmentMeta[];
}

/** Días hábiles para confirmar antes de que se cierre solo. */
export const AUTO_CLOSE_BUSINESS_DAYS = 5;
/** Días naturales en los que se puede reabrir un ticket cerrado. */
export const REOPEN_WINDOW_DAYS = 10;

export interface NewRequestInput {
  category: CategoryId;
  subcategory?: string;
  since?: string;
  scope?: Scope;
  errorMessage?: string;
  location?: string;
  impact?: Impact;
  inventoryTag?: string;
  title: string;
  description: string;
  files: File[];
}

// ---------------- Conexión con el servicio tickets ----------------
//
// Todo vive en el backend (servicio tickets, a través del gateway):
//   /api/v1/solicitudes   solicitudes de autoservicio
//   /api/v1/tickets       tickets, conversación y acciones del empleado
//   /api/v1/adjuntos      archivos (se suben al servidor, ya no se quedan en el navegador)

interface ApiAttachment { id: string; name: string; size: number; type: string; url: string }
interface ApiEvent {
  id: string; kind: TicketEvent["kind"]; author: string; authorId: string | null; text: string;
  at: string; internal: boolean; attachments: ApiAttachment[];
}
type ApiStatus = "nuevo" | "asignado" | "en_proceso" | "en_espera_usuario" | "resuelto" | "cerrado" | "cancelado" | "escalado";
interface ApiTicket {
  id: string; requestId: string | null; title: string; description: string; category: CategoryId;
  subcategory: string | null; location: string | null; impact: Impact | null; inventoryTag: string | null;
  priority: Priority; status: ApiStatus; statusLabel: string; createdAt: string; updatedAt: string;
  queuePosition: number | null; estimatedResponse: string; technician: { name: string; team: string | null } | null;
  pendingAction: string | null; attachments: ApiAttachment[]; attemptedSteps: number; suggestionIds: string[];
  events: ApiEvent[]; resolution: { technician: string; team: string; at: string; text: string; attachments: ApiAttachment[] } | null;
  resolvedAt: string | null; closedAt: string | null; closedBy: "empleado" | "automatico" | null;
  serviceRating: { rating: number; comment: string } | null; reopenCount: number;
}
interface ApiRequest {
  id: string; category: CategoryId; subcategory: string | null; since: string | null; scope: Scope | null;
  errorMessage: string | null; location: string | null; impact: Impact | null; inventoryTag: string | null;
  title: string; description: string; attachments: ApiAttachment[]; status: RequestStatus; createdAt: string;
  resolvedAt: string | null; ticketId: string | null; feedback: Feedback | null;
}

/** El ciclo interno (8 estados) se agrupa en los 7 estados que ve el empleado. */
const EMPLOYEE_STATUS: Record<ApiStatus, TicketStatus> = {
  nuevo: "recibido",
  asignado: "en_cola",
  escalado: "en_cola",
  en_proceso: "en_proceso",
  en_espera_usuario: "esperando_respuesta",
  resuelto: "resuelto",
  cerrado: "cerrado",
  cancelado: "cancelado",
};

const STATUS_NOTE: Partial<Record<ApiStatus, string>> = {
  escalado: "Un supervisor está revisando tu ticket para asignarlo al especialista adecuado.",
};

const undef = <T,>(value: T | null): T | undefined => (value === null ? undefined : value);

function currentUserId(): string | undefined {
  try {
    const raw = sessionStorage.getItem("tsupp.session");
    return raw ? (JSON.parse(raw) as { id: string }).id : undefined;
  } catch {
    return undefined;
  }
}

function toAttachmentMeta(a: ApiAttachment): AttachmentMeta {
  return { name: a.name, size: a.size, type: a.type };
}

function toTicket(t: ApiTicket): Ticket {
  const me = currentUserId();
  return {
    id: t.id,
    requestId: undef(t.requestId),
    title: t.title,
    description: t.description,
    category: t.category,
    subcategory: undef(t.subcategory),
    location: undef(t.location),
    impact: undef(t.impact),
    inventoryTag: undef(t.inventoryTag),
    status: EMPLOYEE_STATUS[t.status],
    priority: t.priority,
    createdAt: t.createdAt,
    updatedAt: t.updatedAt,
    queuePosition: undef(t.queuePosition),
    statusNote: STATUS_NOTE[t.status],
    technician: t.technician ? { name: t.technician.name, team: t.technician.team ?? "Soporte" } : undefined,
    pendingAction: undef(t.pendingAction),
    responseDeadlineHours: t.status === "en_espera_usuario" ? 48 : undefined,
    attachments: t.attachments.map((a) => a.name),
    attemptedSteps: t.attemptedSteps,
    suggestionIds: t.suggestionIds,
    estimatedResponse: t.estimatedResponse,
    events: t.events.map((e) => ({
      id: e.id,
      kind: e.kind,
      author: e.authorId && e.authorId === me ? "Tú" : e.author,
      text: e.text,
      at: e.at,
      attachments: e.attachments.length ? e.attachments.map((a) => a.name) : undefined,
    })),
    resolution: t.resolution
      ? { ...t.resolution, attachments: t.resolution.attachments.map(toAttachmentMeta) }
      : undefined,
    resolvedAt: undef(t.resolvedAt),
    closedAt: undef(t.closedAt),
    closedBy: undef(t.closedBy),
    serviceRating: undef(t.serviceRating),
    reopenCount: t.reopenCount,
    fileUrls: Object.fromEntries(
      [...t.attachments, ...t.events.flatMap((e) => e.attachments), ...(t.resolution?.attachments ?? [])].map((a) => [a.name, a.url]),
    ),
  };
}

function toRequest(r: ApiRequest): SupportRequest {
  return {
    id: r.id,
    category: r.category,
    subcategory: undef(r.subcategory),
    since: undef(r.since),
    scope: undef(r.scope),
    errorMessage: undef(r.errorMessage),
    location: undef(r.location),
    impact: undef(r.impact),
    inventoryTag: undef(r.inventoryTag),
    title: r.title,
    description: r.description,
    attachments: r.attachments.map(toAttachmentMeta),
    status: r.status,
    createdAt: r.createdAt,
    resolvedAt: undef(r.resolvedAt),
    ticketId: undef(r.ticketId),
    feedback: undef(r.feedback),
  };
}

/** Archivos que el empleado eligió en esta pestaña (para mostrarlos sin volver a descargarlos). */
const filesInMemory = new Map<string, File[]>();

export function getRequestFiles(requestId: string): File[] {
  return filesInMemory.get(requestId) ?? [];
}

/** Suma días hábiles (lunes a viernes) a una fecha. */
export function addBusinessDays(iso: string, days: number): Date {
  const date = new Date(iso);
  let added = 0;
  while (added < days) {
    date.setDate(date.getDate() + 1);
    const day = date.getDay();
    if (day !== 0 && day !== 6) added++;
  }
  return date;
}

/** Fecha en la que un ticket resuelto se cierra solo si el empleado no responde. */
export function autoCloseDate(ticket: Ticket): Date | null {
  if (ticket.status !== "resuelto" || !ticket.resolvedAt) return null;
  return addBusinessDays(ticket.resolvedAt, AUTO_CLOSE_BUSINESS_DAYS);
}

/** ¿Todavía se puede reabrir? (resuelto, o cerrado hace menos de 10 días) */
export function reopenDeadline(ticket: Ticket): Date | null {
  if (ticket.status === "resuelto") return autoCloseDate(ticket);
  if (ticket.status !== "cerrado" || !ticket.closedAt) return null;
  const limit = new Date(ticket.closedAt);
  limit.setDate(limit.getDate() + REOPEN_WINDOW_DAYS);
  return limit;
}

export function canReopen(ticket: Ticket): boolean {
  const deadline = reopenDeadline(ticket);
  return deadline !== null && deadline.getTime() > Date.now();
}

/** Tiempo de respuesta ESTIMADO según la categoría (el backend envía el valor vigente). */
export const ESTIMATES: Record<CategoryId, string> = {
  ti: "Menos de 2 horas",
  edificio: "Menos de 4 horas",
  otro: "Menos de 8 horas",
};

// ---------------- Solicitudes ----------------

export async function createRequest(input: NewRequestInput): Promise<SupportRequest> {
  const { files, ...data } = input;
  const created = await apiFetch<ApiRequest>("/api/v1/solicitudes", {
    method: "POST",
    body: { ...data, title: data.title.trim(), description: data.description.trim() },
  });
  if (files.length) {
    await apiUpload(`/api/v1/solicitudes/${created.id}/adjuntos`, files);
    filesInMemory.set(created.id, files);
    return toRequest(await apiFetch<ApiRequest>(`/api/v1/solicitudes/${created.id}`));
  }
  return toRequest(created);
}

export async function getRequest(id: string): Promise<SupportRequest | null> {
  try {
    return toRequest(await apiFetch<ApiRequest>(`/api/v1/solicitudes/${encodeURIComponent(id)}`));
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null;
    throw err;
  }
}

export async function getMyRequests(): Promise<SupportRequest[]> {
  return (await apiFetch<ApiRequest[]>("/api/v1/solicitudes")).map(toRequest);
}

/** Una solicitud sin decisión por más de 24 h se considera abandonada. */
export function isAbandoned(request: SupportRequest): boolean {
  return (
    request.status === "autoservicio" &&
    Date.now() - new Date(request.createdAt).getTime() > 24 * 60 * 60_000
  );
}

/** FR-07/FR-08: el empleado indica que la sugerencia lo resolvió. */
export async function markResolvedBySelfService(id: string): Promise<void> {
  await apiFetch(`/api/v1/solicitudes/${encodeURIComponent(id)}/resuelta`, { method: "POST" });
}

/** FR-08: calificación opcional. No modifica la base de conocimiento automáticamente. */
export async function sendFeedback(id: string, feedback: Feedback): Promise<void> {
  await apiFetch(`/api/v1/solicitudes/${encodeURIComponent(id)}/feedback`, { method: "POST", body: feedback });
}

/** FR-09: no se resolvió → el servicio tickets crea el ticket y lo asigna automáticamente. */
export async function escalateToTicket(
  requestId: string,
  context: { suggestionIds: string[]; attemptedSteps: number },
): Promise<Ticket> {
  return toTicket(await apiFetch<ApiTicket>(`/api/v1/solicitudes/${encodeURIComponent(requestId)}/escalar`, {
    method: "POST",
    body: context,
  }));
}

// ---------------- Tickets ----------------

export async function getMyTickets(): Promise<Ticket[]> {
  return (await apiFetch<ApiTicket[]>("/api/v1/tickets")).map(toTicket);
}

export async function getTicket(id: string): Promise<Ticket | null> {
  try {
    return toTicket(await apiFetch<ApiTicket>(`/api/v1/tickets/${encodeURIComponent(id)}`));
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null;
    throw err;
  }
}

/** Sube archivos y los asocia al último mensaje que escribió el usuario. */
async function attachToLastOwnEvent(ticket: ApiTicket, files: File[]): Promise<ApiTicket> {
  if (!files.length) return ticket;
  const me = currentUserId();
  const mine = [...ticket.events].reverse().find((e) => e.authorId === me && !e.internal);
  await apiUpload(
    `/api/v1/tickets/${encodeURIComponent(ticket.id)}/adjuntos${mine ? `?event_id=${mine.id}` : ""}`,
    files,
  );
  return apiFetch<ApiTicket>(`/api/v1/tickets/${encodeURIComponent(ticket.id)}`);
}

/**
 * FR-15: el empleado agrega un comentario. Si el técnico esperaba su
 * respuesta, el servicio regresa el ticket a "En proceso".
 */
export async function addComment(id: string, text: string, files: File[]): Promise<Ticket> {
  const ticket = await apiFetch<ApiTicket>(`/api/v1/tickets/${encodeURIComponent(id)}/comentarios`, {
    method: "POST",
    body: { text: text.trim() },
  });
  return toTicket(await attachToLastOwnEvent(ticket, files));
}

/** FR-15: el empleado confirma que quedó resuelto → Cerrado. */
export async function confirmResolution(id: string): Promise<Ticket> {
  return toTicket(await apiFetch<ApiTicket>(`/api/v1/tickets/${encodeURIComponent(id)}/confirmar`, { method: "POST" }));
}

/**
 * FR-15 / FR-17: reabrir (desde Resuelto, o desde Cerrado dentro de 10 días).
 * El ticket regresa a "En proceso" con el mismo técnico.
 */
export async function reopenTicket(id: string, reason: string, files: File[]): Promise<Ticket> {
  const ticket = await apiFetch<ApiTicket>(`/api/v1/tickets/${encodeURIComponent(id)}/reabrir`, {
    method: "POST",
    body: { reason: reason.trim() },
  });
  return toTicket(await attachToLastOwnEvent(ticket, files));
}

/** Calificación del servicio técnico (opcional, se puede enviar una vez). */
export async function rateService(id: string, rating: number, comment: string): Promise<Ticket> {
  return toTicket(await apiFetch<ApiTicket>(`/api/v1/tickets/${encodeURIComponent(id)}/calificar`, {
    method: "POST",
    body: { rating, comment: comment.trim() },
  }));
}

export async function cancelTicket(id: string, reason: string): Promise<Ticket> {
  return toTicket(await apiFetch<ApiTicket>(`/api/v1/tickets/${encodeURIComponent(id)}/cancelar`, {
    method: "POST",
    body: { reason: reason.trim() },
  }));
}

/** Nombre legible de la subcategoría (o de la categoría si no hay). */
export function categoryLabel(category: CategoryId, subcategory?: string): string {
  if (category !== "otro" && subcategory) {
    const found = SUBCATEGORIES[category].find((s) => s.id === subcategory);
    if (found) return found.label;
  }
  return CATEGORIES.find((c) => c.id === category)?.title ?? "Sin clasificar";
}

// ---------------- Ayudantes de presentación ----------------

export function timeAgo(iso: string): string {
  const date = new Date(iso);
  const minutes = Math.round((Date.now() - date.getTime()) / 60_000);
  if (minutes < 1) return "Ahora";
  if (minutes < 60) return `Hace ${minutes} min`;
  const time = date.toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" });
  const isToday = date.toDateString() === new Date().toDateString();
  if (isToday) return `Hoy, ${time}`;
  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  if (date.toDateString() === yesterday.toDateString()) return `Ayer, ${time}`;
  return date.toLocaleDateString("es-MX", { day: "numeric", month: "short" });
}

export function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" });
}
