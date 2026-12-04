# Evaluación del asistente RAG

El dataset de evaluación (G-04, 112 preguntas) vive con su dueño, el servicio
`kb-ai`: `services/kb-ai/knowledgebase/eval/dataset_evaluacion.json`.

`run_rag_eval.py` hace las preguntas al sistema real (a través del gateway),
con el rol de cada pregunta, y calcula:

| Métrica | Qué mide |
|---|---|
| Cobertura | De las preguntas que **sí** deben responderse, cuántas obtuvieron respuesta |
| Abstención correcta | De las que **no** deben responderse (datos sensibles, fuera del alcance), en cuántas el sistema se abstuvo |
| Acierto de cita | De las respuestas, cuántas citan un documento que está entre los relevantes |
| Latencia media | Tiempo promedio por respuesta con el hardware usado |

```bash
docker compose up -d                 # sistema completo, con los 9 documentos autorizados
python evaluation/run_rag_eval.py --password "<DEMO_USERS_PASSWORD>" --limite 20
```

Los resultados se guardan en `evaluation/resultados/`. El umbral
`TSUPP_AI_MIN_SIMILARITY` (0.60 por defecto) se debe calibrar con estos números:
subirlo aumenta la abstención y baja la cobertura.
