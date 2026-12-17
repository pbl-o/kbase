"""Tests de @17: pantalla de chat y textos (docs/plans/specs/beta-1-0/17-chat-screen-and-texts.md).

Solo leen archivos como texto, JSON o YAML; no ejecutan pnpm, node, make ni la red.
No fijan el valor exacto de los textos de messages/es-CL.yaml.
"""

import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = ROOT / "client"
MESSAGES = ROOT / "server" / "messages" / "es-CL.yaml"
CHAT_SCREEN = WEB_DIR / "app" / "ChatScreen.tsx"
PAGE = WEB_DIR / "app" / "page.tsx"
LAYOUT = WEB_DIR / "app" / "layout.tsx"
GLOBALS_CSS = WEB_DIR / "app" / "globals.css"
UI_TEXTS = WEB_DIR / "lib" / "uiTexts.ts"
CHAT_SESSION = WEB_DIR / "lib" / "chatSession.ts"
POSTCSS = WEB_DIR / "postcss.config.mjs"
CSS_TYPES = WEB_DIR / "types" / "css.d.ts"
WEB_PACKAGE = WEB_DIR / "package.json"
TEST_02 = ROOT / "server" / "tests" / "test_02_web_base.py"

_NEW_KEYS = (
    "chat_question_label",
    "chat_send_button",
    "chat_thinking",
    "chat_incomplete_notice",
    "chat_question_empty",
    "chat_question_invalid",
    "chat_service_unavailable",
    "chat_connection_failed",
)

# Subconjunto YAML que entiende parseMessagesYaml (@17 CA1).
_YAML_SUBSET_LINE = re.compile(
    r"""^[a-z][a-z0-9_]*: ("([^"\\]|\\["\\])*"|'([^']|'')*')$"""
)

# Texto JSX literal entre etiquetas.
_JSX_LITERAL_TEXT = re.compile(r">[ \t]*[A-Za-zÀ-ÿ¿¡][^<>{}\n]*</")

# Scripts fijados por @02 CA3; @17 no los cambia.
_WEB_SCRIPTS = {
    "dev": "NEXT_TELEMETRY_DISABLED=1 next dev",
    "build": "NEXT_TELEMETRY_DISABLED=1 next build",
    "start": "NEXT_TELEMETRY_DISABLED=1 next start",
    "typecheck": "tsc --noEmit",
    "format:check": "prettier --check .",
}


def _read(path: Path) -> str:
    assert path.is_file(), f"falta {path.relative_to(ROOT)}"
    return path.read_text(encoding="utf-8")


def _key_line_index(lines: list[str], key: str) -> int:
    matches = [i for i, line in enumerate(lines) if line.startswith(f"{key}:")]
    assert len(matches) == 1, f"messages: la clave {key!r} aparece {len(matches)} veces"
    return matches[0]


def test_17_ca3_messages_keys_and_yaml_subset():
    """@17 CA3 claves nuevas etiquetadas, question_too_long intacta, subconjunto YAML."""
    text = _read(MESSAGES)
    lines = text.splitlines()
    data = yaml.safe_load(text)

    for key in _NEW_KEYS:
        assert isinstance(data.get(key), str), f"{key}: falta o no es texto"
        assert data[key].strip() != "", f"{key}: vacía"
        index = _key_line_index(lines, key)
        assert index > 0 and lines[index - 1].startswith("# @17 CA3"), (
            f"{key}: la línea anterior debe empezar con '# @17 CA3'"
        )

    # question_too_long (@12) se reutiliza sin cambiar su etiqueta.
    assert isinstance(data.get("question_too_long"), str)
    assert data["question_too_long"].strip() != ""
    index = _key_line_index(lines, "question_too_long")
    previous = lines[index - 1]
    assert previous.startswith("# @12"), "question_too_long perdió su etiqueta @12"
    assert "@17" not in previous

    for number, line in enumerate(lines, start=1):
        if line.strip() == "" or line.startswith("#"):
            continue
        assert _YAML_SUBSET_LINE.match(line), (
            f"messages/es-CL.yaml:{number} fuera del subconjunto que lee la web"
        )


def test_17_ca11_chat_screen_component_text():
    """@17 CA11 ChatScreen.tsx: cliente, sesión en useEffect, sin texto literal ni red."""
    text = _read(CHAT_SCREEN)
    lines = text.splitlines()

    assert lines[0] == '"use client";'
    assert "// @17" in text

    for required in (
        "useReducer(chatReducer, initialChatState)",
        "useRef(",
        "useEffect(",
        "createChatSession(",
        ".dispose()",
        "preventDefault(",
        "deriveView(",
        "disabled={view.busy}",
        "texts.questionLabel",
        "texts.sendButton",
        'aria-live="polite"',
        "className=",
        "whitespace-pre-wrap",
    ):
        assert required in text, f"ChatScreen.tsx: falta {required!r}"

    for forbidden in (
        "style={",
        "fetch(",
        '"/chat/stream"',
        "[[p:",
        "localStorage",
        "sessionStorage",
        "document.cookie",
        "console.",
        "href",
        "<a ",
        "onClick",
        "dangerouslySetInnerHTML",
        "process.env",
        "wiki/",
        "logs/",
        "node:",
        'placeholder="',
        'aria-label="',
        'title="',
        'alt="',
    ):
        assert forbidden not in text, f"ChatScreen.tsx contiene {forbidden!r}"

    for number, line in enumerate(lines, start=1):
        assert not _JSX_LITERAL_TEXT.search(line), (
            f"ChatScreen.tsx:{number} tiene texto JSX literal"
        )


def test_17_ca12_page_isolation_and_02_ca5_retired():
    """@17 CA12 page.tsx lee los textos; layout intacto; código ASCII; @02 CA5 retirado."""
    page = _read(PAGE)
    for required in ("// @17", "loadUiTexts(", "es-CL.yaml", "<ChatScreen texts="):
        assert required in page, f"page.tsx: falta {required!r}"
    for forbidden in (
        "@02 CA5",
        '"use client"',
        "fetch(",
        "/chat/stream",
        "wiki",
        "logs",
        "process.env",
    ):
        assert forbidden not in page, f"page.tsx contiene {forbidden!r}"

    layout = _read(LAYOUT)
    assert '<html lang="es-CL">' in layout
    assert "{children}" in layout
    assert "metadata" not in layout
    assert any(
        line.strip().startswith('import "./globals.css";')
        for line in layout.splitlines()
    ), 'layout.tsx: falta la línea import "./globals.css";'

    for path in (UI_TEXTS, CHAT_SESSION, CHAT_SCREEN, PAGE):
        for number, line in enumerate(_read(path).splitlines(), start=1):
            assert line.isascii(), (
                f"{path.relative_to(ROOT)}:{number} tiene caracteres no ASCII"
            )

    for path in (UI_TEXTS, CHAT_SESSION):
        text = _read(path)
        assert "// @17" in text, f"{path.name}: falta // @17"
        for forbidden in (
            '"use client"',
            "localStorage",
            "sessionStorage",
            "document.cookie",
            "console.",
            "fetch(",
        ):
            assert forbidden not in text, f"{path.name} contiene {forbidden!r}"

    test_02 = _read(TEST_02)
    assert "def test_02_ca5_app_shell_is_empty" not in test_02
    for prefix in ("ca1", "ca2", "ca3", "ca4", "ca6", "ca7"):
        assert re.search(rf"^def test_02_{prefix}_\w+\(", test_02, re.MULTILINE), (
            f"test_02_{prefix}_… debe seguir en tests/test_02_web_base.py"
        )


def test_17_ca13_tailwind_setup():
    """@17 CA13 Tailwind v4 exacto, PostCSS, globals.css, css.d.ts y sin configs extra."""
    package = json.loads(_read(WEB_PACKAGE))
    dev = package["devDependencies"]
    assert dev.get("tailwindcss") == "4.3.5"
    assert dev.get("@tailwindcss/postcss") == "4.3.5"
    assert package["scripts"] == _WEB_SCRIPTS

    assert '"@tailwindcss/postcss"' in _read(POSTCSS)
    assert '@import "tailwindcss";' in [
        line.strip() for line in _read(GLOBALS_CSS).splitlines()
    ]
    assert 'declare module "*.css";' in _read(CSS_TYPES)

    for pattern in ("tailwind.config.*", "vitest.config.*", "vite.config.*"):
        found = sorted(p.name for p in WEB_DIR.glob(pattern))
        assert found == [], f"no debe existir {pattern}: {found}"

    test_02_lines = _read(TEST_02).splitlines()
    for name in ('"tailwindcss"', '"@tailwindcss/postcss"'):
        assert any(name in line and "# @17 CA13" in line for line in test_02_lines), (
            f"test_02_ca1_…: falta {name} con '# @17 CA13'"
        )
