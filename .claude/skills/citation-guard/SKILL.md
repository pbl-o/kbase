---
name: citation-guard
description: Usar al crear o editar prompts de respuesta (server/prompts/), server/coverage.py, server/navigator.py o el cierre del stream SSE, para que cada respuesta de la app cite solo páginas leídas en esa misma solicitud.
---
# Skill: Guardia de citas (Beta)

## Formato de cita (contrato)
- El modelo cita con marcadores `[[p:<page-id>]]`, donde `page-id` es el `id` del frontmatter.
- Cada párrafo de una respuesta `full` o `partial` lleva al menos un marcador.
- El frontend reemplaza los marcadores por chips de cita; nunca muestra el marcador crudo.

## Orden del flujo (no alterar)
1. El navegador termina y entrega `{coverage, pages, missing}`.
2. `coverage.py` decide ANTES de generar texto:
   - `none` o `pages == []` → mensaje `no_answer` de `server/messages/es-CL.yaml`; cero llamadas de generación.
   - `full` / `partial` → se genera la respuesta usando solo el texto de `pages`.
3. Validación en `coverage.validate_citations(answer, pages_read)` mientras se transmite:
   - Un marcador que apunta a una página NO leída en esta solicitud → respuesta inválida.
   - Un párrafo completo sin marcador → respuesta inválida.
   - Si es inválida: emitir `restart` y reemplazar por el mensaje `no_answer`; registrar `citation_violation` en la traza (solo ids).

## Reglas para los prompts de respuesta
- Usar solo el texto de las páginas entregadas; si algo no está ahí, no decirlo.
- Con `partial`: responder solo la parte respaldada y terminar con el mensaje `partial_notice` del catálogo, completado con los temas de `missing`.
- No mencionar rutas, nombres de archivo ni la existencia de un índice.

## Trazabilidad
- La lógica de validación lleva `@NN CAx` del plan que la introdujo (por ejemplo en `validate_citations`).
- Los prompts de respuesta empiezan con `<!-- @NN CAx -->` del plan que los creó o modificó por última vez.

## Tests mínimos que deben existir (nombres `test_NN_caX_…`, docstring `@NN CAx`)
- Marcador a página no leída → `restart` + `no_answer`.
- Párrafo sin marcador → `restart` + `no_answer`.
- `partial` → termina con `partial_notice`.
- `none` → el doble del gateway registra cero llamadas de generación.
