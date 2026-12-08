import { useEffect, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Activity, AlertTriangle, BookOpen, Bot, CheckCircle2, Clock3, Gauge, RefreshCw, Server, Star, TicketCheck, Users,
} from 'lucide-react';
import {
  humanError, identityStats, kbStats, registryStatus, ticketStats,
  type IdentityStats, type KbStats, type RegistryStatus, type TicketStats,
} from '../../services/adminService';
import { Button } from '../components/UI';

type Load<T> = { data: T | null; error: string | null; loading: boolean };

/** Cada panel carga de SU servicio; si uno falla, los demás siguen funcionando. */
function useLoad<T>(fn: () => Promise<T>, tick: number): Load<T> {
  const [state, setState] = useState<Load<T>>({ data: null, error: null, loading: true });
  useEffect(() => {
    let alive = true;
    fn().then(data => alive && setState({ data, error: null, loading: false }))
      .catch(err => alive && setState({ data: null, error: humanError(err), loading: false }));
    return () => { alive = false; };
  }, [fn, tick]);
  return state;
}

const STATUS_LABEL: Record<string, string> = {
  nuevo: 'Nuevo', asignado: 'Asignado', en_proceso: 'En proceso', en_espera_usuario: 'En espera',
  escalado: 'Escalado', resuelto: 'Resuelto', cerrado: 'Cerrado', cancelado: 'Cancelado',
};
const PRIORITY_LABEL: Record<string, string> = { critica: 'Crítica', alta: 'Alta', media: 'Media', baja: 'Baja' };
const CATEGORY_LABEL: Record<string, string> = { ti: 'Tecnología', edificio: 'Edificio', otro: 'Otro' };
const SERVICE_LABEL: Record<string, string> = { identity: 'Identidad', 'kb-ai': 'Conocimiento e IA', tickets: 'Tickets' };

function Panel({ title, icon, source, state, children, wide }: {
  title: string; icon: ReactNode; source: string; state: Load<unknown>; children: ReactNode; wide?: boolean;
}) {
  return (
    <section className={`panel ${wide ? 'wide' : ''}`}>
      <h2>{icon}{title}</h2>
      <p className="source">Fuente: <code>{source}</code></p>
      {state.loading && !state.data ? <div className="panel-loading">Cargando…</div>
        : state.error ? <div className="panel-error"><AlertTriangle size={16} /> {state.error}</div>
        : children}
    </section>
  );
}

function Kpi({ label, value, hint, icon, tone }: { label: string; value: ReactNode; hint?: string; icon: ReactNode; tone?: 'alert' | 'good' }) {
  return <div className={`kpi ${tone ? `kpi-${tone}` : ''}`}><small>{icon}{label}</small><strong>{value}</strong>{hint && <span>{hint}</span>}</div>;
}

function HBars({ data, labels }: { data: Record<string, number>; labels?: Record<string, string> }) {
  const entries = Object.entries(data).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...entries.map(([, n]) => n));
  if (!entries.length) return <p className="muted">Sin datos todavía.</p>;
  return (
    <div className="hbars">
      {entries.map(([k, n]) => (
        <div className="hbar" key={k}>
          <span>{labels?.[k] ?? k}</span>
          <div className="hbar-track"><i style={{ width: `${(n / max) * 100}%` }} /></div>
          <b>{n}</b>
        </div>
      ))}
    </div>
  );
}

/** Barras agrupadas por día (últimos 14 días), dos series. */
function DayBars({ rows, a, b, W = 560 }: {
  rows: { day: string; [k: string]: number | string }[];
  a: { key: string; label: string; color: string };
  b: { key: string; label: string; color: string };
  W?: number;
}) {
  const days: string[] = [];
  for (let i = 13; i >= 0; i--) {
    const d = new Date(); d.setDate(d.getDate() - i);
    days.push(d.toISOString().slice(0, 10));
  }
  const byDay = Object.fromEntries(rows.map(r => [r.day, r]));
  const values = days.map(d => [Number(byDay[d]?.[a.key] ?? 0), Number(byDay[d]?.[b.key] ?? 0)]);
  // Escala "redonda": múltiplo de 2 (mínimo 2) para que las marcas sean enteras y distintas.
  const peak = Math.max(...values.flat());
  const max = Math.max(2, Math.ceil(peak / 2) * 2);
  const H = 170, pad = 26, slot = (W - pad) / days.length, bw = Math.min(W > 700 ? 20 : 14, slot / 2 - 3);
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H + 22}`} width="100%" role="img" aria-label={`${a.label} y ${b.label} por día`}>
        {[0, 0.5, 1].map(f => (
          <g key={f}>
            <line x1={pad} x2={W} y1={H - f * (H - 10)} y2={H - f * (H - 10)} stroke="#f3e6dc" />
            <text x={0} y={H - f * (H - 10) + 4} fontSize="10" fill="#b9a194">{Math.round(max * f)}</text>
          </g>
        ))}
        {days.map((d, i) => {
          const x = pad + i * slot + slot / 2;
          const [va, vb] = values[i];
          const ha = (va / max) * (H - 10), hb = (vb / max) * (H - 10);
          return (
            <g key={d}>
              <rect x={x - bw - 1} y={H - ha} width={bw} height={ha} rx={3} fill={a.color}><title>{`${d}: ${va} ${a.label.toLowerCase()}`}</title></rect>
              <rect x={x + 1} y={H - hb} width={bw} height={hb} rx={3} fill={b.color}><title>{`${d}: ${vb} ${b.label.toLowerCase()}`}</title></rect>
              {i % 2 === 0 && <text x={x} y={H + 15} fontSize="10" textAnchor="middle" fill="#a48a7c">{d.slice(8)}/{d.slice(5, 7)}</text>}
            </g>
          );
        })}
      </svg>
      <div className="legend"><span><i style={{ background: a.color }} />{a.label}</span><span><i style={{ background: b.color }} />{b.label}</span></div>
    </>
  );
}

export default function Dashboard() {
  const nav = useNavigate();
  const [tick, setTick] = useState(0);
  const tickets = useLoad<TicketStats>(ticketStats, tick);
  const kb = useLoad<KbStats>(kbStats, tick);
  const ident = useLoad<IdentityStats>(identityStats, tick);
  const reg = useLoad<RegistryStatus>(registryStatus, tick);

  useEffect(() => { const t = window.setInterval(() => setTick(n => n + 1), 30000); return () => window.clearInterval(t); }, []);

  const t = tickets.data, k = kb.data, u = ident.data;
  const pct = (x: number | null | undefined) => (x === null || x === undefined ? '—' : `${Math.round(x * 100)}%`);

  return (
    <div className="admin-screen">
      <div className="admin-head">
        <div>
          <h1>Panel de control</h1>
          <p>Indicadores de atención, conocimiento e IA. Se actualiza cada 30 segundos.</p>
        </div>
        <div className="admin-actions">
          <Button variant="secondary" onClick={() => nav('/usuarios')}><Users size={16} /> Usuarios</Button>
          <Button variant="secondary" onClick={() => nav('/datos')}><Server size={16} /> Datos</Button>
          <Button onClick={() => setTick(n => n + 1)}><RefreshCw size={16} /> Actualizar</Button>
        </div>
      </div>

      <div className="kpi-grid">
        <Kpi icon={<TicketCheck size={14} />} label="Tickets abiertos" value={t ? t.open : '—'} hint={t ? `${t.total} en total` : 'servicio tickets'} />
        <Kpi icon={<AlertTriangle size={14} />} label="SLA vencido" value={t ? t.sla_breached : '—'} tone={t && t.sla_breached > 0 ? 'alert' : undefined} hint="Abiertos fuera de tiempo" />
        <Kpi icon={<Clock3 size={14} />} label="Resolución promedio" value={t?.avg_resolution_hours != null ? (t.avg_resolution_hours < 1 ? `${Math.max(1, Math.round(t.avg_resolution_hours * 60))} min` : `${t.avg_resolution_hours.toFixed(1)} h`) : '—'} hint="Desde la creación" />
        <Kpi icon={<Star size={14} />} label="Calificación" value={t?.avg_rating != null ? `${t.avg_rating} / 5` : '—'} hint="Promedio de los empleados" />
        <Kpi icon={<CheckCircle2 size={14} />} label="Autoservicio" value={pct(t?.requests.self_service_rate)} tone={(t?.requests.self_service_rate ?? 0) >= 0.5 ? 'good' : undefined} hint={t ? `${t.requests.self_service_resolved} de ${t.requests.total} sin ticket` : ''} />
        <Kpi icon={<BookOpen size={14} />} label="Documentos autorizados" value={k ? k.documents.authorized : '—'} hint={k ? `${k.documents.draft} borradores · ${k.chunks} fragmentos` : 'servicio kb-ai'} />
        <Kpi icon={<Bot size={14} />} label="Consultas a la IA" value={k ? k.ai_last_14_days.total : '—'} hint={k ? `Últimos 14 días · ${k.ai_last_14_days.avg_latency_ms ?? '—'} ms promedio` : ''} />
        <Kpi icon={<Users size={14} />} label="Usuarios activos" value={u ? u.active_users : '—'} hint={u ? `${u.logins_last_7_days} inicios de sesión en 7 días` : 'servicio identity'} />
      </div>

      <div className="panel-grid">
        <Panel wide title="Tickets creados y resueltos" icon={<Activity size={17} />} source="tickets · GET /api/v1/tickets/estadisticas" state={tickets}>
          {t && <DayBars W={window.innerWidth < 800 ? 560 : 1100} rows={t.by_day} a={{ key: 'created', label: 'Creados', color: '#f89027' }} b={{ key: 'resolved', label: 'Resueltos', color: '#5b9c74' }} />}
        </Panel>
        <Panel title="Por estado" icon={<Gauge size={17} />} source="tickets · by_status" state={tickets}>
          {t && <HBars data={t.by_status} labels={STATUS_LABEL} />}
        </Panel>
        <Panel title="Por prioridad y categoría" icon={<AlertTriangle size={17} />} source="tickets · by_priority / by_category" state={tickets}>
          {t && <><HBars data={t.by_priority} labels={PRIORITY_LABEL} /><div style={{ height: 14 }} /><HBars data={t.by_category} labels={CATEGORY_LABEL} /></>}
        </Panel>
        <Panel title="Respuestas de la IA" icon={<Bot size={17} />} source="kb-ai · GET /api/v1/kb/estadisticas" state={kb}>
          {k && <>
            <DayBars rows={k.ai_last_14_days.by_day} a={{ key: 'answered', label: 'Respondió', color: '#f89027' }} b={{ key: 'abstained', label: 'Sin información', color: '#e2c3ad' }} />
            <p className="muted" style={{ marginBottom: 0 }}>Modelos: {k.chat_model} (respuestas) · {k.embedding_model} (búsqueda)</p>
          </>}
        </Panel>
        <Panel title="Carga por agente" icon={<Users size={17} />} source="tickets · agents" state={tickets}>
          {t && (t.agents.length ? (
            <div className="admin-table-wrap"><table className="admin-table">
              <thead><tr><th>Agente</th><th>Abiertos</th><th>Atendidos</th></tr></thead>
              <tbody>{t.agents.map(a => <tr key={a.name}><td>{a.name}</td><td>{a.open}</td><td>{a.resolved}</td></tr>)}</tbody>
            </table></div>
          ) : <p className="muted">Aún no hay tickets asignados.</p>)}
        </Panel>
        <Panel wide title="Estado de los servicios" icon={<Server size={17} />} source="registry · GET /api/v1/registro" state={reg}>
          {reg.data && (
            <div className="svc-list">
              {['identity', 'kb-ai', 'tickets'].map(name => {
                const inst = reg.data!.services[name]?.[0];
                const up = inst?.status === 'up';
                return (
                  <div key={name} className={`svc ${up ? '' : 'down'}`}>
                    <b><i />{SERVICE_LABEL[name]} <span className="mono" style={{ display: 'inline', marginLeft: 'auto' }}>{name}</span></b>
                    <span>{inst ? `${up ? 'En línea' : 'Sin latido'} · último latido hace ${Math.round(inst.seconds_since_heartbeat)} s` : 'No registrado'}</span>
                  </div>
                );
              })}
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
