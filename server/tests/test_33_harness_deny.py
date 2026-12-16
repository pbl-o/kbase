"""Tests de @33: plan B ante choques con las reglas deny.

Plan: docs/plans/specs/beta-2-0/33-choques-harness-deny.md.
Solo leen archivos como texto: CLAUDE.md, .claude/ y el manual local. No ejecutan
comandos ni escriben archivos. Sin red. Los tests que leen el manual (no versionado)
usan `require_local_doc` y se saltan si no existe, por ejemplo en la CI.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from conftest import require_local_doc
from test_21_secrets_stage1 import EXPECTED_DENY

ROOT = Path(__file__).resolve().parents[2]
HARNESS_MANUAL = ROOT / "docs" / "manuals" / "harness-deny.md"
CLAUDE_MD = ROOT / "CLAUDE.md"
SETTINGS_JSON = ROOT / ".claude" / "settings.json"
TEST_WRITER = ROOT / ".claude" / "agents" / "test-writer.md"
CODE_REVIEWER = ROOT / ".claude" / "agents" / "code-reviewer.md"
SPEC_CREATOR = ROOT / ".claude" / "commands" / "spec-creator.md"

RULES_HEADING = "Reglas para Claude Code al desarrollar"

# --------------------------------------------------------------------------- Interfaz A

MANUAL_HEADINGS = [
    "1. Cuándo se usa",
    "2. Pasos",
    "3. Lista de lectura antes de ejecutar",
    "4. Qué no protege",
    "5. Caso registrado",
]
STEPS = [
    (0, "Detenerse."),
    (1, "Clasificar."),
    (2, "Pedir autorización."),
    (3, "Crear sin ejecutar."),
    (4, "Leer completo."),
    (5, "Ejecutar corto."),
    (6, "Revisar antes del commit."),
]
WHEN_PHRASES = (
    "Bash sigue siendo la vía normal; el plan B se usa solo ante un choque.",
    "No se quita ni se relaja ninguna regla deny.",
    "El plan B solo sirve para crear o editar archivos; ante un falso positivo en otro tipo de comando (por ejemplo, una búsqueda), se informa y decide la persona.",
    "Si el rechazo es legítimo o hay duda, no hay plan B: decide la persona.",
    "El plan B no cubre los bloqueos del hook (BLOQUEADO:): detenerse, informar, y decide la persona.",
)
LIMITS_PHRASES = (
    "Write no ejecuta nada y pasa por los hooks protect-sensitive.sh y auto-format.sh, pero no por las reglas Bash(...).",
    "Ni las reglas deny ni el hook detectan código Python que lea el entorno dentro de un test, sea cual sea la herramienta.",
    "El code-reviewer revisa antes del commit, cuando pytest ya ejecutó el código: por eso el paso 4 es obligatorio.",
)
CHECKLIST = (
    "variables de entorno",
    "red",
    ".env",
    "wiki/official/",
    "subprocess inesperado",
    "escrituras fuera de tmp_path",
)
SHORT_COMMANDS = (
    "uv run ruff check --config pyproject.toml tests/test_NN_<modulo>.py",
    "uv run pytest -q -c pyproject.toml --rootdir=. tests/test_NN_<modulo>.py",
)
FACT_LABEL = "**Hecho:**"
DEDUCTION_LABEL = "**Deducción (no reproducida):**"

# --------------------------------------------------------------------------- Interfaces B a E

RULE_13 = "13. Choques con las reglas `deny`: ante un rechazo, detenerse, no reintentar por otra vía e informar qué se rechazó y la regla probable, distinguiendo hecho de deducción. Plan B, solo para crear o editar archivos, ante un falso positivo claro y con autorización humana explícita para esa spec y ese archivo: (a) crear o editar el archivo con Write o Edit, sin ejecutarlo; (b) la sesión principal lo lee completo y busca variables de entorno, red, `.env`, `wiki/official/`, subprocess inesperado y escrituras fuera de `tmp_path`; (c) solo si está limpio, la sesión principal ejecuta ruff y pytest en comandos Bash cortos, sin código dentro; (d) `/code-reviewer @NN` antes del commit, avisando que se usó el plan B. Si el rechazo es legítimo, dudoso, del hook (`BLOQUEADO:`) o de otro tipo de comando (por ejemplo, una búsqueda), no hay plan B: informar y decide la persona. Nunca relajar las reglas. Detalle en `docs/manuals/harness-deny.md` (local). <!-- @33 CA5 -->"
RULE_14 = "14. Planes nuevos: antes de crear uno, avisar (id, tema y motivo) y tener autorización humana explícita; una pregunta no es autorización. Si la persona escribe `/spec-creator` con `@new`, o con `@NN` sin archivo existente, esa es la autorización. <!-- @33 CA9 -->"
TEST_WRITER_RULE = "- Si una regla `deny` o el hook (`BLOQUEADO:`) rechaza un comando, detente: no reintentes por otra vía. Informa a la sesión principal qué se rechazó, la regla probable y si es hecho o deducción. El plan B (regla 13 de `CLAUDE.md`) solo vale para crear o editar archivos, ante reglas `deny` y si el pedido cita la autorización humana para esa spec y ese archivo; en ese caso crea o edita el archivo con Write o Edit, no lo ejecutes y, en la Salida, informa `no ejecutado: plan B` en lugar del resultado de `make test`. <!-- @33 CA6 -->"
CODE_REVIEWER_STEP = "4. Si el pedido informa que se usó el plan B (regla 13 de `CLAUDE.md`), lee completo cada archivo indicado, aunque no aparezca en el diff, y revisa: variables de entorno, red, `.env`, `wiki/official/`, subprocess inesperado y escrituras fuera de `tmp_path`. Cualquier hallazgo es bloqueante. <!-- @33 CA7 -->"
SPEC_CREATOR_STEP = "2. Si el pedido crea un plan (`@new`, o `@NN` sin archivo existente), avisa id, tema y motivo, y no llames al subagente sin autorización humana explícita. Si la persona escribió `/spec-creator` con `@new`, o con `@NN` sin archivo existente, esa es la autorización; si la idea es tuya, pregunta y espera. <!-- @33 CA9 -->"

# CA10: ruta a un plan o informe concreto (local, no versionado).
CONCRETE_PATH_RE = re.compile(r"docs/(?:plans|reports)/\S*\d{2}-")


# --------------------------------------------------------------------------- helpers


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def section_lines(text: str, heading: str) -> list[str]:
    """Líneas de la única sección `## <heading>` hasta el siguiente `## `."""
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.rstrip() == f"## {heading}"]
    assert len(starts) == 1, f"se esperaba una sección '## {heading}': {len(starts)}"
    body: list[str] = []
    for line in lines[starts[0] + 1 :]:
        if line.startswith("## "):
            break
        body.append(line.rstrip())
    return body


def numbered(lines: list[str], number: int) -> list[str]:
    return [line for line in lines if re.match(rf"{number}\.\s", line)]


# --------------------------------------------------------------------------- manual local


def test_33_ca1_manual_steps_in_order():
    """@33 CA1 "## 2. Pasos" tiene siete pasos, de 0 a 6, con los títulos y el orden fijos."""
    require_local_doc(HARNESS_MANUAL)
    lines = section_lines(read(HARNESS_MANUAL), "2. Pasos")
    found = []
    for line in lines:
        if not re.match(r"\d+\.\s", line):
            continue
        m = re.match(r"(\d+)\. \*\*(.+?)\*\* \S", line)
        assert m, f"paso sin la forma `N. **Título.** detalle`: {line[:80]}"
        found.append((int(m.group(1)), m.group(2)))
    assert found == STEPS


def test_33_ca2_fact_vs_deduction():
    """@33 CA2 el caso separa hecho de deducción; `Bash(set)` solo está en la deducción."""
    require_local_doc(HARNESS_MANUAL)
    case = "\n".join(section_lines(read(HARNESS_MANUAL), "5. Caso registrado"))
    assert case.count(FACT_LABEL) == 1
    assert case.count(DEDUCTION_LABEL) == 1
    before, rest = case.split(FACT_LABEL)
    assert DEDUCTION_LABEL in rest, "el hecho va antes que la deducción"
    fact, deduction = rest.split(DEDUCTION_LABEL)
    assert "permission-rule" in fact
    assert "Bash(set)" in deduction
    assert "Bash(set)" not in before + fact
    assert "@29" in case


def test_33_ca3_scope_and_limits():
    """@33 CA3 "Cuándo se usa" y "Qué no protege" traen sus frases fijas."""
    require_local_doc(HARNESS_MANUAL)
    text = read(HARNESS_MANUAL)
    headings = [
        line[3:].rstrip() for line in text.splitlines() if line.startswith("## ")
    ]
    assert headings == MANUAL_HEADINGS
    for heading, phrases in (
        ("1. Cuándo se usa", WHEN_PHRASES),
        ("4. Qué no protege", LIMITS_PHRASES),
    ):
        body = "\n".join(section_lines(text, heading))
        missing = [p for p in phrases if p not in body]
        assert not missing, f"faltan frases en '## {heading}': {missing}"


def test_33_ca4_reading_checklist_and_short_commands():
    """@33 CA4 la lista nombra los seis puntos y los comandos cortos, sin heredoc."""
    require_local_doc(HARNESS_MANUAL)
    body = "\n".join(
        section_lines(read(HARNESS_MANUAL), "3. Lista de lectura antes de ejecutar")
    )
    missing_commands = [c for c in SHORT_COMMANDS if c not in body]
    assert not missing_commands, missing_commands
    assert "<<" not in body

    # Los puntos se buscan fuera de los comandos, sin backticks ni mayúsculas.
    prose = body
    for command in SHORT_COMMANDS:
        prose = prose.replace(command, "")
    prose = prose.replace("`", "").casefold()
    missing = [
        point
        for point in CHECKLIST
        if not re.search(rf"(?<![\w/]){re.escape(point)}(?!\w)", prose)
    ]
    assert not missing, f"faltan puntos de la lista: {missing}"


def test_33_ca10_manual_no_concrete_paths():
    """@33 CA10 el manual no nombra rutas de planes ni informes concretos."""
    require_local_doc(HARNESS_MANUAL)
    assert CONCRETE_PATH_RE.findall(read(HARNESS_MANUAL)) == []


# --------------------------------------------------------------------------- versionados


def test_33_ca5_claude_md_deny_rule():
    """@33 CA5 CLAUDE.md tiene una sola regla 13, después de la 12, con el texto fijo."""
    rules = section_lines(read(CLAUDE_MD), RULES_HEADING)
    assert numbered(rules, 13) == [RULE_13]
    previous = [line for line in rules[: rules.index(RULE_13)] if line]
    assert previous[-1].startswith("12. ")


def test_33_ca6_test_writer_stops_on_deny():
    """@33 CA6 el test-writer se detiene ante un rechazo y solo usa el plan B autorizado."""
    assert section_lines(read(TEST_WRITER), "Reglas").count(TEST_WRITER_RULE) == 1


def test_33_ca7_code_reviewer_plan_b():
    """@33 CA7 el paso 4 del code-reviewer lee completos los archivos del plan B."""
    steps = section_lines(read(CODE_REVIEWER), "Pasos")
    assert numbered(steps, 4) == [CODE_REVIEWER_STEP]


def test_33_ca8_deny_rules_not_lost():
    """@33 CA8 settings.json conserva todas las reglas deny; agregar otras no falla."""
    deny = json.loads(read(SETTINGS_JSON))["permissions"]["deny"]
    missing = [rule for rule in EXPECTED_DENY if rule not in deny]
    assert not missing, f"faltan reglas deny en .claude/settings.json: {missing}"


def test_33_ca9_new_plan_needs_authorization():
    """@33 CA9 CLAUDE.md y spec-creator exigen autorización humana para un plan nuevo."""
    rules = section_lines(read(CLAUDE_MD), RULES_HEADING)
    assert numbered(rules, 14) == [RULE_14]

    steps = read(SPEC_CREATOR).splitlines()
    assert numbered(steps, 2) == [SPEC_CREATOR_STEP]
    # Los pasos 2 y 3 anteriores pasan a ser 3 y 4.
    (step_3,) = numbered(steps, 3)
    (step_4,) = numbered(steps, 4)
    assert step_3.startswith("3. Si lo incluye, usa el subagente `spec-writer`")
    assert step_4.startswith("4. Muéstrame solo su resumen final.")


@pytest.mark.parametrize(
    "path",
    [CLAUDE_MD, TEST_WRITER, CODE_REVIEWER, SPEC_CREATOR],
    ids=lambda p: p.name,
)
def test_33_ca10_versioned_files_no_concrete_paths(path):
    """@33 CA10 las líneas con `@33` no nombran rutas de planes ni informes concretos."""
    tagged = [line for line in read(path).splitlines() if "@33" in line]
    assert tagged, f"{path.name} no tiene líneas con la etiqueta @33"
    hits = [line for line in tagged if CONCRETE_PATH_RE.search(line)]
    assert hits == []
