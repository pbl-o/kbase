"""Tests de @36: roles del studio y sus capacidades.

`wiki_studio.roles` se importa dentro de cada test, para que su ausencia sea una
falla del test y no un error al cargar el archivo.
"""

from __future__ import annotations

import pytest

FUNCTIONAL = frozenset(
    {"source.upload", "draft.review", "wiki.publish", "wiki.restore"}
)
ADMIN = FUNCTIONAL | {"accounts.manage", "settings.manage", "failed_jobs.manage"}

# El último es un texto en lugar de una lista: se recorre letra por letra.
UNKNOWN = (["user"], ["Admin"], [""], ["admin", "user"], "admin")


def test_36_ca8_validate_roles():
    """@36 CA8 solo `functional` y `admin`; desconocidos y lista vacía se rechazan."""
    from wiki_studio.roles import ROLES, UnknownRole, validate_roles

    assert ROLES == ("functional", "admin")

    single = validate_roles(["functional"])
    assert isinstance(single, frozenset)
    assert single == frozenset({"functional"})
    assert validate_roles(["admin", "functional", "admin"]) == frozenset(ROLES)

    for roles in UNKNOWN:
        with pytest.raises(UnknownRole) as unknown:
            validate_roles(roles)
        assert str(unknown.value) == "unknown role", roles

    with pytest.raises(ValueError) as empty:
        validate_roles([])
    assert str(empty.value) == "roles must not be empty"


def test_36_ca9_capabilities_exact():
    """@36 CA9 cada rol tiene exactamente sus capacidades y el mapa no se puede modificar."""
    from wiki_studio.roles import ROLE_CAPABILITIES

    assert dict(ROLE_CAPABILITIES) == {"functional": FUNCTIONAL, "admin": ADMIN}
    for role, capabilities in ROLE_CAPABILITIES.items():
        assert isinstance(capabilities, frozenset), role

    with pytest.raises(TypeError):
        ROLE_CAPABILITIES["user"] = frozenset({"wiki.publish"})
    with pytest.raises(TypeError):
        ROLE_CAPABILITIES["functional"] = ADMIN
    assert dict(ROLE_CAPABILITIES) == {"functional": FUNCTIONAL, "admin": ADMIN}


def test_36_ca9_capabilities_for_union():
    """@36 CA9 capabilities_for une las capacidades y rechaza lo mismo que validate_roles."""
    from wiki_studio.roles import UnknownRole, capabilities_for

    functional = capabilities_for(["functional"])
    assert isinstance(functional, frozenset)
    assert functional == FUNCTIONAL
    assert capabilities_for(["admin"]) == ADMIN
    assert capabilities_for(["admin", "functional"]) == ADMIN
    # acepta cualquier iterable, también uno que solo se recorre una vez
    assert capabilities_for(iter(["functional", "admin"])) == ADMIN

    for roles in UNKNOWN:
        with pytest.raises(UnknownRole) as unknown:
            capabilities_for(roles)
        assert str(unknown.value) == "unknown role", roles

    with pytest.raises(ValueError) as empty:
        capabilities_for([])
    assert str(empty.value) == "roles must not be empty"
