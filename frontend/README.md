# TSupp · frontend

Aplicación React 19 + TypeScript + Vite con dos portales:

| Ruta | Portal | Quién |
|---|---|---|
| `/login`, `/inicio`, `/nueva-solicitud`, `/mis-tickets`, `/tickets/:id`, `/notificaciones`, `/perfil` | Portal del empleado | `employee` |
| `/soporte/acceso`, `/soporte/tickets`, `/soporte/registro`, `/soporte/tickets/:id`, `/soporte/conocimiento` | Consola de soporte | `support_agent`, `supervisor` |

Todos los datos vienen de los servicios del backend a través del gateway (`/api/v1`):

| Archivo | Servicio |
|---|---|
| `src/services/apiClient.ts` | Cliente HTTP común: token, errores, subida y descarga de archivos |
| `src/services/authService.ts` | identity: login, perfil, aviso de privacidad, logout |
| `src/services/ticketService.ts` | tickets: solicitudes, tickets y adjuntos del empleado |
| `src/services/notificationService.ts` | tickets: notificaciones y preferencias · identity: ARCO |
| `src/services/aiService.ts` | kb-ai: sugerencias RAG · tickets → kb-ai en el ticket |
| `src/support/context/AppContext.tsx` | tickets: consola de soporte |
| `src/support/context/KnowledgeContext.tsx` | kb-ai: base de conocimiento y autorización |

En el navegador solo se guarda el token de sesión (`sessionStorage`).

## Ejecutar

En producción y para la demostración, el frontend se construye dentro de Docker
(`docker compose up`, ver el README de la raíz) y se sirve detrás del gateway.

Para desarrollar con recarga en caliente (con el sistema levantado en Docker):

```sh
npm ci
npm run dev       # http://localhost:5173; /api se redirige a http://127.0.0.1:8080
npm run build
npm run lint
```

Para cambiar el destino del proxy, copia `.env.example` a `.env.local` y ajusta `TSUPP_GATEWAY_URL`.
