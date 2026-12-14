"""Tests de @27: login del client, puerta de sesión y 401 del chat.

Plan: docs/plans/specs/beta-2-0/27-client-login-sesion.md.
Solo leen archivos como texto o YAML; no ejecutan pnpm, node, make ni la red.
No verifican `<Header />` ni las props de `SessionGate` más allá de `mode` (los cambia @32).
"""

import re
from pathlib import Path

import pytest
import yaml
from conftest import require_local_doc  # @21 CA10

ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = ROOT / "client"
MESSAGES = ROOT / "server" / "messages" / "es-CL.yaml"
SESSION_GATE = WEB_DIR / "app" / "SessionGate.tsx"
LOGIN_SCREEN = WEB_DIR / "app" / "LoginScreen.tsx"
LOGIN_PAGE = WEB_DIR / "app" / "login" / "page.tsx"
PAGE = WEB_DIR / "app" / "page.tsx"
CHAT_SCREEN = WEB_DIR / "app" / "ChatScreen.tsx"
RISKS = ROOT / "docs" / "RISKS.md"

# Texto JSX literal entre etiquetas (mismo criterio que test_17_chat_screen.py).
_JSX_LITERAL_TEXT = re.compile(r">[ \t]*[A-Za-zÀ-ÿ¿¡][^<>{}\n]*</")

# Subconjunto YAML que entiende parseMessagesYaml (@17 CA1).
_YAML_SUBSET_LINE = re.compile(
    r"""^[a-z][a-z0-9_]*: ("([^"\\]|\\["\\])*"|'([^']|'')*')$"""
)

# @27 CA11 textos aprobados por la persona (P1, 2026-12-14; tabla de la sección 2).
_NEW_TEXTS = {
    "login_title": "Iniciar sesión",
    "login_email_label": "Correo electrónico",
    "login_password_label": "Contraseña",
    "login_submit_button": "Entrar",
    "login_empty_fields": "Ingresa tu correo y tu contraseña.",
    "login_too_long": "El correo o la contraseña son demasiado largos.",
    "login_unavailable": (
        "No pudimos iniciar sesión en este momento. Inténtalo de nuevo en unos minutos."
    ),
    "session_unavailable": (
        "No pudimos verificar tu sesión. Recarga la página en unos minutos."
    ),
}

_COMMON_FORBIDDEN = (
    "localStorage",
    "sessionStorage",
    "document.cookie",
    "console.",
    "dangerouslySetInnerHTML",
)

_RISK_SKIP_REASON = "R-chat-401 sigue abierto: se cierra tras la prueba manual de @27"


def _read(path: Path) -> str:
    assert path.is_file(), f"falta {path.relative_to(ROOT)}"
    return path.read_text(encoding="utf-8")


def _assert_ascii(path: Path, text: str) -> None:
    for number, line in enumerate(text.splitlines(), start=1):
        assert line.isascii(), (
            f"{path.relative_to(ROOT)}:{number} tiene caracteres no ASCII"
        )


def _assert_no_jsx_literal(path: Path, text: str) -> None:
    for number, line in enumerate(text.splitlines(), start=1):
        assert not _JSX_LITERAL_TEXT.search(line), (
            f"{path.relative_to(ROOT)}:{number} tiene texto JSX literal"
        )


def _cells(line: str) -> list[str]:
    stripped = line.strip()
    if not stripped.startswith("|"):
        return []
    return [c.strip() for c in stripped.strip("|").split("|")]


def test_27_ca8_session_gate_and_page_text():
    """@27 CA8 SessionGate.tsx (cliente, fetchMe una vez, bandera cancelled) y page.tsx."""
    gate = _read(SESSION_GATE)
    assert gate.splitlines()[0] == '"use client";'
    for required in (
        "// @27",
        "useEffect(",
        "gateDecision(",
        'window.location.assign("/login")',
        "let cancelled = false",
        "cancelled = true",
        "if (cancelled)",
    ):
        assert required in gate, f"SessionGate.tsx: falta {required!r}"
    assert gate.count("fetchMe(") == 1, (
        "SessionGate.tsx: fetchMe( debe aparecer una vez"
    )
    for forbidden in _COMMON_FORBIDDEN:
        assert forbidden not in gate, f"SessionGate.tsx contiene {forbidden!r}"
    _assert_no_jsx_literal(SESSION_GATE, gate)
    _assert_ascii(SESSION_GATE, gate)

    page = _read(PAGE)
    for required in (
        "loadUiTexts(",
        "loadAuthTexts(",
        "<SessionGate",
        'mode="protected"',
        "<ChatScreen texts=",
    ):
        assert required in page, f"page.tsx: falta {required!r}"
    assert page.count("readFileSync(") == 1, (
        "page.tsx: readFileSync( debe aparecer una vez"
    )


def test_27_ca9_login_page_uses_guest_gate():
    """@27 CA9 login/page.tsx usa SessionGate guest; con sesión, SessionGate navega a /."""
    login_page = _read(LOGIN_PAGE)
    for required in ("<SessionGate", 'mode="guest"', "<LoginScreen"):
        assert required in login_page, f"login/page.tsx: falta {required!r}"
    gate = _read(SESSION_GATE)
    assert 'window.location.assign("/")' in gate, (
        'SessionGate.tsx: falta window.location.assign("/")'
    )


def test_27_ca10_chat_screen_redirects_on_session_required():
    """@27 CA10 ChatScreen.tsx navega a /login cuando send() devuelve session_required."""
    text = _read(CHAT_SCREEN)
    assert '"session_required"' in text, 'ChatScreen.tsx: falta "session_required"'
    assert 'window.location.assign("/login")' in text, (
        'ChatScreen.tsx: falta window.location.assign("/login")'
    )


def test_27_ca11_messages_keys_tagged_and_texts():
    """@27 CA11 8 claves nuevas con '# @27 CA11' y textos aprobados; auth_invalid_credentials existe."""
    text = _read(MESSAGES)
    lines = text.splitlines()
    data = yaml.safe_load(text)

    for key, expected in _NEW_TEXTS.items():
        assert data.get(key) == expected, f"{key}: texto distinto del aprobado"
        matches = [i for i, line in enumerate(lines) if line.startswith(f"{key}:")]
        assert len(matches) == 1, f"{key}: aparece {len(matches)} veces"
        index = matches[0]
        assert index > 0 and lines[index - 1].startswith("# @27 CA11"), (
            f"{key}: la línea anterior debe empezar con '# @27 CA11'"
        )
        assert _YAML_SUBSET_LINE.match(lines[index]), (
            f"{key}: fuera del subconjunto YAML que lee la web"
        )

    # Reutilizada de @24; @27 no fija su texto (lo cambia @32).
    value = data.get("auth_invalid_credentials")
    assert isinstance(value, str) and value.strip() != "", (
        "auth_invalid_credentials: falta o está en blanco"
    )


def test_27_ca12_login_screen_text_and_inputs():
    """@27 CA12 login/page.tsx (servidor, una lectura del YAML) y LoginScreen.tsx (formulario)."""
    login_page = _read(LOGIN_PAGE)
    for required in ('"server"', '"messages"', '"es-CL.yaml"', "loadAuthTexts("):
        assert required in login_page, f"login/page.tsx: falta {required!r}"
    assert login_page.count("readFileSync(") == 1, (
        "login/page.tsx: readFileSync( debe aparecer una vez"
    )
    for forbidden in ('"use client"', "fetch(", "process.env"):
        assert forbidden not in login_page, f"login/page.tsx contiene {forbidden!r}"

    screen = _read(LOGIN_SCREEN)
    assert screen.splitlines()[0] == '"use client";'
    for required in (
        "// @27",
        'type="email"',
        'type="password"',
        'autoComplete="username"',
        'autoComplete="current-password"',
        "htmlFor=",
        "texts.loginTitle",
        "texts.loginEmailLabel",
        "texts.loginPasswordLabel",
        "texts.loginSubmitButton",
        "checkLoginInput(",
        "login(",
        "loginNoticeText(",
        "disabled={",
        'window.location.assign("/")',
    ):
        assert required in screen, f"LoginScreen.tsx: falta {required!r}"

    for path, text in ((LOGIN_SCREEN, screen), (LOGIN_PAGE, login_page)):
        for forbidden in (*_COMMON_FORBIDDEN, "/signup"):
            assert forbidden not in text, (
                f"{path.relative_to(ROOT)} contiene {forbidden!r}"
            )
        _assert_no_jsx_literal(path, text)
        _assert_ascii(path, text)


def test_27_ca13_risk_chat_401_closed():
    """@27 CA13 R-chat-401: 'abierto' -> skip; 'cerrado…@27' -> pasa; otro -> falla."""
    require_local_doc(RISKS)  # @21 CA10
    rows = [
        cells
        for cells in map(_cells, RISKS.read_text(encoding="utf-8").splitlines())
        if cells and cells[0] == "R-chat-401"
    ]
    assert rows, "fila R-chat-401 no encontrada en docs/RISKS.md"
    state = rows[0][-1]
    if state == "abierto":
        pytest.skip(_RISK_SKIP_REASON)
    assert state.startswith("cerrado") and "@27" in state, (
        f"R-chat-401: estado inesperado {state!r}"
    )
