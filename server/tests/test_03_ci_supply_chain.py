"""Tests de @03: CI y cadena de suministro (GitHub Actions).

Solo leen `.github/workflows/ci.yml` como texto (sin parser YAML) y
`server/pyproject.toml` con tomllib; no ejecutan git, uv, pnpm, make ni la red.

Reglas de lectura (plan @03, sección 1):
- "línea recortada" = línea sin espacios al inicio ni al final;
- requisitos positivos: solo líneas recortadas que no empiezan con `#`;
- prohibiciones: todo el archivo, comentarios incluidos.
"""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CI_YML = ROOT / ".github" / "workflows" / "ci.yml"
PYPROJECT = ROOT / "server" / "pyproject.toml"

USES_RE = re.compile(
    r"^(- )?uses: ([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)@[0-9a-f]{40} # v\d+(\.\d+){0,2}$"
)
EXPECTED_ACTIONS = {
    "actions/checkout",
    "pnpm/action-setup",
    "actions/setup-node",
    "astral-sh/setup-uv",
}
UV_MIN_VERSION = (0, 9, 17)


def _read_ci() -> str:
    assert CI_YML.is_file(), f"no existe {CI_YML.relative_to(ROOT)}"
    return CI_YML.read_text(encoding="utf-8")


def _raw_lines(text: str) -> list[str]:
    return text.splitlines()


def _all_trimmed(text: str) -> list[str]:
    """Todas las líneas recortadas (para prohibiciones)."""
    return [line.strip() for line in text.splitlines()]


def _positive_raw(text: str) -> list[str]:
    """Líneas sin recortar cuya versión recortada no empieza con `#`."""
    return [line for line in text.splitlines() if not line.strip().startswith("#")]


def _positive_trimmed(text: str) -> list[str]:
    """Líneas recortadas que no empiezan con `#` (para requisitos positivos)."""
    return [t for t in _all_trimmed(text) if not t.startswith("#")]


def _assert_absent(text: str, forbidden: list[str]) -> None:
    found = [f for f in forbidden if f in text]
    assert not found, f"textos prohibidos presentes en ci.yml: {found}"


def _matching(lines: list[str], pattern: str) -> list[re.Match]:
    rx = re.compile(pattern)
    return [m for m in (rx.search(line) for line in lines) if m]


def test_03_ca1_triggers():
    """@03 CA1 disparadores push a main y pull_request; nunca pull_request_target ni workflow_run."""
    text = _read_ci()
    raw = _positive_raw(text)

    for expected in ("on:", "  push:", "    branches: [main]", "  pull_request:"):
        assert expected in raw, f"falta la línea exacta {expected!r} en ci.yml"

    _assert_absent(text, ["pull_request_target", "workflow_run"])


def test_03_ca2_read_only_no_secrets_no_cache():
    """@03 CA2 permisos de solo lectura, sin secretos, sin rutas de datos y sin caché."""
    text = _read_ci()
    raw = _positive_raw(text)
    trimmed_all = _all_trimmed(text)
    positive = _positive_trimmed(text)

    assert "permissions:" in raw, "falta la línea exacta 'permissions:' sin indentación"
    assert "  contents: read" in raw, "falta la línea exacta '  contents: read'"

    write_lines = [t for t in trimmed_all if re.search(r":\s*write\b", t)]
    assert not write_lines, f"permisos de escritura en ci.yml: {write_lines}"

    _assert_absent(
        text,
        ["secrets.", "actions/cache", "upload-artifact", "wiki/", "logs/", ".env"],
    )

    cache_lines = [t for t in trimmed_all if re.match(r"^(- )?cache:", t)]
    assert not cache_lines, f"clave 'cache:' prohibida en ci.yml: {cache_lines}"

    for expected in (
        "persist-credentials: false",
        "enable-cache: false",
        "package-manager-cache: false",
    ):
        count = positive.count(expected)
        assert count == 1, f"{expected!r} aparece {count} veces (se espera 1)"

    _assert_absent(text, ["enable-cache: true", "package-manager-cache: true"])


def test_03_ca3_actions_pinned_by_sha():
    """@03 CA3 cada `uses:` fijado por SHA de 40 hex con versión en comentario; 4 acciones exactas."""
    text = _read_ci()
    uses_lines = [t for t in _all_trimmed(text) if t.startswith(("uses:", "- uses:"))]
    assert uses_lines, "ci.yml no tiene líneas 'uses:'"

    names: list[str] = []
    for line in uses_lines:
        match = USES_RE.match(line)
        assert match, f"acción no fijada por SHA completo con '# vX.Y.Z': {line!r}"
        names.append(match.group(2))

    assert set(names) == EXPECTED_ACTIONS
    duplicated = sorted({n for n in names if names.count(n) > 1})
    assert not duplicated, f"acciones en más de una línea 'uses:': {duplicated}"


def test_03_ca4_tool_versions_pinned_once():
    """@03 CA4 runner, Node, uv, Python y UV_LOCKED fijados una sola vez; sin corepack."""
    text = _read_ci()
    positive = _positive_trimmed(text)

    for exact in ("runs-on: ubuntu-24.04", 'UV_PYTHON: "3.12"', 'UV_LOCKED: "1"'):
        count = positive.count(exact)
        assert count == 1, f"{exact!r} aparece {count} veces (se espera 1)"

    node = _matching(positive, r'^node-version: "24\.\d+\.\d+"$')
    assert len(node) == 1, f"se espera 1 'node-version: \"24.X.Y\"', hay {len(node)}"

    uv = _matching(positive, r'^version: "(\d+)\.(\d+)\.(\d+)"$')
    assert len(uv) == 1, f"se espera 1 'version: \"X.Y.Z\"' (uv), hay {len(uv)}"
    uv_version = tuple(int(g) for g in uv[0].groups())
    assert uv_version >= UV_MIN_VERSION, f"uv {uv_version} < {UV_MIN_VERSION}"

    with PYPROJECT.open("rb") as fh:
        data = tomllib.load(fh)
    assert data["tool"]["uv"]["required-version"] == ">=0.9.17"

    _assert_absent(text, ["corepack"])


def test_03_ca5_frozen_installs_then_checks():
    """@03 CA5 instalaciones congeladas y luego lint/test, en orden; sin regenerar bloqueos."""
    text = _read_ci()
    positive = _positive_trimmed(text)

    steps = [
        "run: uv sync --locked",
        "run: pnpm install --frozen-lockfile",
        "run: make lint",
        "run: make test",
    ]
    indices = []
    for step in steps:
        count = positive.count(step)
        assert count == 1, f"{step!r} aparece {count} veces (se espera 1)"
        indices.append(positive.index(step))
    assert indices == sorted(indices), (
        f"pasos fuera de orden: {list(zip(steps, indices))}"
    )

    after_sync = indices[0] + 1
    assert after_sync < len(positive), "no hay línea después de 'run: uv sync --locked'"
    assert positive[after_sync] == "working-directory: server"

    _assert_absent(
        text,
        [
            "--no-frozen-lockfile",
            "uv lock",
            "uv add",
            "pnpm add",
            "pnpm update",
            "--frozen=false",
            "allowBuilds",
            "cd server",
        ],
    )
