import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { Bot, BookOpen, Database, Download, ScrollText, Search, TicketCheck, Users } from 'lucide-react';
import {
  ROLE_LABEL, downloadText, fmtDate, humanError, listAiInvocations, listAllTickets, listAudit, listKbDocuments,
  listUsers, toCsv, type AdminUser,
} from '../../services/adminService';
import { Badge, Button, TextField } from '../components/UI';

type Column = { key: string; label: string; render?: (v: unknown, row: Record<string, unknown>) => ReactNode; mono?: boolean };
type Source = {
  id: string; label: string; icon: ReactNode; service: string; endpoint: string; db: string;
  load: () => Promise<Record<string, unknown>[]>; columns: Column[];
};

const yesNo = (v: unknown) => (v ? <Badge tone="green">sí</Badge> : <Badge>no</Badge>);
const DOC_STATUS: Record<string, [string, 'green' | 'orange' | 'red']> = {
  authorized: ['Autorizado', 'green'], draft: ['Borrador', 'orange'], revoked: ['Revocado', 'red'],
};

function sources(names: Record<string, string>): Source[] {
  const who = (id: unknown) => (id ? names[String(id)] ?? String(id).slice(0, 8) : 'sistema');
  return [
    {
      id: 'usuarios', label: 'Usuarios', icon: <Users size={15} />, service: 'identity', endpoint: 'GET /api/v1/admin/users', db: 'identity-db · tabla users',
      load: () => listUsers() as unknown as Promise<Record<string, unknown>[]>,
      columns: [
        { key: 'name', label: 'Nombre' }, { key: 'email', label: 'Correo', mono: true },
        { key: 'role', label: 'Rol', render: v => ROLE_LABEL[v as keyof typeof ROLE_LABEL] ?? String(v) },
        { key: 'is_active', label: 'Activo', render: yesNo }, { key: 'privacy_accepted', label: 'Privacidad', render: yesNo },
        { key: 'id', label: 'ID', mono: true },
      ],
    },
    {
      id: 'tickets', label: 'Tickets', icon: <TicketCheck size={15} />, service: 'tickets', endpoint: 'GET /api/v1/tickets', db: 'tickets-db · tabla tickets',
      load: () => listAllTickets().then(rows => rows.map(t => ({
        id: t.id, title: t.title, status: t.statusLabel, priority: t.priority, category: t.category,
        requester: t.requester?.name, technician: t.technician?.name ?? '—', createdAt: t.createdAt, slaDueAt: t.slaDueAt,
      }))),
      columns: [
        { key: 'id', label: 'Folio', mono: true }, { key: 'title', label: 'Título' }, { key: 'status', label: 'Estado' },
        { key: 'priority', label: 'Prioridad' }, { key: 'category', label: 'Categoría' }, { key: 'requester', label: 'Solicitante' },
        { key: 'technician', label: 'Técnico' }, { key: 'createdAt', label: 'Creado', render: v => fmtDate(v as string) },
        { key: 'slaDueAt', label: 'Vence SLA', render: v => fmtDate(v as string) },
      ],
    },
    {
      id: 'documentos', label: 'Documentos KB', icon: <BookOpen size={15} />, service: 'kb-ai', endpoint: 'GET /api/v1/kb/documentos', db: 'kb-db · tablas kb_document y kb_document_version',
      load: () => listKbDocuments() as unknown as Promise<Record<string, unknown>[]>,
      columns: [
        { key: 'id', label: 'ID', mono: true }, { key: 'title', label: 'Título' }, { key: 'category', label: 'Categoría' },
        { key: 'status', label: 'Estado', render: v => { const [l, t] = DOC_STATUS[String(v)] ?? [String(v), 'orange']; return <Badge tone={t}>{l}</Badge>; } },
        { key: 'current_version', label: 'Versión' }, { key: 'authorized_version', label: 'Autorizada', render: v => (v ?? '—') as ReactNode },
        { key: 'source_file', label: 'Archivo origen', mono: true, render: v => (v ?? '—') as ReactNode },
        { key: 'approved_by_name', label: 'Autorizó', render: v => (v ?? '—') as ReactNode },
        { key: 'updated_at', label: 'Actualizado', render: v => fmtDate(v as string) },
      ],
    },
    {
      id: 'auditoria', label: 'Auditoría', icon: <ScrollText size={15} />, service: 'identity', endpoint: 'GET /api/v1/admin/audit', db: 'identity-db · tabla audit_events',
      load: () => listAudit(100) as unknown as Promise<Record<string, unknown>[]>,
      columns: [
        { key: 'timestamp', label: 'Fecha', render: v => fmtDate(v as string) },
        { key: 'actor_id', label: 'Quién', render: v => who(v) }, { key: 'action', label: 'Acción', mono: true },
        { key: 'target', label: 'Sobre', mono: true },
      ],
    },
    {
      id: 'ia', label: 'Uso de la IA', icon: <Bot size={15} />, service: 'kb-ai', endpoint: 'GET /api/v1/ia/invocaciones', db: 'kb-db · tabla ai_invocation',
      load: () => listAiInvocations(100) as unknown as Promise<Record<string, unknown>[]>,
      columns: [
        { key: 'created_at', label: 'Fecha', render: v => fmtDate(v as string) },
        { key: 'user_id', label: 'Usuario', render: v => who(v) }, { key: 'role', label: 'Rol' },
        { key: 'abstained', label: 'Resultado', render: v => (v ? <Badge>Sin información</Badge> : <Badge tone="green">Respondió</Badge>) },
        { key: 'max_similarity', label: 'Similitud', render: v => (typeof v === 'number' ? v.toFixed(2) : '—') },
        { key: 'latency_ms', label: 'Tiempo (ms)' },
        { key: 'sources', label: 'Fuentes', mono: true, render: v => (Array.isArray(v) ? v.map((s: { document_id: string }) => s.document_id).join(', ') : '') || '—' },
      ],
    },
  ];
}

export default function DataExplorer() {
  const [names, setNames] = useState<Record<string, string>>({});
  const all = useMemo(() => sources(names), [names]);
  const [active, setActive] = useState('usuarios');
  // Las filas se guardan junto con la pestaña de la que vienen: nunca se dibujan con columnas de otra.
  const [data, setData] = useState<{ tab: string; rows: Record<string, unknown>[] }>({ tab: '', rows: [] });
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [query, setQuery] = useState('');
  const source = all.find(s => s.id === active)!;

  // Nombres para mostrar "quién" en auditoría e IA (los datos de usuario son de identity).
  useEffect(() => { listUsers().then((us: AdminUser[]) => setNames(Object.fromEntries(us.map(u => [u.id, u.name])))).catch(() => undefined); }, []);

  useEffect(() => {
    let alive = true;
    setLoading(true); setError(''); setQuery('');
    source.load().then(r => alive && setData({ tab: active, rows: r })).catch(err => alive && setError(humanError(err))).finally(() => alive && setLoading(false));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active]);

  const rows = data.tab === active ? data.rows : [];
  const filtered = rows.filter(r => !query.trim() || JSON.stringify(r).toLocaleLowerCase('es').includes(query.toLocaleLowerCase('es').trim()));

  return (
    <div className="admin-screen">
      <div className="admin-head">
        <div>
          <h1>Datos del sistema</h1>
          <p>Consulta de solo lectura. Cada tabla se obtiene de la API del servicio dueño de esos datos; el navegador nunca se conecta a una base.</p>
        </div>
        <Button variant="secondary" disabled={!filtered.length} onClick={() => downloadText(`${source.id}.csv`, toCsv(filtered))}><Download size={16} /> Exportar CSV</Button>
      </div>
      <section className="panel">
        <div className="admin-tabs">
          {all.map(s => <button key={s.id} className={s.id === active ? 'active' : ''} onClick={() => setActive(s.id)}>{s.icon}{s.label}</button>)}
        </div>
        <p className="source"><Database size={12} style={{ verticalAlign: -2 }} /> Servicio <code>{source.service}</code> · <code>{source.endpoint}</code> · dueño de <code>{source.db}</code></p>
        <div className="admin-toolbar">
          <div style={{ position: 'relative', flex: 1, maxWidth: 340 }}>
            <Search size={15} style={{ position: 'absolute', left: 11, top: 13, color: '#c09a84' }} />
            <TextField placeholder="Filtrar filas" value={query} onChange={e => setQuery(e.target.value)} style={{ paddingLeft: 32 }} />
          </div>
          <span className="muted">{filtered.length} filas</span>
        </div>
        {error && <div className="panel-error">{error}</div>}
        {loading && <div className="panel-loading">Cargando…</div>}
        {!loading && !error && data.tab === active && (
          <div className="admin-table-wrap" style={{ maxHeight: '62vh' }}>
            <table className="admin-table">
              <thead><tr>{source.columns.map(c => <th key={c.key}>{c.label}</th>)}</tr></thead>
              <tbody>
                {filtered.map((r, i) => (
                  <tr key={String(r.id ?? i)}>
                    {source.columns.map(c => <td key={c.key} className={c.mono ? 'mono' : ''}>{c.render ? c.render(r[c.key], r) : String(r[c.key] ?? '—')}</td>)}
                  </tr>
                ))}
                {!filtered.length && <tr><td colSpan={source.columns.length} className="muted">Sin registros.</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
