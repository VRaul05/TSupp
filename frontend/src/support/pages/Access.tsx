import { useNavigate } from 'react-router-dom';
import { useState, type FormEvent } from 'react';
import { Ticket } from 'lucide-react';
import { useApp } from '../context/AppContext';
import { Button } from '../components/UI';
import type { Role } from '../data/tickets';
import { login as backendLogin, type User } from '../../services/authService';

const ROLE_FROM_BACKEND: Record<User['role'], Role> = {
  employee: 'empleado',
  agent: 'agente',
  supervisor: 'supervisor',
};

/** Correo y contraseña contra el servicio identity (JWT). */
function RealAccess() {
  const { login } = useApp();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!email.trim() || !password) { setError('Ingresa tu correo institucional y tu contraseña.'); return; }
    setBusy(true);
    setError('');
    try {
      const result = await backendLogin(email, password);
      if (!result.ok) { setError('Credenciales incorrectas o cuenta bloqueada temporalmente.'); setPassword(''); return; }
      const role = ROLE_FROM_BACKEND[result.user.role];
      if (role === 'empleado') { setError('Tu cuenta es de empleado. Usa el portal del empleado.'); return; }
      login(role);
      navigate(role === 'supervisor' ? '/panel' : '/tickets');
    } catch {
      setError('No pudimos conectar con el servidor. Verifica que el backend de TSupp esté encendido.');
    } finally {
      setBusy(false);
    }
  }

  return <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
    <label htmlFor="email">Correo institucional</label>
    <input id="email" className="text-field" type="email" autoComplete="username" value={email} onChange={e => setEmail(e.target.value)} />
    <label htmlFor="password">Contraseña</label>
    <input id="password" className="text-field" type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} />
    {error && <p className="error-text" role="alert">{error}</p>}
    <Button type="submit" disabled={busy}>{busy ? 'Verificando…' : 'Entrar a la consola'}</Button>
    <small>Acceso para agentes de soporte y supervisores. Las cuentas se administran en TSupp.</small>
  </form>;
}

export default function Access() {
  return <main className="access-view"><div className="access-card">
    <div className="access-symbol"><Ticket size={27} /></div>
    <h1>PUGSTIC</h1>
    <p>Plataforma unificada de gestión de servicios de TI y conocimiento</p>
    <RealAccess />
    <p className="portal-switch"><a href="/login">Ir al portal del empleado</a></p>
  </div></main>;
}
