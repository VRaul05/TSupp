/**
 * Administración (solo supervisor). Cada función habla con UN servicio a través del gateway:
 *   identity → usuarios, auditoría, estadísticas de acceso
 *   kb-ai    → documentos, subida de archivos, uso de la IA
 *   tickets  → indicadores de atención
 *   registry → estado de los servicios (vista pública sin direcciones internas)
 * El frontend nunca toca una base de datos: todo llega por la API de su dueño.
 */
import { ApiError, apiFetch, apiForm } from "./apiClient";

export type BackendRole = "employee" | "support_agent" | "supervisor";

export const ROLE_LABEL: Record<BackendRole, string> = {
  employee: "Empleado",
  support_agent: "Agente de soporte",
  supervisor: "Supervisor",
};

// ---------- identity ----------
export interface AdminUser {
  id: string;
  name: string;
  email: string;
  role: BackendRole;
  is_active: boolean;
  privacy_accepted: boolean;
}

export interface ImportRow {
  line: number;
  email: string;
  name: string;
  role: string;
  status: "creado" | "valido" | "existe" | "error";
  message: string;
  temporary_password: string | null;
}

export interface ImportResult {
  dry_run: boolean;
  created: number;
  valid: number;
  existing: number;
  errors: number;
  rows: ImportRow[];
}

export interface IdentityStats {
  total_users: number;
  active_users: number;
  by_role: Record<BackendRole, number>;
  logins_last_7_days: number;
  failed_logins_last_7_days: number;
  logins_by_day: { day: string; count: number }[];
}

export interface AuditEvent {
  id: string;
  actor_id: string | null;
  action: string;
  target: string;
  timestamp: string;
}

export const listUsers = () => apiFetch<AdminUser[]>("/api/v1/admin/users");
export const createUser = (body: { name: string; email: string; password: string; role: BackendRole }) =>
  apiFetch<AdminUser>("/api/v1/admin/users", { method: "POST", body });
export const updateUser = (id: string, body: Partial<Pick<AdminUser, "name" | "role" | "is_active">>) =>
  apiFetch<AdminUser>(`/api/v1/admin/users/${id}`, { method: "PATCH", body });
export const temporaryPassword = (id: string) =>
  apiFetch<{ temporary_password: string }>(`/api/v1/admin/users/${id}/contrasena-temporal`, { method: "POST" });
export const importUsers = (csv: string, dryRun: boolean) =>
  apiFetch<ImportResult>("/api/v1/admin/users/importar", { method: "POST", body: { csv, dry_run: dryRun } });
export const identityStats = () => apiFetch<IdentityStats>("/api/v1/admin/users/estadisticas");
export const listAudit = (limit = 100) => apiFetch<AuditEvent[]>(`/api/v1/admin/audit?limit=${limit}`);

// ---------- kb-ai ----------
export interface KbStats {
  documents: { authorized: number; draft: number; revoked: number };
  chunks: number;
  ai_last_14_days: {
    total: number;
    answered: number;
    abstained: number;
    avg_latency_ms: number | null;
    by_day: { day: string; answered: number; abstained: number }[];
  };
  embedding_model: string;
  chat_model: string;
}

export interface KbDocumentRow {
  id: string;
  title: string;
  category: string;
  status: "draft" | "authorized" | "revoked";
  current_version: number;
  authorized_version: number | null;
  source_file: string | null;
  created_by_name: string | null;
  approved_by_name: string | null;
  updated_at: string;
}

export interface AiInvocationRow {
  id: string;
  created_at: string;
  user_id: string;
  role: string;
  model: string;
  abstained: boolean;
  reason: string | null;
  max_similarity: number | null;
  latency_ms: number;
  sources: { document_id: string; version: number }[];
}

export interface UploadResult extends KbDocumentRow {
  characters: number;
  authorization?: { chunks: number };
}

export const kbStats = () => apiFetch<KbStats>("/api/v1/kb/estadisticas");
export const listKbDocuments = () => apiFetch<KbDocumentRow[]>("/api/v1/kb/documentos");
export const listAiInvocations = (limit = 100) => apiFetch<AiInvocationRow[]>(`/api/v1/ia/invocaciones?limit=${limit}`);

export function uploadKbFile(file: File, opts: { title?: string; category: string; roles: string[]; authorize: boolean }) {
  const form = new FormData();
  form.append("archivo", file, file.name);
  if (opts.title?.trim()) form.append("titulo", opts.title.trim());
  form.append("categoria", opts.category);
  form.append("roles", opts.roles.join(","));
  form.append("autorizar", String(opts.authorize));
  return apiForm<UploadResult>("/api/v1/kb/documentos/archivo", form);
}

// ---------- tickets ----------
export interface TicketStats {
  total: number;
  open: number;
  sla_breached: number;
  by_status: Record<string, number>;
  by_priority: Record<string, number>;
  by_category: Record<string, number>;
  avg_resolution_hours: number | null;
  avg_rating: number | null;
  by_day: { day: string; created: number; resolved: number }[];
  agents: { name: string; open: number; resolved: number }[];
  requests: { total: number; self_service_resolved: number; escalated: number; self_service_rate: number | null };
}

export interface TicketRow {
  id: string;
  title: string;
  category: string;
  priority: string;
  status: string;
  statusLabel: string;
  createdAt: string;
  slaDueAt: string | null;
  requester: { name: string };
  technician: { name: string } | null;
}

export const ticketStats = () => apiFetch<TicketStats>("/api/v1/tickets/estadisticas");
export const listAllTickets = () => apiFetch<TicketRow[]>("/api/v1/tickets");

// ---------- registry ----------
export interface RegistryStatus {
  ttl_seconds: number;
  services: Record<string, { status: "up" | "down"; seconds_since_heartbeat: number }[]>;
}
export const registryStatus = () => apiFetch<RegistryStatus>("/api/v1/registro", { auth: false });

// ---------- utilidades ----------
const MESSAGES: Record<string, string> = {
  "Account already exists": "Ya existe una cuenta con ese correo.",
  "Insufficient permissions": "Tu rol no tiene permiso para esta acción.",
  "You cannot remove your own supervisor access": "No puedes quitarte tu propio acceso de supervisor.",
  "Identity service unavailable": "El servicio de identidad no responde.",
  "AI service unavailable": "El servicio de IA no responde.",
  "Allowed formats: .md, .txt, .pdf, .docx": "Formatos permitidos: .md, .txt, .pdf y .docx.",
  "The file exceeds 10 MB": "El archivo supera 10 MB.",
  "The file is empty": "El archivo está vacío.",
  "The file has too little text": "El archivo tiene muy poco texto.",
  "The PDF has no extractable text (it may be a scanned image)": "El PDF no tiene texto seleccionable (puede ser una imagen escaneada).",
  "Encrypted PDFs are not supported": "El PDF está protegido con contraseña.",
  "The PDF file is damaged or unreadable": "El PDF está dañado o no se puede leer.",
  "The Word file is damaged or is not .docx": "El archivo de Word está dañado o no es .docx.",
  "Only a supervisor can authorize": "Solo un supervisor puede autorizar.",
  "Ollama embeddings unavailable or invalid; no changes committed": "La IA (Ollama) no está disponible; el documento quedó como borrador.",
  "The CSV header must include nombre, correo and rol": "El encabezado del CSV debe incluir nombre, correo y rol.",
  "Name is required": "Falta el nombre.",
  "Role must be empleado, agente or supervisor": "El rol debe ser empleado, agente o supervisor.",
  "Password must have at least 12 characters": "La contraseña debe tener al menos 12 caracteres.",
  "Account not found": "La cuenta no existe.",
  "Email must use the authorized institutional domain": "El correo debe ser del dominio institucional autorizado.",
  "Password length must be between 12 and 128 characters": "La contraseña debe tener entre 12 y 128 caracteres.",
  "value is not a valid email address": "El correo no es válido.",
};

export function translateMessage(message: string): string {
  return MESSAGES[message] ?? message;
}

export function humanError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 0) return "No se pudo conectar con el servidor.";
    if (err.status === 503) return MESSAGES[String(err.detail)] ?? "El servicio no está disponible en este momento.";
    const detail = typeof err.detail === "string" ? err.detail : err.message;
    return MESSAGES[detail] ?? detail;
  }
  return "Ocurrió un error inesperado.";
}

export function toCsv(rows: Record<string, unknown>[]): string {
  if (!rows.length) return "";
  const cols = Object.keys(rows[0]);
  const cell = (v: unknown) => {
    const text = v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v);
    return /[",\n;]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  return [cols.join(","), ...rows.map((r) => cols.map((c) => cell(r[c])).join(","))].join("\n");
}

export function downloadText(filename: string, text: string, type = "text/csv;charset=utf-8") {
  const blob = new Blob(["﻿" + text], { type });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("es-MX", { dateStyle: "short", timeStyle: "short" });
}
