# MOD-1 y MOD-2

## Alcance implementado

- MOD-1 verifica imágenes JPG/PNG de hasta 5 MB en el backend antes de publicar el evento. Sin imagen no se llama al proveedor.
- Las imágenes se identifican con SHA-256. `AnalisisIA` conserva resultado reducido, proveedor, estado, marcas de tiempo, contador de intentos y la versión de la operación/modelos/prompt. La unicidad es `(huella, operacion, version_modelo)`.
- Groq usa `qwen/qwen3.8-27b`; ante fallos recuperables puede usar OpenRouter con `nvidia/nemotron-3.5-super-vl:free`. Si no hay verificación concluyente, el evento permanece pendiente y el creador puede reintentar.
- Si se supera el umbral configurado, el evento se retiene con `verificacion_imagen=retenida`, queda fuera del feed/mapa/detalle público y se crea un `CasoReporte` marcado `retencion_automatica`, sin `Reporte` ficticio.
- MOD-2 ofrece bandeja, detalle de evidencia, aprobación y ocultamiento con norma y explicación obligatorias. Aprobar/retener y las acciones administrativas conservan su auditoría en `RegistroModeracion`.

## Contratos

- `POST /api/eventos/`: acepta JSON sin imagen o `multipart/form-data` con imagen. Una respuesta 201 indica evento publicado; 503 indica que existe sin publicar y requiere reintento.
- `PATCH /api/eventos/{id}/`: la sustitución de imagen se verifica antes de que pueda mostrarse públicamente.
- `POST /api/eventos/{id}/verificar-imagen/`: reintento del creador para una imagen pendiente.
- `GET /api/moderacion/casos/` y `GET /api/moderacion/casos/{id}/`: bandeja y evidencia de retenciones automáticas abiertas.
- `POST /api/moderacion/casos/{id}/aprobar/`: aprobación administrativa.
- Ocultar una retención reutiliza `PATCH /api/admin/casos/{id}/`, que conserva el mecanismo actual de ocultamiento, correo y norma; para retenciones automáticas también exige explicación.
- Las rutas actuales de casos de reportes de usuarios permanecen disponibles.

## Configuración

Configurar en el entorno del backend, no en el frontend:

- `GROQ_API_KEY` y opcionalmente `GROQ_MODEL` (por defecto `qwen/qwen3.8-27b`).
- `OPENROUTER_API_KEY` y `OPENROUTER_MODEL` (por defecto `nvidia/nemotron-3.5-super-vl:free`).
- `VISION_TIMEOUT_SEGUNDOS` (15), `VISION_PROMPT_VERSION` (`v1`) y los umbrales `VISION_UMBRAL_ADULTO`, `VISION_UMBRAL_VIOLENCIA`, `VISION_UMBRAL_SUGERENTE`.

Aplicar migraciones con `python manage.py migrate`. El frontend usa `npm run api:types` después de cambios al OpenAPI.

## Consideraciones

- El fallback OpenRouter `:free` está sujeto a disponibilidad y cuotas del proveedor; no se garantiza continuidad. Si ambos proveedores fallan, la publicación queda bloqueada y se permite reintentar.
- Los umbrales implementan la regla provisional aprobada: adulto/violencia en `LIKELY` o superior, sugerente en `VERY_LIKELY`; falsificación/parodia y médico se registran sin retener.
- El análisis externo implica que la imagen se transmite al proveedor. No se han añadido claves al repositorio ni se registra el contenido de respuesta en logs.
- Se conserva `MEDIA_ROOT` según la autorización recibida. En despliegue debe montarse sobre almacenamiento persistente para evitar pérdida de imágenes.
- No se modificaron pruebas ni se ejecutaron pruebas automatizadas. La validación realizada se limita a chequeos Django, sincronización de migraciones, generación OpenAPI y typecheck frontend. No se hicieron llamadas reales a Groq/OpenRouter.