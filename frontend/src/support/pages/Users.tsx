import { useEffect, useMemo, useRef, useState } from 'react';
import { Copy, Download, FileUp, KeyRound, Search, UserPlus, Users as UsersIcon } from 'lucide-react';
import {
  ROLE_LABEL, createUser, translateMessage, downloadText, humanError, importUsers, listUsers, temporaryPassword, toCsv, updateUser,
  type AdminUser, type BackendRole, type ImportResult,
} from '../../services/adminService';
import { Badge, Button, Modal, TextField } from '../components/UI';

const SAMPLE = 'nombre,correo,rol,contraseña\nAna Pérez,ana.perez@tsupp.mx,empleado,\nLuis Gómez,luis.gomez@tsupp.mx,agente,\n';

function Secret({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="secret">
      <span>{value}</span>
      <button aria-label="Copiar" onClick={() => { void navigator.clipboard?.writeText(value); setCopied(true); }}>
        <Copy size={15} /> {copied ? 'Copiado' : ''}
      </button>
    </div>
  );
}

function CreateUserModal({ onClose, onCreated }: { onClose: () => void; onCreated: (u: AdminUser, password: string) => void }) {
  const [form, setForm] = useState({ name: '', email: '', role: 'employee' as BackendRole, password: '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const generate = () => {
    const bytes = crypto.getRandomValues(new Uint8Array(12));
    setForm(f => ({ ...f, password: btoa(String.fromCharCode(...bytes)).replace(/[+/=]/g, '') + '-Ts1' }));
  };
  const submit = async () => {
    setBusy(true); setError('');
    try { onCreated(await createUser(form), form.password); }
    catch (err) { setError(humanError(err)); }
    finally { setBusy(false); }
  };
  return (
    <Modal title="Nuevo usuario" onClose={onClose}>
      <div className="form-grid">
        <label>Nombre completo<TextField value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></label>
        <label>Correo institucional<TextField type="email" value={form.email} onChange={e => setForm({ ...form, email: e.target.value })} /></label>
        <label>Rol
          <select value={form.role} onChange={e => setForm({ ...form, role: e.target.value as BackendRole })}>
            {(Object.keys(ROLE_LABEL) as BackendRole[]).map(r => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
          </select>
        </label>
        <label>Contraseña inicial (mínimo 12 caracteres)
          <div style={{ display: 'flex', gap: 8 }}>
            <TextField value={form.password} onChange={e => setForm({ ...form, password: e.target.value })} />
            <Button variant="secondary" type="button" onClick={generate}>Generar</Button>
          </div>
        </label>
        {error && <p className="error-text">{error}</p>}
      </div>
      <div className="modal-buttons">
        <Button variant="quiet" onClick={onClose}>Cancelar</Button>
        <Button disabled={busy || form.name.trim().length < 2 || !form.email.includes('@') || form.password.length < 12} onClick={submit}>
          {busy ? 'Creando…' : 'Crear usuario'}
        </Button>
      </div>
    </Modal>
  );
}

function ImportModal({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [csv, setCsv] = useState('');
  const [fileName, setFileName] = useState('');
  const [preview, setPreview] = useState<ImportResult | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const readFile = async (file: File) => {
    setFileName(file.name); setPreview(null); setResult(null); setError('');
    const text = await file.text();
    setCsv(text);
    try { setPreview(await importUsers(text, true)); } catch (err) { setError(humanError(err)); }
  };
  const confirm = async () => {
    setBusy(true); setError('');
    try { setResult(await importUsers(csv, false)); onDone(); } catch (err) { setError(humanError(err)); }
    finally { setBusy(false); }
  };
  const shown = result ?? preview;
  const credentials = result?.rows.filter(r => r.temporary_password) ?? [];

  return (
    <Modal title="Importar usuarios desde CSV" onClose={onClose}>
      <div className="modal-body">
        {!result && (
          <>
            <p className="modal-explainer">Columnas: <b>nombre, correo, rol</b> y opcionalmente <b>contraseña</b>. El rol puede ser empleado, agente o supervisor. Si no pones contraseña se genera una temporal y se muestra <b>una sola vez</b>.</p>
            <div className="dropzone" onClick={() => input.current?.click()}>
              <FileUp size={24} />
              {fileName || 'Elegir archivo .csv'}
              <small>Primero se valida sin crear nada; después confirmas.</small>
            </div>
            <input ref={input} type="file" accept=".csv,text/csv" hidden onChange={e => e.target.files?.[0] && void readFile(e.target.files[0])} />
            <p style={{ marginTop: 10 }}><button className="btn btn-quiet" onClick={() => downloadText('plantilla-usuarios.csv', SAMPLE)}><Download size={15} /> Descargar plantilla</button></p>
          </>
        )}
        {shown && (
          <>
            <div className="import-summary">
              {shown.dry_run ? <Badge tone="green">{shown.valid} listos para crear</Badge> : <Badge tone="green">{shown.created} creados</Badge>}
              <Badge tone="neutral">{shown.existing} ya existían</Badge>
              <Badge tone={shown.errors ? 'red' : 'neutral'}>{shown.errors} con error</Badge>
            </div>
            <div className="admin-table-wrap"><table className="admin-table">
              <thead><tr><th>Línea</th><th>Nombre</th><th>Correo</th><th>Rol</th><th>Resultado</th></tr></thead>
              <tbody>{shown.rows.map(r => (
                <tr key={r.line}><td>{r.line}</td><td>{r.name}</td><td>{r.email}</td><td>{ROLE_LABEL[r.role as BackendRole] ?? r.role}</td>
                  <td>{r.status === 'error' ? <span className="error-text">{translateMessage(r.message)}</span>
                    : <Badge tone={r.status === 'existe' ? 'neutral' : 'green'}>{r.status}</Badge>}</td></tr>
              ))}</tbody>
            </table></div>
          </>
        )}
        {credentials.length > 0 && (
          <div className="notice-box" style={{ color: '#8a4b1f' }}>
            <KeyRound size={16} />
            <div>Se generaron {credentials.length} contraseñas temporales. Descárgalas ahora: no se volverán a mostrar.
              <div style={{ marginTop: 8 }}>
                <Button variant="secondary" onClick={() => downloadText('credenciales-temporales.csv', toCsv(credentials.map(c => ({ nombre: c.name, correo: c.email, contraseña_temporal: c.temporary_password }))))}>
                  <Download size={15} /> Descargar credenciales
                </Button>
              </div>
            </div>
          </div>
        )}
        {error && <p className="error-text">{error}</p>}
      </div>
      <div className="modal-buttons">
        <Button variant="quiet" onClick={onClose}>{result ? 'Cerrar' : 'Cancelar'}</Button>
        {!result && <Button disabled={busy || !preview || preview.valid === 0} onClick={confirm}>{busy ? 'Creando…' : `Crear ${preview?.valid ?? 0} cuentas`}</Button>}
      </div>
    </Modal>
  );
}

export default function Users() {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [role, setRole] = useState<'all' | BackendRole>('all');
  const [modal, setModal] = useState<'create' | 'import' | null>(null);
  const [secret, setSecret] = useState<{ who: string; password: string } | null>(null);

  const reload = () => listUsers().then(setUsers).catch(err => setError(humanError(err)));
  useEffect(() => { void reload(); }, []);

  const shown = useMemo(() => users
    .filter(u => role === 'all' || u.role === role)
    .filter(u => `${u.name} ${u.email}`.toLocaleLowerCase('es').includes(query.toLocaleLowerCase('es').trim())), [users, role, query]);

  const patch = async (u: AdminUser, body: Partial<AdminUser>) => {
    setError('');
    try { const updated = await updateUser(u.id, body); setUsers(list => list.map(x => (x.id === u.id ? updated : x))); }
    catch (err) { setError(humanError(err)); }
  };
  const resetPassword = async (u: AdminUser) => {
    if (!window.confirm(`¿Generar una contraseña temporal para ${u.name}? La actual dejará de funcionar.`)) return;
    try { setSecret({ who: u.name, password: (await temporaryPassword(u.id)).temporary_password }); }
    catch (err) { setError(humanError(err)); }
  };

  return (
    <div className="admin-screen">
      <div className="admin-head">
        <div>
          <h1>Usuarios</h1>
          <p>Cuentas del servicio <b>identity</b>. Solo el supervisor puede dar de alta, cambiar roles o desactivar.</p>
        </div>
        <div className="admin-actions">
          <Button variant="secondary" onClick={() => downloadText('usuarios.csv', toCsv(users.map(u => ({ nombre: u.name, correo: u.email, rol: ROLE_LABEL[u.role], activo: u.is_active ? 'sí' : 'no' }))))}><Download size={16} /> Exportar</Button>
          <Button variant="secondary" onClick={() => setModal('import')}><FileUp size={16} /> Importar CSV</Button>
          <Button onClick={() => setModal('create')}><UserPlus size={16} /> Nuevo usuario</Button>
        </div>
      </div>

      <section className="panel">
        <div className="admin-toolbar">
          <div style={{ position: 'relative', flex: 1, maxWidth: 340 }}>
            <Search size={15} style={{ position: 'absolute', left: 11, top: 13, color: '#c09a84' }} />
            <TextField placeholder="Buscar por nombre o correo" value={query} onChange={e => setQuery(e.target.value)} style={{ paddingLeft: 32 }} />
          </div>
          <select value={role} onChange={e => setRole(e.target.value as typeof role)} aria-label="Filtrar por rol">
            <option value="all">Todos los roles</option>
            {(Object.keys(ROLE_LABEL) as BackendRole[]).map(r => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
          </select>
          <span className="muted"><UsersIcon size={14} style={{ verticalAlign: -2 }} /> {shown.length} de {users.length}</span>
        </div>
        {error && <div className="panel-error" style={{ marginBottom: 12 }}>{error}</div>}
        <div className="admin-table-wrap">
          <table className="admin-table">
            <thead><tr><th>Nombre</th><th>Correo</th><th>Rol</th><th>Aviso de privacidad</th><th>Activo</th><th></th></tr></thead>
            <tbody>
              {shown.map(u => (
                <tr key={u.id}>
                  <td><b>{u.name}</b></td>
                  <td className="mono">{u.email}</td>
                  <td>
                    <select value={u.role} onChange={e => void patch(u, { role: e.target.value as BackendRole })} aria-label={`Rol de ${u.name}`}
                      style={{ border: '1px solid #ecdcd1', borderRadius: 7, padding: '6px 8px', background: '#fff', color: '#7b4d34', fontSize: 12 }}>
                      {(Object.keys(ROLE_LABEL) as BackendRole[]).map(r => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                    </select>
                  </td>
                  <td>{u.privacy_accepted ? <Badge tone="green">Aceptado</Badge> : <Badge>Pendiente</Badge>}</td>
                  <td><button className={`switch ${u.is_active ? 'on' : ''}`} aria-label={u.is_active ? 'Desactivar' : 'Activar'} onClick={() => void patch(u, { is_active: !u.is_active })} /></td>
                  <td><button className="btn btn-quiet" onClick={() => void resetPassword(u)}><KeyRound size={14} /> Contraseña temporal</button></td>
                </tr>
              ))}
              {!shown.length && <tr><td colSpan={6} className="muted">No hay usuarios que coincidan.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>

      {modal === 'create' && <CreateUserModal onClose={() => setModal(null)} onCreated={(u, password) => { setModal(null); setUsers(list => [...list, u].sort((a, b) => a.name.localeCompare(b.name))); setSecret({ who: u.name, password }); }} />}
      {modal === 'import' && <ImportModal onClose={() => setModal(null)} onDone={() => void reload()} />}
      {secret && (
        <Modal title="Contraseña para entregar" onClose={() => setSecret(null)}>
          <p className="modal-explainer">Entrega esta contraseña a <b>{secret.who}</b> por un medio seguro. No se volverá a mostrar.</p>
          <Secret value={secret.password} />
          <div className="modal-buttons"><Button onClick={() => setSecret(null)}>Listo</Button></div>
        </Modal>
      )}
    </div>
  );
}
