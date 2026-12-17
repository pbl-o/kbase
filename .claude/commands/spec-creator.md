---
description: Crea (@new) o actualiza (@NN) un plan en docs/plans/ con el subagente spec-writer
argument-hint: @<NN>|@new <necesidad, ids de vacíos o de preguntas de evaluación>
---
Pedido: $ARGUMENTS

1. Si el pedido no incluye un id de spec con forma `@NN` o `@new` (o una ruta `@docs/plans/specs/beta-1-0/NN-*.md`, `@docs/plans/specs/beta-2-0/NN-*.md` o `@docs/plans/specs/mvp-0.0/NN-*.md`) <!-- @20 CA6 · @35 CA6 -->, no llames a ningún subagente: responde solo "FALTA SPEC: usa /spec-creator @<NN>|@new <necesidad, ids de vacíos o de preguntas de evaluación>".
2. Si el pedido crea un plan (`@new`, o `@NN` sin archivo existente), avisa id, tema y motivo, y no llames al subagente sin autorización humana explícita. Si la persona escribió `/spec-creator` con `@new`, o con `@NN` sin archivo existente, esa es la autorización; si la idea es tuya, pregunta y espera. <!-- @33 CA9 -->
3. Si lo incluye, usa el subagente `spec-writer` pasándole el pedido completo, con el id tal cual.
4. Muéstrame solo su resumen final. No empieces a implementar.
