"""Studio roles and their capabilities, standard library only. @36 CA8 CA9"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType

_FUNCTIONAL = frozenset(
    {"source.upload", "draft.review", "wiki.publish", "wiki.restore"}
)

# @36 CA9 single source of truth: role -> capabilities
ROLE_CAPABILITIES: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "functional": _FUNCTIONAL,
        "admin": _FUNCTIONAL
        | {"accounts.manage", "settings.manage", "failed_jobs.manage"},
    }
)

# @36 CA8 closed set, derived from the map
ROLES: tuple[str, ...] = tuple(ROLE_CAPABILITIES)


class UnknownRole(Exception):
    """@36 CA8 a role outside ROLES; the message never repeats the received value."""


def validate_roles(roles: Iterable[str]) -> frozenset[str]:
    """@36 CA8 empty -> ValueError; any role outside ROLES -> UnknownRole."""
    unique = frozenset(roles)
    if not unique:
        raise ValueError("roles must not be empty")
    if not unique <= ROLE_CAPABILITIES.keys():
        raise UnknownRole("unknown role")
    return unique


def capabilities_for(roles: Iterable[str]) -> frozenset[str]:
    """@36 CA9 union of the capabilities of `roles`, validated first."""
    return frozenset().union(*(ROLE_CAPABILITIES[r] for r in validate_roles(roles)))
