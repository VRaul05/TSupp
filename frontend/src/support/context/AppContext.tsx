/**
 * Estado del portal de soporte, conectado al servicio tickets (vía gateway).
 * Ya no guarda tickets en localStorage: todo se lee y escribe en /api/v1/tickets.
 * Las funciones conservan los nombres que usan las pantallas.
 */
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import type { Role, Ticket, TicketInput, Status, Entry, Priority, TicketType, TicketFile } from '../data/tickets';
import { apiFetch, apiUpload, getToken, onUnauthorized } from '../../services/apiClient';
import { getCurrentUser, logout as backendLogout } from '../../services/authService';
import { SUBCATEGORIES } from '../../services/ticketService';
import { formatAttachmentSize } from '../data/attachments';

// ---------- Contrato de la API (servicio tickets) ----------
type ApiStatus = 'nuevo' | 'asignado' | 'en_proceso' | 'en_espera_usuario' | 'resuelto' | 'cerrado' | 'cancelado' | 'escalado';
type ApiPriority = 'baja' | 'media' | 'alta' | 'critica';
type ApiType = 'incidente' | 'solicitud' | 'consulta';
type ApiCategory = 'ti' | 'edificio' | 'otro';
interface ApiAttachment { id: string; name: string; size: number; type: string; url: string }
interface ApiEvent { id: string; kind: string; author: string; authorId: string | null; text: string; at: string; internal: boolean; editedAt: string | null; attachments: ApiAttachment[] }
interface ApiTicket {
  id: string; title: string; description: string; category: ApiCategory; subcategory: string | null; location: string | null;
  type: ApiType; priority: ApiPriority; status: ApiStatus; createdAt: string; slaDueAt: string | null;
  requester: { id: string | null; name: string; email: string | null }; technician: { id: string | null; name: string } | null;
  attachments: ApiAttachment[]; answers: { question: string; answer: string }[]; events: ApiEvent[];
}
export interface AgentOption { id: string; name: string; email: string; openTickets: number }

const STATUS: Record<ApiStatus, Status> = {
  nuevo: 'Nuevo', asignado: 'Asignado', en_proceso: 'En proceso', en_espera_usuario: 'En espera del usuario',
  resuelto: 'Resuelto', cerrado: 'Cerrado', cancelado: 'Cancelado', escalado: 'Escalado',
};
const PRIORITY: Record<ApiPriority, Priority> = { baja: 'Baja', media: 'Media', alta: 'Alta', critica: 'Crítica' };
const PRIORITY_API: Record<Priority, ApiPriority> = { Baja: 'baja', Media: 'media', Alta: 'alta', Crítica: 'critica' };
const TYPE: Record<ApiType, TicketType> = { incidente: 'Incidente', solicitud: 'Solicitud', consulta: 'Consulta' };
const TYPE_API: Record<TicketType, ApiType> = { Incidente: 'incidente', Solicitud: 'solicitud', Consulta: 'consulta' };
export const CATEGORY_LABEL: Record<ApiCategory, string> = { ti: 'Tecnología / TI', edificio: 'Instalaciones y Mantenimiento', otro: 'General' };
const CATEGORY_API = (label: string): ApiCategory => label === 'Tecnología / TI' ? 'ti' : label === 'Instalaciones y Mantenimiento' ? 'edificio' : 'otro';
const ROLE: Record<string, Role> = { employee: 'empleado', agent: 'agente', supervisor: 'supervisor' };

const localTime = (iso: string) => new Date(iso).toLocaleString('es-MX', { dateStyle: 'short', timeStyle: 'short', timeZone: 'America/Mexico_City' });

function subcategoryLabel(category: ApiCategory, value: string | null): string {
  if (!value) return '';
  if (category === 'ti' || category === 'edificio') return SUBCATEGORIES[category].find(s => s.id === value)?.label ?? value;
  return value;
}

function slaText(due: string | null, status: ApiStatus): { sla: string; slaLabel: string } {
  if (!due || ['resuelto', 'cerrado', 'cancelado'].includes(status)) return { sla: '', slaLabel: '' };
  const minutes = Math.round((new Date(due).getTime() - Date.now()) / 60_000);
  if (minutes <= 0) return { sla: 'vencido', slaLabel: 'SLA vencido' };
  const hours = Math.floor(minutes / 60);
  return { sla: hours >= 1 ? `${hours} h ${minutes % 60} min` : `${minutes} min`, slaLabel: minutes < 120 ? 'En riesgo' : 'En tiempo' };
}

export function toFile(a: ApiAttachment): TicketFile {
  return { id: a.id, name: a.name, size: formatAttachmentSize(a.size), sizeBytes: a.size, mimeType: a.type };
}

function toEntry(e: ApiEvent): Entry {
  return { id: e.id, author: e.author, text: e.text, time: localTime(e.at), private: e.internal, createdAt: e.at,
    authorId: e.authorId ?? undefined, files: e.attachments.map(toFile) };
}

function toTicket(t: ApiTicket): Ticket {
  const subcategory = subcategoryLabel(t.category, t.subcategory);
  return {
    id: t.id, title: t.title, description: t.description, requester: t.requester.name, requesterId: t.requester.id ?? undefined,
    priority: PRIORITY[t.priority], status: STATUS[t.status], type: TYPE[t.type], ...slaText(t.slaDueAt, t.status),
    category: CATEGORY_LABEL[t.category], subcategory, location: t.location ?? '', created: localTime(t.createdAt),
    assignedTo: t.technician?.id ?? '', assignedName: t.technician?.name ?? '',
    icon: /clima|hvac/i.test(subcategory) ? 'thermometer' : /seguridad|acceso|cerradura/i.test(subcategory) ? 'key' : 'monitor',
    answers: t.answers, files: t.attachments.map(toFile),
    history: t.events.filter(e => !e.internal).map(toEntry), notes: t.events.filter(e => e.internal).map(toEntry),
  };
}

type Session = { role: Role; userId: string };
type ClassificationPatch = Partial<Pick<Ticket, 'category' | 'subcategory' | 'type' | 'priority' | 'answers' | 'files' | 'assignedTo'>>;
type AppState = {
  session: Session | null;
  login: (role: Role) => void;
  logout: () => void;
  tickets: Ticket[];
  loading: boolean;
  loadError: string;
  refresh: () => Promise<void>;
  createTicket: (input: TicketInput, files?: readonly File[]) => Promise<Ticket>;
  updateTicket: (id: string, patch: ClassificationPatch) => Promise<void>;
  addEntry: (id: string, channel: 'history' | 'notes', text: string, files?: readonly File[]) => Promise<void>;
  changeStatus: (id: string, state: Status, reason?: string) => Promise<void>;
  requestInfo: (id: string, message: string, notify: boolean) => Promise<void>;
  resolveTicket: (id: string, solution: string, saveKnowledge: boolean, files?: readonly File[]) => Promise<void>;
  escalateTicket: (id: string, reason: string, comment: string) => Promise<void>;
  assignTicket: (id: string, agentId: string) => Promise<void>;
  listAgents: () => Promise<AgentOption[]>;
  updateEntry: (ticketId: string, entryId: string, text: string) => Promise<void>;
  deleteEntry: (ticketId: string, entryId: string) => Promise<void>;
  reset: () => void;
};
const AppContext = createContext<AppState | null>(null);

function sessionFromAuth(): Session | null {
  const user = getCurrentUser();
  if (!user || !getToken()) return null;
  return { role: ROLE[user.role] ?? 'empleado', userId: user.id };
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(sessionFromAuth);
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState('');
  useEffect(() => onUnauthorized(() => { setSession(null); setTickets([]); }), []);

  const replace = (ticket: ApiTicket) => setTickets(prev => {
    const mapped = toTicket(ticket);
    return prev.some(t => t.id === mapped.id) ? prev.map(t => t.id === mapped.id ? mapped : t) : [mapped, ...prev];
  });

  const refresh = useCallback(async () => {
    if (!getToken()) return;
    setLoading(true);
    try {
      setTickets((await apiFetch<ApiTicket[]>('/api/v1/tickets')).map(toTicket));
      setLoadError('');
    } catch {
      setLoadError('No se pudieron cargar los tickets. Verifica que el sistema esté en línea.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { if (session) void refresh(); }, [session, refresh]);

  const path = (id: string, suffix = '') => `/api/v1/tickets/${encodeURIComponent(id)}${suffix}`;
  const reload = async (id: string) => replace(await apiFetch<ApiTicket>(path(id)));

  const createTicket = async (input: TicketInput, files: readonly File[] = []): Promise<Ticket> => {
    const created = await apiFetch<ApiTicket>('/api/v1/tickets', { method: 'POST', body: {
      title: input.title.trim(), description: input.description.trim(), category: CATEGORY_API(input.category),
      subcategory: input.subcategory, location: input.location.trim() || null, type: TYPE_API[input.type],
      priority: PRIORITY_API[input.priority], requesterName: input.requester.trim(), answers: input.answers ?? [],
    } });
    if (files.length) await apiUpload(path(created.id, '/adjuntos'), files);
    const fresh = files.length ? await apiFetch<ApiTicket>(path(created.id)) : created;
    replace(fresh);
    return toTicket(fresh);
  };

  const updateTicket = async (id: string, patch: ClassificationPatch) => {
    const body: Record<string, unknown> = {};
    if (patch.category) body.category = CATEGORY_API(patch.category);
    if (patch.subcategory !== undefined) body.subcategory = patch.subcategory;
    if (patch.type) body.type = TYPE_API[patch.type];
    if (patch.priority) body.priority = PRIORITY_API[patch.priority];
    if (patch.answers) body.answers = patch.answers;
    if (Object.keys(body).length) replace(await apiFetch<ApiTicket>(path(id), { method: 'PATCH', body }));
    else await reload(id); // p. ej. después de subir adjuntos
  };

  const addEntry = async (id: string, channel: 'history' | 'notes', text: string, files: readonly File[] = []) => {
    if (!text.trim()) return;
    const ticket = await apiFetch<ApiTicket>(path(id, '/comentarios'), { method: 'POST', body: { text: text.trim(), internal: channel === 'notes' } });
    if (files.length) {
      const mine = [...ticket.events].reverse().find(e => e.authorId === session?.userId);
      await apiUpload(path(id, `/adjuntos${mine ? `?event_id=${mine.id}` : ''}`), files);
      await reload(id);
    } else replace(ticket);
  };

  const changeStatus = async (id: string, status: Status, reason?: string) => {
    if (status !== 'En proceso') throw new Error('Usa la acción correspondiente para este cambio de estado.');
    replace(await apiFetch<ApiTicket>(path(id, '/estado'), { method: 'POST', body: { status: 'en_proceso', reason } }));
  };

  const requestInfo = async (id: string, message: string, notify: boolean) =>
    replace(await apiFetch<ApiTicket>(path(id, '/solicitar-info'), { method: 'POST', body: { message, notify } }));

  const resolveTicket = async (id: string, solution: string, saveKnowledge: boolean, files: readonly File[] = []) => {
    if (files.length) await apiUpload(path(id, '/adjuntos'), files);
    replace(await apiFetch<ApiTicket>(path(id, '/resolver'), { method: 'POST', body: { solution, saveKnowledge } }));
  };

  const escalateTicket = async (id: string, reason: string, comment: string) => {
    await apiFetch<ApiTicket>(path(id, '/escalar'), { method: 'POST', body: { reason, comment: comment || null } });
    await refresh(); // un agente deja de ver el ticket al escalarlo
  };

  const assignTicket = async (id: string, agentId: string) =>
    replace(await apiFetch<ApiTicket>(path(id, '/asignar'), { method: 'POST', body: { agentId } }));

  const listAgents = () => apiFetch<AgentOption[]>('/api/v1/tickets/agentes');

  const updateEntry = async (ticketId: string, entryId: string, text: string) => {
    if (!text.trim()) return;
    replace(await apiFetch<ApiTicket>(path(ticketId, `/comentarios/${entryId}`), { method: 'PATCH', body: { text: text.trim() } }));
  };

  const deleteEntry = async (ticketId: string, entryId: string) =>
    replace(await apiFetch<ApiTicket>(path(ticketId, `/comentarios/${entryId}`), { method: 'DELETE' }));

  const login = (role: Role) => setSession({ role, userId: getCurrentUser()?.id ?? '' });
  const logout = () => { backendLogout(); setSession(null); setTickets([]); };

  return <AppContext.Provider value={{ session, login, logout, tickets, loading, loadError, refresh, createTicket, updateTicket, addEntry,
    changeStatus, requestInfo, resolveTicket, escalateTicket, assignTicket, listAgents, updateEntry, deleteEntry, reset: () => void refresh() }}>
    {children}
  </AppContext.Provider>;
}
export function useApp() { const state = useContext(AppContext); if (!state) throw new Error('AppProvider required'); return state; }
