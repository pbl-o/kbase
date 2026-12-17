---
description: Revisa el plan @NN con el subagente spec-reviewer antes de aprobarlo
argument-hint: @<NN> <notas opcionales>
---
Pedido: $ARGUMENTS

1. Si el pedido no incluye un id de spec con forma `@NN` (o una ruta `@docs/plans/specs/beta-1-0/NN-*.md`, `@docs/plans/specs/beta-2-0/NN-*.md` o `@docs/plans/specs/mvp-0.0/NN-*.md`) <!-- @20 CA6 · @35 CA6 -->, no llames a ningún subagente: responde solo "FALTA SPEC: usa /spec-reviewer @<NN> <notas opcionales>".
2. Si lo incluye, usa el subagente `spec-reviewer` pasándole el pedido completo, con el id tal cual.
3. Muéstrame solo su resumen final. No modifiques el plan.
