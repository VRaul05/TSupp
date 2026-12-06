/**
 * Base de conocimiento del portal de soporte, conectada al servicio kb-ai.
 *   GET  /api/v1/kb/documentos                    lista
 *   GET  /api/v1/kb/documentos/{id}/versiones     historial (agentes y supervisores)
 *   POST /api/v1/kb/documentos                    nuevo borrador
 *   POST /api/v1/kb/documentos/{id}/versiones     nueva versión (borrador)
 *   POST /api/v1/kb/documentos/{id}/autorizar|revocar   (solo supervisor)
 * Los artículos se guardan como Markdown; aquí se convierten a la estructura de
 * la pantalla (resumen, requisitos, pasos y comando) y de regreso.
 */
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import type { KnowledgeArticle, KnowledgeCategory, KnowledgeStatus, KnowledgeVersion } from '../data/knowledge';
import { apiFetch, getToken } from '../../services/apiClient';

interface ApiDoc {
  id: string; title: string; category: string; subcategory: string | null; status: 'draft' | 'authorized' | 'revoked';
  current_version: number; authorized_version: number | null; displayed_version: number; created_at: string;
  created_by_name: string | null; approved_by_name: string | null; change_note: string | null; updated_at: string;
  excerpt: string; content_md?: string;
}

type KnowledgeContextType = {
  articles: KnowledgeArticle[];
  loading: boolean;
  error: string;
  saveDraft: (article: KnowledgeArticle, note: string) => Promise<void>;
  createDraft: (article: KnowledgeArticle) => Promise<string>;
  setAuthorization: (id: string, status: 'Autorizado' | 'Revocado') => Promise<void>;
  resetKnowledge: () => void;
};
const Context = createContext<KnowledgeContextType | null>(null);

const clean = (text: string) => text.replace(/\*\*|__|`/g, '').trim();
const when = (iso: string) => new Date(iso).toLocaleString('es-MX', { timeZone: 'America/Mexico_City', dateStyle: 'short', timeStyle: 'short' });

/** Markdown → estructura de la pantalla. */
export function parseMarkdown(md: string): Pick<KnowledgeVersion, 'summary' | 'requirements' | 'steps' | 'command'> {
  const lines = md.replace(/\r\n/g, '\n').split('\n');
  const paragraphs: string[] = [];
  const ordered: string[] = [];
  const bullets: string[] = [];
  const pasoHeadings: string[] = [];
  const sections: string[] = [];
  let command: string | undefined;
  let inCode = false;
  let code: string[] = [];
  let buffer: string[] = [];
  const flush = () => { if (buffer.length) { paragraphs.push(clean(buffer.join(' '))); buffer = []; } };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.trim().startsWith('```')) {
      if (inCode) { command ??= code.join('\n').trim(); code = []; }
      inCode = !inCode;
      continue;
    }
    if (inCode) { code.push(line); continue; }
    const t = line.trim();
    if (!t) { flush(); continue; }
    const heading = t.match(/^#{2,3}\s+(.*)$/);
    if (heading) {
      flush();
      const title = clean(heading[1]);
      const paso = title.match(/^Paso\s+\d+\.?\s*(.*)$/i);
      const next = lines.slice(i + 1).find(l => l.trim() && !/^#/.test(l.trim()));
      if (paso) pasoHeadings.push(`${paso[1]}${next ? ': ' + clean(next.replace(/^[-*\d.]+\s*/, '')) : ''}`);
      else sections.push(title);
      continue;
    }
    if (/^#\s/.test(t)) { flush(); continue; }
    const num = t.match(/^\d+[.)]\s+(.*)$/);
    if (num) { flush(); ordered.push(clean(num[1])); continue; }
    const bullet = t.match(/^[-*]\s+(.*)$/);
    if (bullet) { flush(); bullets.push(clean(bullet[1])); continue; }
    buffer.push(t);
  }
  flush();
  const steps = pasoHeadings.length ? pasoHeadings : ordered.length ? ordered : paragraphs.slice(1, 7);
  return {
    summary: paragraphs[0] ?? '',
    requirements: bullets.slice(0, 8),
    steps: steps.length ? steps : sections,
    command,
  };
}

/** Estructura de la pantalla → Markdown que guarda kb-ai. */
export function toMarkdown(title: string, v: KnowledgeVersion): string {
  const parts = [`# ${title.trim()}`, '', v.summary.trim(), ''];
  const requirements = v.requirements.map(r => r.trim()).filter(Boolean);
  if (requirements.length) parts.push('## Requisitos', ...requirements.map(r => `- ${r}`), '');
  parts.push('## Pasos', ...v.steps.map(s => s.trim()).filter(Boolean).map((s, i) => `${i + 1}. ${s}`), '');
  if (v.command?.trim()) parts.push('## Comando', '```', v.command.trim(), '```', '');
  return parts.join('\n');
}

function toVersion(doc: ApiDoc): KnowledgeVersion {
  return {
    version: `v${doc.displayed_version}`,
    date: when(doc.created_at),
    author: doc.created_by_name ?? 'Equipo de soporte',
    note: doc.change_note ?? '',
    ...parseMarkdown(doc.content_md ?? ''),
  };
}

function statusOf(doc: ApiDoc): KnowledgeStatus {
  if (doc.status === 'revoked') return 'Revocado';
  return doc.status === 'authorized' && doc.authorized_version === doc.current_version ? 'Autorizado' : 'Borrador';
}

async function loadArticles(): Promise<KnowledgeArticle[]> {
  const docs = await apiFetch<ApiDoc[]>('/api/v1/kb/documentos');
  return Promise.all(docs.map(async doc => {
    const versions = await apiFetch<ApiDoc[]>(`/api/v1/kb/documentos/${encodeURIComponent(doc.id)}/versiones`).catch(() => [doc]);
    return {
      id: doc.id,
      title: doc.title,
      category: doc.category as KnowledgeCategory,
      subcategory: doc.subcategory ?? '',
      status: statusOf(doc),
      author: versions[versions.length - 1]?.created_by_name ?? 'Equipo de soporte',
      updated: when(doc.updated_at),
      excerpt: doc.excerpt,
      attachments: [],
      versions: versions.map(toVersion),
    };
  }));
}

export function KnowledgeProvider({ children }: { children: ReactNode }) {
  const [articles, setArticles] = useState<KnowledgeArticle[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const reload = useCallback(async () => {
    if (!getToken()) return;
    setLoading(true);
    try {
      setArticles(await loadArticles());
      setError('');
    } catch {
      setError('No se pudo cargar la base de conocimiento.');
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { void reload(); }, [reload]);

  const createDraft = async (article: KnowledgeArticle): Promise<string> => {
    const created = await apiFetch<ApiDoc>('/api/v1/kb/documentos', { method: 'POST', body: {
      title: article.title.trim(), category: article.category, subcategory: article.subcategory || null,
      content_md: toMarkdown(article.title, article.versions[0]), change_note: 'Borrador inicial',
      source_ticket: article.sourceTicket ?? null,
    } });
    await reload();
    return created.id;
  };

  const saveDraft = async (article: KnowledgeArticle, note: string) => {
    await apiFetch(`/api/v1/kb/documentos/${encodeURIComponent(article.id)}/versiones`, { method: 'POST', body: {
      title: article.title.trim(), category: article.category, subcategory: article.subcategory || null,
      content_md: toMarkdown(article.title, article.versions[0]), change_note: note.trim() || 'Actualización del borrador',
    } });
    await reload();
  };

  const setAuthorization = async (id: string, status: 'Autorizado' | 'Revocado') => {
    await apiFetch(`/api/v1/kb/documentos/${encodeURIComponent(id)}/${status === 'Autorizado' ? 'autorizar' : 'revocar'}`, { method: 'POST' });
    await reload();
  };

  return <Context.Provider value={{ articles, loading, error, saveDraft, createDraft, setAuthorization, resetKnowledge: () => void reload() }}>{children}</Context.Provider>;
}
export function useKnowledge() { const context = useContext(Context); if (!context) throw Error('KnowledgeProvider missing'); return context; }
