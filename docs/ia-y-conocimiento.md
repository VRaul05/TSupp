# IA y base de conocimiento (servicio kb-ai)

## Principios

- **IA local:** los modelos corren en Ollama dentro de la red interna de Docker.
  Ninguna pregunta ni documento institucional sale a servicios externos. kb-ai
  rechaza cualquier `TSUPP_OLLAMA_URL` que no sea un host local o interno.
- **Solo documentos autorizados:** la IA nunca usa borradores ni documentos revocados.
- **La IA solo sugiere:** no tiene herramientas ni puede modificar tickets.
- **Cita obligatoria:** cada sugerencia debe citar fragmentos (S1…S5) que existan;
  si no, la respuesta se descarta y el sistema se abstiene.

## Ciclo de vida de un documento

```mermaid
flowchart LR
    A[Borrador v1] -->|supervisor autoriza| B[Autorizado v1<br/>embeddings generados]
    B -->|agente guarda cambios| C[Borrador v2<br/>v1 sigue vigente]
    C -->|supervisor autoriza| D[Autorizado v2]
    B -->|supervisor revoca| E[Revocado]
    E -->|nueva versión| C
```

1. Al arrancar por primera vez, kb-ai importa los **9 artículos G-04** de
   `knowledgebase/procedimientos/` como borradores y las **112 preguntas** del
   dataset de evaluación.
2. Agentes y supervisores crean borradores desde la consola de soporte. Cuando un
   agente resuelve un ticket marcando *Guardar solución*, el servicio tickets crea
   el borrador automáticamente.
3. Solo un **supervisor** autoriza. Al autorizar, el documento se divide en
   fragmentos y se generan los vectores (`bge-m3`, 1024 dimensiones) en pgvector.
4. Revocar retira el documento de inmediato de la búsqueda y de la IA.

## Cómo responde la IA (RAG)

1. La pregunta se convierte en vector con `bge-m3`.
2. pgvector busca los 5 fragmentos más parecidos **entre documentos autorizados
   para el rol del usuario** (el filtro de roles está en el SQL).
3. Si ninguno supera `TSUPP_AI_MIN_SIMILARITY` (0.60), el sistema **se abstiene**
   y ofrece crear un ticket.
4. `qwen3:4b-instruct` genera hasta 3 sugerencias en JSON con esquema fijo, usando
   solo esos fragmentos.
5. Se validan las citas y se vuelve a comprobar que los documentos sigan autorizados.
6. Se registra la invocación en `ai_invocation`: hash de la pregunta, fuentes,
   latencia y si se abstuvo. **Nunca se guarda el texto de la pregunta.**

Dónde se usa:

| Pantalla | Llamada |
|---|---|
| Empleado: sugerencias de autoservicio | frontend → `POST /api/v1/ia/sugerir` |
| Agente: pestaña IA del ticket | frontend → tickets `GET /tickets/{id}/sugerencias` → kb-ai |
| Soporte: búsqueda semántica en Conocimiento | frontend → `GET /api/v1/kb/buscar` |

## Modelos

| Uso | Modelo | Variable |
|---|---|---|
| Embeddings | `bge-m3` (1024 dims) | `TSUPP_EMBED_MODEL` |
| Generación | `qwen3:4b-instruct` | `TSUPP_AI_MODEL` |

Si cambias el modelo de embeddings, hay que volver a autorizar todos los
documentos para regenerar sus vectores.

GPU NVIDIA (opcional), en `compose.yaml` bajo el servicio `ollama`:

```yaml
    deploy:
      resources:
        reservations:
          devices: [{ driver: nvidia, count: all, capabilities: [gpu] }]
```

## Evaluación

Ver [`evaluation/README.md`](../evaluation/README.md): cobertura, abstención
correcta y acierto de cita contra las 112 preguntas, usando el sistema real.

## Limitaciones

- La etiqueta de confianza (alta, media o baja) sale de la similitud de la fuente
  citada y **no está calibrada**.
- Los adjuntos de artículos aún no se guardan en el servidor.
- La ingesta es síncrona: sirve para artículos cortos; los PDF grandes requerirán
  procesamiento en segundo plano.
