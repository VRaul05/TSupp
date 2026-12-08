/**
 * Adjuntos del portal de soporte. Se suben al servicio tickets
 * (/api/v1/tickets/{id}/adjuntos) y se descargan con /api/v1/adjuntos/{id}.
 * Antes se guardaban en IndexedDB del navegador.
 */
import type { TicketFile } from './tickets';
import { ApiError, apiFetch, apiUpload, getToken } from '../../services/apiClient';

export const MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024;
export const MAX_TICKET_ATTACHMENTS = 5;
export const ATTACHMENT_ACCEPT = '.jpg,.jpeg,.png,.pdf,.txt,.log,.docx';

const mimeTypes: Record<string, string> = {
  jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', pdf: 'application/pdf',
  txt: 'text/plain', log: 'text/plain',
  docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
};

export class AttachmentValidationError extends Error {
  code: 'invalidType' | 'tooLarge' | 'tooMany';
  fileName: string;

  constructor(code: 'invalidType' | 'tooLarge' | 'tooMany', fileName = '') {
    super(code);
    this.code = code;
    this.fileName = fileName;
    this.name = 'AttachmentValidationError';
  }
}

function extension(name: string) { return name.split('.').pop()?.toLowerCase() ?? ''; }

export function validateAttachmentSelection(files: readonly File[], currentCount: number) {
  if (currentCount + files.length > MAX_TICKET_ATTACHMENTS) throw new AttachmentValidationError('tooMany');
  for (const file of files) {
    const ext = extension(file.name);
    const expectedMime = mimeTypes[ext];
    const mime = file.type.toLowerCase().split(';')[0].trim();
    // Algunos sistemas no informan MIME o usan uno genérico. El servidor deberá
    // comprobar el contenido real y analizar malware antes de admitir archivos.
    const genericMime = !mime || mime === 'application/octet-stream';
    const compatibleMime = mime === expectedMime || (ext === 'log' && mime === 'text/x-log') ||
      (ext === 'docx' && (mime === 'application/zip' || mime === 'application/x-zip-compressed'));
    if (!expectedMime || (!genericMime && !compatibleMime)) throw new AttachmentValidationError('invalidType', file.name);
    if (file.size > MAX_ATTACHMENT_BYTES) throw new AttachmentValidationError('tooLarge', file.name);
  }
}

export function formatAttachmentSize(bytes: number) {
  const units = bytes >= 1024 * 1024 ? { divisor: 1024 * 1024, label: 'MB' } : bytes >= 1024 ? { divisor: 1024, label: 'KB' } : { divisor: 1, label: 'B' };
  return `${new Intl.NumberFormat('es-MX', { maximumFractionDigits: 1 }).format(bytes / units.divisor)} ${units.label}`;
}

interface ApiAttachment { id: string; name: string; size: number; type: string; url: string }
const toFile = (a: ApiAttachment): TicketFile => ({ id: a.id, name: a.name, size: formatAttachmentSize(a.size), sizeBytes: a.size, mimeType: a.type });

/** Identificador del "dueño" de un adjunto: ticket (TK-1001) o nota (note:TK-1001:<eventId>). */
export const noteAttachmentOwner = (ticketId: string, entryId: string) => `note:${ticketId}:${entryId}`;

function uploadPath(ownerId: string): string {
  if (ownerId.startsWith('note:')) {
    const [, ticketId, eventId] = ownerId.split(':');
    return `/api/v1/tickets/${encodeURIComponent(ticketId)}/adjuntos?event_id=${encodeURIComponent(eventId)}`;
  }
  if (ownerId.startsWith('knowledge:')) {
    throw new Error('Los adjuntos de artículos de conocimiento todavía no se pueden guardar en el servidor.');
  }
  return `/api/v1/tickets/${encodeURIComponent(ownerId)}/adjuntos`;
}

export async function getTicketAttachmentMetadata(ticketId: string): Promise<TicketFile[]> {
  const ticket = await apiFetch<{ attachments: ApiAttachment[] }>(`/api/v1/tickets/${encodeURIComponent(ticketId)}`);
  return ticket.attachments.map(toFile);
}

export async function saveTicketAttachments(ownerId: string, files: readonly File[], currentFiles: readonly TicketFile[], _ignoredStoredIds: readonly string[] = []): Promise<TicketFile[]> {
  void _ignoredStoredIds;
  validateAttachmentSelection(files, currentFiles.length);
  const saved = await apiUpload<ApiAttachment[]>(uploadPath(ownerId), files);
  return saved.map(toFile);
}

export async function readTicketAttachment(_ownerId: string, fileId: string): Promise<Blob | undefined> {
  void _ownerId;
  const token = getToken();
  const response = await fetch(`${(import.meta.env.VITE_API_URL ?? '').replace(/\/+$/, '')}/api/v1/adjuntos/${encodeURIComponent(fileId)}`,
    { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (response.status === 404) return undefined;
  if (!response.ok) throw new ApiError(response.status, 'No se pudo descargar el archivo');
  return response.blob();
}

/** Los adjuntos quedan en el historial del ticket (trazabilidad); no se eliminan desde el navegador. */
export async function removeAttachmentOwner(_ownerId: string): Promise<void> { void _ownerId; }
export async function removeStoredAttachment(_ownerId: string, _fileId: string): Promise<void> { void _ownerId; void _fileId; }
