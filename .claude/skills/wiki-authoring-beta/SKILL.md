---
name: wiki-authoring-beta
description: Usar cuando un especialista o el funcional pida redactar, reestructurar o indexar páginas de wiki/official/ o public/glosario.md a partir de material que ellos entregan o de vacíos de server/logs/gaps.jsonl.
---
# Skill: Redacción de wiki en la Beta (español de Chile)

## Regla principal
Claude da forma; el especialista aporta el contenido. Toda afirmación de una página debe salir del material que entregó el especialista (texto, documento en `raw/` o notas). Nunca completar con conocimiento propio. Si falta información, dejar `> PENDIENTE: …` para el especialista.

## Frontmatter obligatorio (compatible con el MVP)
```yaml
---
id: identificador-unico-kebab-case     # nunca cambia, aunque cambie el título
title: Título claro del tema
domain: nombre-del-dominio             # coincide con la carpeta wiki/official/specialists/<dominio>/
type: original                         # original | crossover (crossover recién en el Ideal)
access: [public]                       # public | staff | specialist:<dominio>  (se aplica desde el MVP)
status: draft                          # draft | approved — solo el especialista pasa a approved
sources: ["raw/archivo.pdf#p4"]        # de dónde sale cada afirmación
updated: YYYY-MM-DD
---
```

## Estructura
- Una página = un tema. Máximo ~1.200 palabras; si crece, dividir.
- Encabezados `##` formulados como la pregunta que responden ("## ¿Cuándo vence el plazo?").
- Primera oración de cada sección = la respuesta directa.
- Enlaces internos relativos: `[texto](../dominio/id-de-pagina.md)`.

## Estilo
- Español de Chile profesional, claro, para personas no técnicas. Oraciones cortas; definir siglas la primera vez.

## Índice
- Al crear o renombrar, actualizar `wiki/official/_index.md` con: `id`, título y una línea con las preguntas que responde.

## Privacidad
- Sin credenciales, datos personales reales, rutas del servidor ni nombres de clientes.

## Relación con las specs
- Las páginas no llevan etiquetas `@NN`: la wiki es contenido, no código.
- Si un plan necesita contenido nuevo, la conexión se registra en `server/eval/questions.jsonl` (`expected_pages` + `specs: ["NN"]`), no en la página.
- Escribir páginas no requiere un plan; cambiar cómo la app las lee, sí.

## Cierre
- Las páginas quedan en `status: draft`. Mostrar al especialista un resumen de cambios; él aprueba y hace el commit.
