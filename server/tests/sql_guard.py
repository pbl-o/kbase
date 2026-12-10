"""Verificador estático de SQL parametrizado (@23 CA4).

Revisa con `ast` el primer argumento de cada llamada `.execute(...)` o
`.executemany(...)` de un archivo y devuelve `"<archivo>:<línea>"` por cada
llamada que no use una forma aceptada. Nunca devuelve texto SQL.

Formas aceptadas: literal `str`; constante de módulo asignada una sola vez a un
literal `str`; `sql.SQL(<literal o constante>)`, con o sin `.format(...)`;
`sql.Composed([...])` con piezas `sql.SQL(<literal o constante>)`,
`sql.Identifier`, `sql.Literal` o `sql.Placeholder`; y un nombre que esté en
`allowed_dynamic`. Todo lo demás se rechaza (regla por defecto).
"""

from __future__ import annotations

import ast
from collections.abc import Set as AbstractSet
from pathlib import Path

EXECUTE_METHODS = frozenset({"execute", "executemany"})
COMPOSED_PARTS = frozenset({"Identifier", "Literal", "Placeholder"})


def check_parameterized_sql(
    path: Path, allowed_dynamic: AbstractSet[str] = frozenset()
) -> list[str]:
    """@23 CA4 lista `"<path.name>:<lineno>"` por cada llamada con SQL no parametrizado."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    constants = _module_str_constants(tree)
    bad: list[int] = []
    for node in ast.walk(tree):
        if not _is_execute_call(node):
            continue
        query = _query_argument(node)
        if query is None or not _accepted(query, constants, allowed_dynamic):
            bad.append(node.lineno)
    return [f"{Path(path).name}:{line}" for line in sorted(bad)]


def _module_str_constants(tree: ast.Module) -> frozenset[str]:
    """Nombres de módulo asignados exactamente una vez, y a un literal `str`."""
    counts: dict[str, int] = {}
    literal: set[str] = set()
    for stmt in tree.body:
        targets: list[ast.expr] = []
        value: ast.expr | None = None
        if isinstance(stmt, ast.Assign):
            targets, value = stmt.targets, stmt.value
        elif isinstance(stmt, ast.AnnAssign):
            targets, value = [stmt.target], stmt.value
        elif isinstance(stmt, ast.AugAssign):
            targets = [stmt.target]
        for target in targets:
            for name in ast.walk(target):
                if isinstance(name, ast.Name):
                    counts[name.id] = counts.get(name.id, 0) + 1
                    if (
                        isinstance(target, ast.Name)
                        and len(targets) == 1
                        and _is_str_literal(value)
                    ):
                        literal.add(name.id)
    return frozenset(n for n in literal if counts.get(n) == 1)


def _is_execute_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in EXECUTE_METHODS
    )


def _query_argument(call: ast.Call) -> ast.expr | None:
    if call.args:
        first = call.args[0]
        return None if isinstance(first, ast.Starred) else first
    for kw in call.keywords:
        if kw.arg == "query":
            return kw.value
    return None


def _is_str_literal(node: ast.expr | None) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _is_sql_attr(func: ast.expr, names: frozenset[str] | set[str]) -> bool:
    return (
        isinstance(func, ast.Attribute)
        and func.attr in names
        and isinstance(func.value, ast.Name)
        and func.value.id == "sql"
    )


def _is_static_text(node: ast.expr, constants: frozenset[str]) -> bool:
    return _is_str_literal(node) or (
        isinstance(node, ast.Name) and node.id in constants
    )


def _is_sql_sql(node: ast.expr, constants: frozenset[str]) -> bool:
    """`sql.SQL(<literal o constante>)` sin otros argumentos."""
    return (
        isinstance(node, ast.Call)
        and _is_sql_attr(node.func, {"SQL"})
        and len(node.args) == 1
        and not node.keywords
        and _is_static_text(node.args[0], constants)
    )


def _accepted(
    node: ast.expr, constants: frozenset[str], allowed_dynamic: AbstractSet[str]
) -> bool:
    if _is_static_text(node, constants):
        return True
    if isinstance(node, ast.Name):
        return node.id in allowed_dynamic
    if not isinstance(node, ast.Call):
        return False
    if _is_sql_sql(node, constants):
        return True
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr == "format":
        return _is_sql_sql(func.value, constants)
    if _is_sql_attr(func, {"Composed"}):
        if len(node.args) != 1 or node.keywords:
            return False
        seq = node.args[0]
        if not isinstance(seq, ast.List | ast.Tuple):
            return False
        return all(_composed_part_ok(part, constants) for part in seq.elts)
    return False


def _composed_part_ok(part: ast.expr, constants: frozenset[str]) -> bool:
    if _is_sql_sql(part, constants):
        return True
    return isinstance(part, ast.Call) and _is_sql_attr(part.func, COMPOSED_PARTS)
