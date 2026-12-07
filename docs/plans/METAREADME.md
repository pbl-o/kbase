# Capa meta de Claude Code — Beta (v1.5)

## Instalación (una vez)
1. Copiar `CLAUDE.md`, `.claude/`, `.githooks/` y `docs/` a la raíz del repo `beta/`.
2. `chmod +x .claude/hooks/*.sh .githooks/commit-msg`
3. `git config core.hooksPath .githooks` (rechaza commits sin `[@NN]`, también los hechos a mano).
4. En Claude Code: `/agents` debe listar 5 agentes y `/hooks` los 2 hooks; escribir `/` debe mostrar los 5 comandos.
5. Planes existentes: renombrar a `docs/plans/NN-<slug>.md` (S0–S8 → 00–08) y agregar `Spec: @NN` en la cabecera.

## Flujo por spec
| Paso | Comando | Resultado |
| --- | --- | --- |
| 1 | `/spec-creator @new <necesidad>` | `docs/plans/specs/beta-2-0/NN-<slug>.md` en borrador + Trazabilidad planificada |
| 2 | `/spec-reviewer @NN` | Veredicto; corregir con `/spec-creator @NN …` si hace falta |
| 3 | Persona edita `Estado: aprobado` | Claude Code no puede hacerlo (hook) |
| 4 | `/test-writer @NN` | Tests `test_NN_caX_…` que fallan por falta de implementación |
| 5 | Implementar en la sesión principal | Código etiquetado `@NN CAx`; Trazabilidad → `hecho` |
| 6 | `/eval-runner @NN` | Solo si toca navigator, coverage, answer, prompts o gateway |
| 7 | `/code-reviewer @NN` | Sin bloqueantes → commit `[@NN] …` → `/clear` |

## Qué hace cumplir cada pieza
| Regla | Dónde se hace cumplir |
| --- | --- |
| Cada agente necesita `@NN` | Comando (antes de gastar tokens) y el propio agente |
| Solo una persona aprueba planes | Hook `protect-sensitive.sh` |
| Commits con `[@NN]` | Hook de Claude Code + `.githooks/commit-msg` |
| Secretos y logs protegidos | Hook + `deny` en `settings.json` |
| Formato y lint al editar | Hook `auto-format.sh` |
| Trazabilidad completa | `spec-reviewer` (planificada) y `code-reviewer` (entregada) |

## Carpetas de etapa
<!-- @20 CA8 -->
- Beta: los planes @01–@19 viven en `docs/plans/specs/` y no se mueven.
- Beta 2.0: los planes nuevos viven en `docs/plans/specs/beta-2-0/`, desde @20.
- La numeración es continua entre carpetas (no se reinicia), para que `[@NN]`, `grep "@NN"` y `test_NN_*` no choquen.
- Los agentes buscan con `Glob docs/plans/specs/**/NN-*.md`, y el hook bloquea la aprobación en `specs/` a cualquier profundidad.

## Requisito en el Makefile
`make eval` debe aceptar `CHAIN=` y `SPEC=` y escribir `eval/results/<fecha>-<NN>-<cadena>.jsonl`.

## Nota histórica de rutas
Desde @18 (2026-12-07) los planes viven en `docs/plans/specs/`. Los textos de @01–@17 no se reescribieron y siguen citando las rutas viejas:

| Ruta vieja | Ruta nueva |
| --- | --- |
| `docs/plans/NN-<slug>.md` | `docs/plans/specs/NN-<slug>.md` |
| `docs/META-README.md` | `docs/plans/METAREADME.md` |

La regla "solo una persona aprueba" del hook `protect-sensitive.sh` cubre `SPECS_DIR = "docs/plans/specs"`. Si la carpeta se mueve, se cambia solo esa constante.
