---
description: Revisa el diff contra main y contra el plan @NN con el subagente code-reviewer
argument-hint: @<NN> <notas opcionales>
---
Pedido: $ARGUMENTS

1. Si el pedido no incluye un id de spec con forma `@NN` (o una ruta `@docs/plans/specs/NN-*.md` o `@docs/plans/specs/beta-2-0/NN-*.md`) <!-- @20 CA6 -->, no llames a ningún subagente: responde solo "FALTA SPEC: usa /code-reviewer @<NN> <notas opcionales>".
2. Si lo incluye, usa el subagente `code-reviewer` pasándole el pedido completo, con el id tal cual.
3. Muéstrame solo su resumen final.
