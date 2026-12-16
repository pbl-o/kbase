"""Tests de @32: encabezado con sesión, perfil, páginas "Próximamente" y textos.

Plan: docs/plans/specs/beta-2-0/32-client-encabezado-perfil.md.
Solo leen archivos como texto o YAML; no ejecutan pnpm, node, make ni la red.
El comportamiento en tiempo de ejecución de los componentes va en la prueba manual (§3).
CA1 y CA8 están en client/lib/__tests__/test_32_header.test.ts. CA12 es de conjunto.
"""

import re
from pathlib import Path

import yaml
from test_17_chat_screen import _JSX_LITERAL_TEXT, _YAML_SUBSET_LINE

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "server"
WEB_DIR = ROOT / "client"
APP = WEB_DIR / "app"
MESSAGES = SERVER / "messages" / "es-CL.yaml"
HEADER = APP / "Header.tsx"
SESSION_GATE = APP / "SessionGate.tsx"
PROFILE_SCREEN = APP / "ProfileScreen.tsx"
PAGE = APP / "page.tsx"
LOGIN_PAGE = APP / "login" / "page.tsx"
ADMIN_PAGE = APP / "admin" / "page.tsx"
PRICING_PAGE = APP / "pricing" / "page.tsx"
MORE_PAGE = APP / "more" / "page.tsx"
PROFILE_PAGE = APP / "profile" / "page.tsx"

# @32 CA10 textos aprobados por la persona (2026-12-14; tabla de la sección 2).
_NEW_TEXTS = {
    "header_brand": "KB · Base de Conocimiento",
    "header_login_link": "Iniciar sesión",
    "header_logout_button": "Cerrar sesión",
    "header_prices_link": "Precios",
    "header_more_link": "Más",
    "header_profile_link": "Mi perfil",
    "header_menu_toggle": "Abrir o cerrar el menú",
    "logout_unavailable": (
        "No pudimos cerrar tu sesión. Inténtalo de nuevo en unos minutos."
    ),
    "coming_soon_text": "Próximamente.",
    "profile_title": "Tu perfil",
    "profile_role_label": "Rol",
    "profile_role_admin": "Administrador",
    "profile_role_user": "Usuario",
    "profile_role_none": "Sin rol asignado",
}

# @32 CA11
_INVALID_CREDENTIALS = "El correo o la contraseña no son correctos."

# @32 CA6 CA7 prohibiciones de las páginas de servidor nuevas.
_SERVER_PAGE_FORBIDDEN = ('"use client"', "fetch(", "process.env")

_HEADER_IMPORT = re.compile(r"""["']\.{1,2}/Header["']""")

# Como _JSX_LITERAL_TEXT, pero también ve el texto que Prettier deja en su propia línea.
# `(?<!=)` descarta el `>` de una función flecha.
_JSX_MULTILINE_TEXT = re.compile(r"(?<!=)>\s*[A-Za-zÀ-ÿ¿¡][^<>{}]*</")


def _read(path: Path) -> str:
    assert path.is_file(), f"falta {path.relative_to(ROOT)}"
    return path.read_text(encoding="utf-8")


def _assert_contains(path: Path, text: str, required: tuple[str, ...]) -> None:
    for item in required:
        assert item in text, f"{path.relative_to(ROOT)}: falta {item!r}"


def _assert_lacks(path: Path, text: str, forbidden: tuple[str, ...]) -> None:
    for item in forbidden:
        assert item not in text, f"{path.relative_to(ROOT)} contiene {item!r}"


def _assert_ascii_without_literals(path: Path, text: str) -> None:
    for number, line in enumerate(text.splitlines(), start=1):
        where = f"{path.relative_to(ROOT)}:{number}"
        assert line.isascii(), f"{where} tiene caracteres no ASCII"
        assert not _JSX_LITERAL_TEXT.search(line), f"{where} tiene texto JSX literal"
    found = _JSX_MULTILINE_TEXT.search(text)
    assert found is None, (
        f"{path.relative_to(ROOT)} tiene texto JSX literal: {found.group()!r}"
    )


def _assert_single_yaml_read(path: Path, text: str) -> None:
    assert text.count("readFileSync(") == 1, (
        f"{path.relative_to(ROOT)}: readFileSync( debe aparecer una vez"
    )


def _assert_wrapped_by_gate(path: Path, text: str, child: str) -> None:
    """`child` aparece entre `<SessionGate` y `</SessionGate>`."""
    _assert_contains(path, text, ("<SessionGate", "</SessionGate>"))
    inside = text.split("<SessionGate", 1)[1].split("</SessionGate>", 1)[0]
    assert child in inside, (
        f"{path.relative_to(ROOT)}: falta {child!r} dentro de SessionGate"
    )


def test_32_ca2_header_without_literals():
    """@32 CA2 Header.tsx: cliente, textos por props, rutas existentes y sin literales."""
    text = _read(HEADER)
    assert text.splitlines()[0] == '"use client";'
    _assert_contains(
        HEADER,
        text,
        (
            "// @32",
            "headerView(",
            "texts.brand",
            "texts.pricesLink",
            "texts.moreLink",
            "texts.loginLink",
            "texts.profileLink",
            "texts.logoutButton",
            "aria-label={texts.menuToggle}",
            '"/pricing"',
            '"/more"',
            '"/login"',
            '"/profile"',
            'href="/"',
        ),
    )

    # @31 CA12: el enlace de Admin solo puede nombrarse con estos símbolos exactos;
    # en lo que queda del archivo, "admin" sigue prohibido.
    rest = re.sub(
        r'\bheaderAdminLink\b|\btexts\.adminLink\b|\badminLink\b|"\.\./lib/admin"',
        "",
        text,
    )
    assert "admin" not in rest.lower(), "Header.tsx contiene 'admin'"

    lowered = text.lower()
    for forbidden in (
        "knowbase",
        "features",
        "about",
        "contact",
        "log in",
        "get started",
        "signup",
    ):
        assert forbidden not in lowered, f"Header.tsx contiene {forbidden!r}"
    # El nombre viejo del enlace de precios; no choca con la ruta "/pricing".
    assert not re.search(r"""["'>]\s*pricing\s*["'<]""", text, re.IGNORECASE), (
        "Header.tsx: 'Pricing' escrito como literal"
    )

    _assert_lacks(
        HEADER,
        text,
        (
            'aria-label="',
            'name: "',
            "fetch(",
            "localStorage",
            "sessionStorage",
            "document.cookie",
            "console.",
        ),
    )
    _assert_ascii_without_literals(HEADER, text)


def test_32_ca3_header_logout_button_wiring():
    """@32 CA3 Header.tsx: botón "Cerrar sesión" con logout(), logoutNext() y su aviso."""
    _assert_contains(
        HEADER,
        _read(HEADER),
        (
            "logout(",
            "logoutNext(",
            "disabled={",
            "texts.logoutUnavailable",
            'window.location.assign("/login")',
        ),
    )


def test_32_ca4_session_gate_single_fetch_me():
    """@32 CA4 SessionGate.tsx pinta Header, usa MeContext y es el único con fetchMe(."""
    gate = _read(SESSION_GATE)
    # `\b` evita que un genérico como `<HeaderTexts>` cuente como el componente.
    assert re.search(r"<Header\b", gate), "SessionGate.tsx: falta '<Header'"
    _assert_contains(
        SESSION_GATE,
        gate,
        (
            "MeContext",
            "let cancelled = false",
            "cancelled = true",
            "if (cancelled)",
        ),
    )
    assert gate.count("fetchMe(") == 1, (
        "SessionGate.tsx: fetchMe( debe aparecer una vez"
    )

    others = [
        path
        for path in sorted(APP.rglob("*"))
        if path.suffix in {".ts", ".tsx"} and path != SESSION_GATE
    ]
    assert PAGE in others, "client/app: no se encontraron los archivos a revisar"
    for path in others:
        _assert_lacks(path, _read(path), ("fetchMe(",))


def test_32_ca5_pages_render_header_via_gate():
    """@32 CA5 /, /login y /admin: sin <Header propio; headerTexts con una sola lectura."""
    for path, mode, child, loaders in (
        (PAGE, "protected", "<ChatScreen texts=", ("loadUiTexts(", "loadAuthTexts(")),
        (LOGIN_PAGE, "guest", "<LoginScreen", ("loadAuthTexts(",)),
        (
            ADMIN_PAGE,
            "protected",
            "<AdminScreen texts=",
            ("loadAuthTexts(", "loadAdminTexts("),
        ),
    ):
        text = _read(path)
        _assert_lacks(path, text, ("<Header",))
        assert not _HEADER_IMPORT.search(text), (
            f"{path.relative_to(ROOT)}: no debe importar Header"
        )
        _assert_contains(
            path,
            text,
            (f'mode="{mode}"', "loadHeaderTexts(", "headerTexts={", *loaders),
        )
        _assert_single_yaml_read(path, text)
        _assert_wrapped_by_gate(path, text, child)


def test_32_ca6_coming_soon_pages():
    """@32 CA6 /pricing y /more: páginas públicas de servidor con título y "Próximamente"."""
    for path, title in ((PRICING_PAGE, "pricesLink"), (MORE_PAGE, "moreLink")):
        text = _read(path)
        _assert_contains(
            path,
            text,
            (
                "// @32",
                'mode="public"',
                "loadHeaderTexts(",
                "loadAuthTexts(",
                "es-CL.yaml",
                "<SessionGate",
                "comingSoonText",
                title,
            ),
        )
        _assert_single_yaml_read(path, text)
        _assert_lacks(path, text, _SERVER_PAGE_FORBIDDEN)
        _assert_ascii_without_literals(path, text)


def test_32_ca7_profile_page_protected_uses_context():
    """@32 CA7 /profile: página de servidor protegida; ProfileScreen lee MeContext."""
    page = _read(PROFILE_PAGE)
    _assert_contains(
        PROFILE_PAGE,
        page,
        (
            "// @32",
            'mode="protected"',
            "loadHeaderTexts(",
            "loadAuthTexts(",
            "es-CL.yaml",
        ),
    )
    _assert_wrapped_by_gate(PROFILE_PAGE, page, "<ProfileScreen")
    _assert_single_yaml_read(PROFILE_PAGE, page)
    _assert_lacks(PROFILE_PAGE, page, _SERVER_PAGE_FORBIDDEN)
    _assert_ascii_without_literals(PROFILE_PAGE, page)

    screen = _read(PROFILE_SCREEN)
    assert screen.splitlines()[0] == '"use client";'
    _assert_contains(
        PROFILE_SCREEN,
        screen,
        (
            "// @32",
            "MeContext",
            "profileRoleText(",
            "texts.profileTitle",
            "texts.profileRoleLabel",
        ),
    )
    _assert_lacks(PROFILE_SCREEN, screen, ("fetchMe(",))


def test_32_ca9_profile_hides_access_id():
    """@32 CA9 ProfileScreen.tsx no usa access_id ni email, ni tiene textos literales."""
    screen = _read(PROFILE_SCREEN)
    _assert_lacks(PROFILE_SCREEN, screen, ("accessId", "access_id", "email"))
    _assert_ascii_without_literals(PROFILE_SCREEN, screen)


def test_32_ca10_messages_keys_tagged_and_texts():
    """@32 CA10 14 claves nuevas con '# @32 CA10' encima, textos aprobados y subconjunto YAML."""
    text = _read(MESSAGES)
    lines = text.splitlines()
    data = yaml.safe_load(text)

    for key, expected in _NEW_TEXTS.items():
        assert data.get(key) == expected, f"{key}: texto distinto del aprobado"
        matches = [i for i, line in enumerate(lines) if line.startswith(f"{key}:")]
        assert len(matches) == 1, f"{key}: aparece {len(matches)} veces"
        index = matches[0]
        assert index > 0 and lines[index - 1].startswith("# @32 CA10"), (
            f"{key}: la línea anterior debe empezar con '# @32 CA10'"
        )
        assert _YAML_SUBSET_LINE.match(lines[index]), (
            f"{key}: fuera del subconjunto YAML que lee la web"
        )


def test_32_ca11_auth_invalid_credentials_text_and_tag():
    """@32 CA11 auth_invalid_credentials dice "correo", con su etiqueta y solo en el YAML."""
    lines = _read(MESSAGES).splitlines()
    key = "auth_invalid_credentials:"
    found = [i for i, line in enumerate(lines) if line.startswith(key)]
    assert [lines[i] for i in found] == [f'{key} "{_INVALID_CREDENTIALS}"']
    assert found[0] > 0 and lines[found[0] - 1] == "# @24 CA14 @32 CA11"

    # El servidor y el client leen el texto desde el YAML: no hay copias en el código.
    sources = [
        *SERVER.glob("*.py"),
        *(SERVER / "providers").rglob("*.py"),
        *APP.rglob("*.tsx"),
        *(WEB_DIR / "lib").glob("*.ts"),
    ]
    assert SERVER / "main.py" in sources and LOGIN_PAGE in sources
    for path in sources:
        _assert_lacks(path, _read(path), (_INVALID_CREDENTIALS,))
