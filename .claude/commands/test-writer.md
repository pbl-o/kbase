---
description: Escribe los tests del plan aprobado @NN con el subagente test-writer
argument-hint: @<NN> <CA específicos opcionales>
---
Pedido: $ARGUMENTS

1. Si el pedido no incluye un id de spec con forma `@NN` (o una ruta `@docs/plans/specs/beta-1-0/NN-*.md`, `@docs/plans/specs/beta-2-0/NN-*.md` o `@docs/plans/specs/mvp-0.0/NN-*.md`) <!-- @20 CA6 · @35 CA6 -->, no llames a ningún subagente: responde solo "FALTA SPEC: usa /test-writer @<NN> <CA específicos opcionales>".
2. Si lo incluye, usa el subagente `test-writer` pasándole el pedido completo, con el id tal cual.
3. Muéstrame solo su resumen final. Luego actualiza las filas de test de la tabla de Trazabilidad del plan a "hecho".
