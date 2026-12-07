# Plan: @NN · Título breve
<!-- Archivo: docs/plans/specs/beta-2-0/NN-<slug>.md · Plantilla v1.3 -->
Spec: @NN · Estado: borrador | aprobado | hecho · Autor funcional: · Dev: · Fecha:

## 0. Contexto
- Problema o vacío que resuelve (enlace a pregunta del set de evaluación o a una línea de `gaps.jsonl` por id, nunca su texto).
- Depende de: [@MM, … o ninguno] · Toca contratos fijos: [ninguno / cuál y por qué]

## 1. Historia de usuario (Funcional)
- **Como** [tester / especialista / desarrollador]
- **Quiero** [acción]
- **Para** [objetivo en la Beta]

### Criterios de aceptación (cada uno debe poder probarse)
- [ ] CA1 · Dado [situación], cuando [acción], entonces [resultado observable].
- [ ] CA2 · …

### Qué NO debe ocurrir ni revelarse
- [ ] …

### Ejemplos (entrada → salida esperada)
| Entrada | Salida esperada |
| --- | --- |
| [caso normal] | [resultado] |
| [caso sin cobertura] | mensaje `no_answer` de `server/messages/es-CL.yaml` |
| [caso borde] | [resultado] |

## 2. Diseño técnico (Dev + Claude Code)
### Interfaz
- Firmas de funciones, JSON de entrada/salida o eventos SSE nuevos o modificados (exactos).

### Archivos a crear / modificar
- `server/…`
- `client/…`
- `server/prompts/…` · `server/messages/es-CL.yaml`

### Dependencias (completar o escribir "ninguna")
| Paquete | Versión | Motivo | Alternativas | Licencia | ¿Scripts de instalación? | Publicado |
| --- | --- | --- | --- | --- | --- | --- |

### Casos borde
- [caso] → [comportamiento]

### Fuera de alcance de este ticket
- …

## 3. Verificación
- [ ] Plan revisado con `/spec-reviewer @NN`: veredicto "listo para aprobar"; estado `aprobado` puesto por una persona.
- [ ] `make lint` en verde.
- [ ] Tests escritos con `/test-writer @NN` (al menos uno por CA, etiquetados `@NN CAx`) — `make test` en verde.
- [ ] `/eval-runner @NN` sin regresión frente a `server/eval/baseline.json` (obligatorio si toca navigator, coverage, answer, prompts o gateway).
- [ ] `/code-reviewer @NN` sin hallazgos bloqueantes.
- [ ] Tabla de Trazabilidad en `hecho`; commits con prefijo `[@NN]`.
- [ ] Aceptación del funcional en el ambiente beta.

## 4. Trazabilidad
Una fila por elemento que entrega este plan. La crea `spec-writer` (planificado); se pasa a `hecho` al implementar.
Cada elemento lleva la etiqueta `@NN CAx` en el código (comentario, docstring o comentario YAML/Markdown).

| Tipo | Ruta | Símbolo / clave / test | CA | Estado |
| --- | --- | --- | --- | --- |
| código | `server/…` | `función()` | CA1 | planificado |
| prompt | `server/prompts/…` | sección | CA1 | planificado |
| mensaje | `server/messages/es-CL.yaml` | `clave` | CA2 | planificado |
| test | `server/tests/test_NN_….py` | `test_NN_ca1_…` | CA1 | planificado |
| eval | `server/eval/questions.jsonl` | ids con `specs: ["NN"]` | CA1 | planificado |

## 5. Preguntas abiertas
- [PREGUNTA: …] (se responden antes de pasar a `aprobado`)
