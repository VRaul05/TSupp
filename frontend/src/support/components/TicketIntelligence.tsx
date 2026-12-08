import { useState } from 'react';
import { AlertTriangle, BookOpen, CheckCircle2, ChevronLeft, Lightbulb, Loader2, ShieldCheck, ThumbsDown, ThumbsUp } from 'lucide-react';
import type { Ticket } from '../data/tickets';
import { ApiError } from '../../services/apiClient';
import { askAssistantForTicket, type AssistantAnswer } from '../../services/aiService';

const CONFIDENCE_LABEL = { alta: 'Similitud alta', media: 'Similitud media', baja: 'Similitud baja' } as const;

type AiState =
  | { phase: 'idle' }
  | { phase: 'loading' }
  | { phase: 'done'; answer: AssistantAnswer }
  | { phase: 'error'; message: string };

/** tickets → kb-ai: el servicio de tickets arma la pregunta y consulta a la IA local (Ollama). */
function LiveSuggestions({ ticket, showInterpretation }: { ticket: Ticket; showInterpretation: boolean }) {
  const [state, setState] = useState<AiState>({ phase: 'idle' });
  const [feedback, setFeedback] = useState<Record<string, 'yes' | 'no'>>({});

  async function run() {
    setState({ phase: 'loading' });
    try {
      const answer = await askAssistantForTicket(ticket.id);
      setState({ phase: 'done', answer });
    } catch (err) {
      const message = err instanceof ApiError && err.status === 503
        ? 'El servicio local de IA (Ollama) no está disponible. Verifica que Ollama esté encendido y con los modelos descargados.'
        : err instanceof ApiError && err.status === 401
          ? 'Tu sesión expiró. Vuelve a iniciar sesión.'
          : 'No se pudo consultar al asistente. Inténtalo de nuevo.';
      setState({ phase: 'error', message });
    }
  }

  if (state.phase === 'idle') {
    return <button className="btn btn-primary" onClick={run}><Lightbulb size={16} /> Consultar a la IA local</button>;
  }
  if (state.phase === 'loading') {
    return <div className="kb-mode-info"><Loader2 size={14} className="spin" /> Buscando en documentos autorizados y generando sugerencias con el modelo local… puede tardar hasta un minuto.</div>;
  }
  if (state.phase === 'error') {
    return <div className="ai-no-answer"><span><AlertTriangle size={14} /> Error</span><strong>{state.message}</strong><button className="btn btn-secondary" onClick={run}>Reintentar</button></div>;
  }

  const { answer } = state;
  return <>
    {showInterpretation && <section className="kb-paper ai-interpret"><h2><BookOpen size={17} /> Interpretación del incidente</h2>
      <p className="muted">{answer.summary ?? answer.message ?? 'Sin interpretación disponible.'}</p></section>}
    <div className="ai-suggestion-title"><h2><Lightbulb size={19} /> Sugerencias de la IA</h2><span>{answer.suggestions.length} disponibles · {answer.model}</span></div>
    {answer.suggestions.map((s, i) => <article className="kb-paper ai-suggestion" key={s.id}>
      <div className="ai-suggestion-top"><span className="kb-state ok"><CheckCircle2 size={12} /> Fuente autorizada</span><span>{s.source.docId}</span></div>
      <h3>{i + 1}. {s.title}</h3>
      <ol className="ai-steps">{s.steps.map((step, n) => <li key={n}><span>{n + 1}</span><p>{step}</p></li>)}</ol>
      <div className="ai-source"><BookOpen size={15} /><span><b>{s.source.title}</b><small>{s.source.section} · {CONFIDENCE_LABEL[s.confidence]} ({Math.round(s.source.relevance * 100)}%)</small></span></div>
      <div className="ai-vote"><span>¿Fue útil esta sugerencia?</span>
        <button className={feedback[s.id] === 'yes' ? 'chosen' : ''} onClick={() => setFeedback(v => ({ ...v, [s.id]: 'yes' }))}><ThumbsUp size={14} /> Útil</button>
        <button className={feedback[s.id] === 'no' ? 'chosen' : ''} onClick={() => setFeedback(v => ({ ...v, [s.id]: 'no' }))}><ThumbsDown size={14} /> No útil</button></div>
    </article>)}
    {answer.suggestions.length === 0 && <div className="ai-no-answer"><span><AlertTriangle size={14} /> Sin respuesta</span>
      <strong>{answer.message ?? 'No hay documentos autorizados suficientemente relacionados con este ticket.'}</strong>
      <p>Autoriza artículos de la base de conocimiento (supervisor) para que la IA pueda usarlos.</p></div>}
    {answer.warning && <p className="ai-feedback">{answer.warning}</p>}
    <button className="btn btn-quiet" onClick={run}>Volver a consultar</button>
  </>;
}

export default function TicketIntelligence({ ticket }: { ticket: Ticket }) {
  const [shown, setShown] = useState(false);
  const [requested, setRequested] = useState(false);

  return <div className="ai-panel">
    <div className="ai-notice"><ShieldCheck size={17} /><div><b>La IA solo aconseja; no ejecuta acciones.</b><p>Las sugerencias deben ser verificadas por el técnico antes de aplicarse.</p></div></div>
    <div className="ai-commands">
      <button onClick={() => setShown(value => !value)}><ChevronLeft size={17} />{shown ? 'Ocultar interpretación' : 'Interpretar con IA'}</button>
      <button className="ai-primary" onClick={() => { setShown(true); setRequested(true); }}><Lightbulb size={17} /> Obtener sugerencias</button>
    </div>
    {shown && <LiveSuggestions key={`${ticket.id}-${requested}`} ticket={ticket} showInterpretation />}
  </div>;
}
