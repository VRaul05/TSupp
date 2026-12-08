import { useRef, useState } from 'react';
import { CheckCircle2, FileText, FileUp, X } from 'lucide-react';
import { humanError, uploadKbFile, type UploadResult } from '../../services/adminService';
import { Badge, Button, Modal, TextField } from './UI';

const CATEGORIES = ['General', 'Tecnología / TI', 'Redes y Conectividad', 'Seguridad y Accesos', 'Climatización', 'Audiovisual y Salas', 'Edificio'];
const ROLES = [
  { id: 'empleado', label: 'Empleados' },
  { id: 'agente', label: 'Agentes' },
  { id: 'supervisor', label: 'Supervisores' },
];

type Item = { file: File; status: 'pendiente' | 'subiendo' | 'listo' | 'error'; message?: string; result?: UploadResult };

/** Sube uno o varios archivos a kb-ai. Cada archivo se convierte en un documento (borrador o autorizado). */
export default function KbUploadModal({ isSupervisor, onClose, onUploaded }: { isSupervisor: boolean; onClose: () => void; onUploaded: () => void }) {
  const [items, setItems] = useState<Item[]>([]);
  const [category, setCategory] = useState('General');
  const [roles, setRoles] = useState(['empleado', 'agente', 'supervisor']);
  const [authorize, setAuthorize] = useState(isSupervisor);
  const [title, setTitle] = useState('');
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const add = (files: FileList | null) => {
    if (!files) return;
    const next = Array.from(files).map(file => ({ file, status: 'pendiente' as const }));
    setItems(list => [...list.filter(i => i.status !== 'listo'), ...next].slice(0, 20));
  };
  const upload = async () => {
    setBusy(true);
    let any = false;
    for (let i = 0; i < items.length; i++) {
      if (items[i].status === 'listo') continue;
      setItems(list => list.map((it, j) => (j === i ? { ...it, status: 'subiendo' } : it)));
      try {
        const result = await uploadKbFile(items[i].file, { title: items.length === 1 ? title : undefined, category, roles, authorize });
        any = true;
        setItems(list => list.map((it, j) => (j === i ? { ...it, status: 'listo', result } : it)));
      } catch (err) {
        setItems(list => list.map((it, j) => (j === i ? { ...it, status: 'error', message: humanError(err) } : it)));
      }
    }
    setBusy(false);
    if (any) onUploaded();
  };
  const pending = items.some(i => i.status === 'pendiente' || i.status === 'error');

  return (
    <Modal title="Subir archivos al conocimiento" onClose={onClose}>
      <div className="modal-body">
        <p className="modal-explainer">Formatos: <b>.md, .txt, .pdf y .docx</b> (máx. 10 MB). El texto se convierte en un artículo. {isSupervisor
          ? 'Si lo autorizas al subirlo, la IA lo puede usar de inmediato.'
          : 'Queda como borrador hasta que un supervisor lo autorice; solo entonces lo usa la IA.'}</p>
        <div
          className={`dropzone ${drag ? 'drag' : ''}`}
          onClick={() => input.current?.click()}
          onDragOver={e => { e.preventDefault(); setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={e => { e.preventDefault(); setDrag(false); add(e.dataTransfer.files); }}
        >
          <FileUp size={26} />
          Arrastra archivos aquí o haz clic para elegirlos
          <small>Hasta 20 archivos por vez</small>
        </div>
        <input ref={input} type="file" multiple hidden accept=".md,.markdown,.txt,.pdf,.docx" onChange={e => { add(e.target.files); e.target.value = ''; }} />

        {items.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 7, margin: '12px 0' }}>
            {items.map((it, i) => (
              <div className="file-row" key={`${it.file.name}-${i}`}>
                <span className="file-icon"><FileText size={16} /></span>
                <div className="file-details">
                  <b>{it.file.name}</b>
                  <small>{it.status === 'listo' && it.result
                    ? `${it.result.id} · ${it.result.status === 'authorized' ? `autorizado (${it.result.authorization?.chunks ?? 0} fragmentos para la IA)` : 'borrador'}`
                    : it.status === 'error' ? it.message : `${Math.ceil(it.file.size / 1024)} KB`}</small>
                </div>
                {it.status === 'listo' ? <CheckCircle2 size={17} color="#319c66" />
                  : it.status === 'subiendo' ? <Badge tone="orange">Subiendo…</Badge>
                  : it.status === 'error' ? <Badge tone="red">Error</Badge>
                  : <button aria-label="Quitar" onClick={() => setItems(list => list.filter((_, j) => j !== i))}><X size={15} /></button>}
              </div>
            ))}
          </div>
        )}

        <div className="form-grid" style={{ marginTop: 10 }}>
          {items.length === 1 && <label>Título (opcional)<TextField placeholder="Se toma del primer encabezado o del nombre del archivo" value={title} onChange={e => setTitle(e.target.value)} /></label>}
          <label>Categoría
            <select value={category} onChange={e => setCategory(e.target.value)}>{CATEGORIES.map(c => <option key={c}>{c}</option>)}</select>
          </label>
          <div>
            <span className="select-label" style={{ marginTop: 0 }}>Visible para</span>
            <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', fontSize: 12, color: '#6f4836' }}>
              {ROLES.map(r => (
                <label key={r.id} style={{ flexDirection: 'row', alignItems: 'center', fontWeight: 600 }}>
                  <input type="checkbox" checked={roles.includes(r.id)} onChange={e => setRoles(list => (e.target.checked ? [...list, r.id] : list.filter(x => x !== r.id)))} /> {r.label}
                </label>
              ))}
            </div>
          </div>
          {isSupervisor && (
            <label style={{ flexDirection: 'row', alignItems: 'center', gap: 9, fontWeight: 700 }}>
              <button type="button" className={`switch ${authorize ? 'on' : ''}`} onClick={() => setAuthorize(a => !a)} aria-label="Autorizar al subir" />
              Autorizar al subir (la IA lo usa de inmediato)
            </label>
          )}
        </div>
      </div>
      <div className="modal-buttons">
        <Button variant="quiet" onClick={onClose}>Cerrar</Button>
        <Button disabled={busy || !pending || roles.length === 0} onClick={upload}>{busy ? 'Subiendo…' : 'Subir'}</Button>
      </div>
    </Modal>
  );
}
