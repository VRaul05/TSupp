# Seguridad

## Autenticación (identity)

- Cuentas del **dominio institucional** administradas por TSupp; roles `employee`,
  `support_agent` y `supervisor`.
- Contraseñas con **Argon2** (12 a 128 caracteres).
- **JWT HS256** con secreto obligatorio de al menos 32 bytes. Cada token está
  ligado a una **sesión persistida y revocable**: cierre de sesión, 30 minutos de
  inactividad y un máximo de 8 horas.
- **Bloqueo** tras 5 intentos fallidos en 15 minutos, durante 15 minutos. El
  mensaje es siempre "credenciales inválidas", sin revelar si la cuenta existe.
  Además, el gateway limita los intentos de login por IP.
- **Restablecimiento** por correo institucional (SMTP): token aleatorio de un solo
  uso con 15 minutos de vigencia; en la base solo se guarda su SHA-256 y al usarlo
  se revocan todas las sesiones.
- **Auditoría** append-only: un trigger de PostgreSQL impide UPDATE y DELETE en
  `audit_events`. kb-ai y tickets envían sus eventos a identity
  (`kb.document_authorized`, `ticket.created`, `ticket.assigned`, `ticket.resolved`…).

> **Pendiente institucional:** el SRS pide cuentas institucionales, pero no
> identifica un proveedor de identidad (LDAP, SSO, OIDC). **No existe integración
> SSO.** Si se exige, se adapta solo el servicio identity; los demás no cambian
> porque validan los tokens por introspección.

## Autorización

| Recurso | Empleado | Agente | Supervisor |
|---|---|---|---|
| Sus solicitudes y tickets | ✓ | — | — |
| Tickets asignados | — | ✓ | ✓ (todos) |
| Notas internas | ✗ (no las ve) | ✓ | ✓ |
| Asignar y reasignar | — | — | ✓ |
| Documentos de la KB | solo autorizados y permitidos para su rol | todos (lectura y borradores) | todos + autorizar y revocar |
| Administración de cuentas y auditoría | — | — | ✓ |

Los permisos se verifican **en el backend**: el frontend solo oculta botones.
Un recurso ajeno responde 404 (no 403) para no revelar que existe.

## Entre servicios

- Las rutas `/internal/*` exigen `X-Service-Token`, comparado en tiempo constante.
- El gateway responde 404 a `/internal/*` y a las escrituras del registro.
- Cada base de datos está en una red Docker **interna** a la que solo su servicio
  tiene acceso, con usuario y contraseña propios.
- Los contenedores de los servicios corren con un **usuario sin privilegios** (uid 10001).

## Acceso público y herramientas del operador

- **Cloudflare Tunnel** (perfiles `tunel-rapido` y `tunel`): la conexión sale de la
  computadora hacia Cloudflare; no se abren puertos y solo se publica el gateway. Las
  rutas `/internal` y `/registry` siguen bloqueadas, y las bases y Ollama no son alcanzables.
- **IP real tras el túnel**: el gateway solo acepta `CF-Connecting-IP` cuando la petición
  viene de la red fija del túnel (`172.31.250.0/24`); desde cualquier otra red se ignora,
  así el límite de intentos de login no se puede burlar falsificando el encabezado.
- **`/api/v1/registro`** es público pero ya no expone direcciones internas: solo nombre,
  estado y segundos desde el último latido.
- **Adminer** (perfil `admin-db`) publica en `127.0.0.1` únicamente: no se alcanza desde la
  red local ni desde el túnel. Es una herramienta del operador, apagada por defecto.
- **Antes de publicar**: `SEED_DEMO_USERS=false`, contraseñas propias en `.env` y
  `PUBLIC_URL` con la dirección pública.

## Datos y privacidad

- La IA corre localmente; las preguntas no se guardan en texto (solo su hash).
- El aceptar el aviso de privacidad y las solicitudes ARCO quedan registrados en identity.
- Los adjuntos se guardan en el volumen del servicio tickets con un nombre
  aleatorio; solo se validan extensión, tamaño (10 MB) y cantidad (5).
  **Pendiente:** antivirus y verificación del contenido real del archivo.
- En el navegador solo se guarda el token de sesión (`sessionStorage`).

## Secretos

- `.env` nunca se sube a Git (está en `.gitignore`).
- Usa secretos distintos y largos para `JWT_SECRET`, `INTERNAL_SERVICE_TOKEN` y
  las tres contraseñas de base de datos:
  `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- En producción se debe publicar el gateway detrás de **HTTPS**.

## Restricciones para pruebas

- No usar cuentas reales ni datos institucionales sensibles en pruebas automatizadas.
- Las pruebas usan secretos ficticios solo en su contexto aislado.
