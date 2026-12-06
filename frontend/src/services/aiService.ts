/**
 * Asistente de IA.
 * ------------------------------------------------------------
 * Llama al servicio kb-ai (`POST /api/v1/ia/sugerir`, vía gateway), que
 * busca en los documentos AUTORIZADOS de la base de conocimiento
 * (embeddings bge-m3 en pgvector) y genera los pasos con el LLM local de
 * Ollama (qwen3:4b-instruct). Cada sugerencia trae su fuente citada
 * (FR-06, FR-40, FR-42).
 *
 * La IA solo SUGIERE. Nunca ejecuta acciones por su cuenta (FR-45).
 *
 * Nota: la "confianza" se deriva de la similitud de la fuente citada y
 * es EXPERIMENTAL: el backend aún no tiene umbrales calibrados.
 */
import { apiFetch } from "./apiClient";
import { SUBCATEGORIES, type SupportRequest } from "./ticketService";

export type Confidence = "alta" | "media" | "baja";

export interface Source {
  title: string;       // nombre del documento autorizado
  docId: string;
  section: string;
  relevance: number;   // 0 a 1
}

export interface Suggestion {
  id: string;
  title: string;
  confidence: Confidence;
  /** Los textos entre `comillas invertidas` se muestran como comando. */
  steps: string[];
  source: Source;
}

export interface SuggestionResult {
  suggestions: Suggestion[];
}

/** Etapas que se muestran mientras "piensa". */
export const ANALYSIS_STAGES = [
  {
    title: "Buscando soluciones en la base de conocimiento…",
    detail: "Consultando guías técnicas autorizadas y diagnósticos previos de infraestructura y equipos.",
  },
  {
    title: "Comparando con casos resueltos…",
    detail: "Revisando incidencias similares que el equipo técnico ya validó.",
  },
  {
    title: "Preparando los pasos para ti…",
    detail: "Ordenando las soluciones de la más a la menos probable.",
  },
];

export async function getSuggestions(
  request: SupportRequest,
  onStage?: (stageIndex: number) => void,
): Promise<SuggestionResult> {
  if (request.category === "otro") return { suggestions: [] };

  const { suggestions } = await askAssistant(buildQuestion(request), onStage);
  return { suggestions };
}

// ---------------- Backend real ----------------

interface BackendSource {
  ref: string;
  document_id: string;
  version: number;
  title: string;
  section: string | null;
  similarity: number;
  source_url: string | null;
}

export interface BackendSuggestResponse {
  pregunta: string;
  estado: "respuesta_generada" | "sin_respuesta";
  mensaje: string | null;
  resumen: string | null;
  sugerencias: { pasos: string[]; fuentes: string[] }[];
  fuentes: BackendSource[];
  modelo: string;
  similitud_maxima: number | null;
  advertencia?: string;
  latencia_ms?: number;
}

export interface AssistantAnswer {
  status: BackendSuggestResponse["estado"];
  summary: string | null;
  message: string | null;
  suggestions: Suggestion[];
  model: string;
  warning?: string;
}

const MAX_QUESTION = 500; // límite del backend

function subcategoryLabel(request: SupportRequest): string | undefined {
  if (request.category === "otro" || !request.subcategory) return undefined;
  return SUBCATEGORIES[request.category]?.find((s) => s.id === request.subcategory)?.label;
}

/** Arma la pregunta en lenguaje natural a partir de la solicitud. */
export function buildQuestion(request: SupportRequest): string {
  const parts = [
    request.title,
    request.description,
    subcategoryLabel(request) && `Tipo: ${subcategoryLabel(request)}.`,
    request.errorMessage && `Mensaje de error: ${request.errorMessage}.`,
  ].filter(Boolean) as string[];
  const text = parts.join(" ").replace(/\s+/g, " ").trim();
  return text.length > MAX_QUESTION ? `${text.slice(0, MAX_QUESTION - 1)}…` : text;
}

function toConfidence(similarity: number): Confidence {
  if (similarity >= 0.75) return "alta";
  if (similarity >= 0.65) return "media";
  return "baja";
}

function shortTitle(step: string): string {
  const clean = step.replace(/`/g, "").trim();
  const firstSentence = clean.split(/(?<=[.!?])\s/)[0];
  return firstSentence.length <= 80 ? firstSentence : `${firstSentence.slice(0, 77)}…`;
}

/** Convierte la respuesta de kb-ai en las tarjetas que muestran las pantallas. */
function mapAnswer(data: BackendSuggestResponse): AssistantAnswer {
  const byRef = new Map(data.fuentes.map((f) => [f.ref, f]));
  const suggestions: Suggestion[] = data.sugerencias.map((s, i) => {
    const cited = s.fuentes.map((ref) => byRef.get(ref)).filter(Boolean) as BackendSource[];
    const best = cited.sort((a, b) => b.similarity - a.similarity)[0];
    return {
      id: `ia-${Date.now()}-${i}`,
      title: shortTitle(s.pasos[0] ?? "Sugerencia"),
      confidence: toConfidence(best?.similarity ?? 0),
      steps: s.pasos,
      source: {
        title: best?.title ?? "Documento autorizado",
        docId: best ? `${best.document_id} v${best.version}` : "",
        section: best?.section ?? "",
        relevance: best?.similarity ?? 0,
      },
    };
  });
  return {
    status: data.estado,
    summary: data.resumen,
    message: data.mensaje,
    suggestions,
    model: data.modelo,
    warning: data.advertencia,
  };
}

/**
 * Llama al asistente RAG. Mientras espera, avanza las etapas visuales
 * (la generación local puede tardar de 5 a 60 s según el equipo).
 */
export async function askAssistant(
  question: string,
  onStage?: (stageIndex: number) => void,
): Promise<AssistantAnswer> {
  let stage = 0;
  onStage?.(stage);
  const timer = setInterval(() => {
    if (stage < ANALYSIS_STAGES.length - 1) onStage?.(++stage);
  }, 2500);

  try {
    const data = await apiFetch<BackendSuggestResponse>("/api/v1/ia/sugerir", {
      method: "POST",
      body: { pregunta: question.slice(0, MAX_QUESTION) },
    });
    onStage?.(ANALYSIS_STAGES.length - 1);
    return mapAnswer(data);
  } finally {
    clearInterval(timer);
  }
}

/**
 * Asistente dentro del ticket (portal de soporte): el servicio tickets arma la
 * pregunta con los datos del ticket y la reenvía a kb-ai (llamada entre servicios).
 */
export async function askAssistantForTicket(ticketId: string): Promise<AssistantAnswer> {
  const data = await apiFetch<BackendSuggestResponse>(`/api/v1/tickets/${encodeURIComponent(ticketId)}/sugerencias`);
  return mapAnswer(data);
}
