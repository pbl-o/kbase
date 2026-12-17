---
description: Corre el set de evaluación para el plan @NN con el subagente eval-runner
argument-hint: @<NN> [CHAIN=dev|paid_only|…]
---
Pedido: $ARGUMENTS

1. Si el pedido no incluye un id de spec con forma `@NN` (o una ruta `@docs/plans/specs/beta-1-0/NN-*.md`, `@docs/plans/specs/beta-2-0/NN-*.md` o `@docs/plans/specs/mvp-0.0/NN-*.md`) <!-- @20 CA6 · @35 CA6 -->, no llames a ningún subagente: responde solo "FALTA SPEC: usa /eval-runner @<NN> [CHAIN=dev|paid_only|…]".
2. Si lo incluye, usa el subagente `eval-runner` pasándole el pedido completo, con el id tal cual.
3. Muéstrame solo su resumen final. Recuerda que esta corrida gasta tokens reales.
