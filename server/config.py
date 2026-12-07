"""Central configuration: project paths from KB_* environment variables.

@04 CA1 CA2 CA3 CA4. Never reads `.env` and never touches the disk.
"""

# @04 CA12
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

_DEFAULT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    """@04 CA1 CA3 immutable project paths."""

    repo_root: Path
    wiki_dir: Path
    logs_dir: Path
    messages_path: Path
    prompts_dir: Path
    chains_path: Path


def _get(env: Mapping[str, str], key: str) -> str | None:
    value = env.get(key)
    return value if value else None


def _override(env: Mapping[str, str], key: str, root: Path, default: Path) -> Path:
    """@04 CA2 b absolute as-is, relative against repo_root, empty means unset."""
    value = _get(env, key)
    if value is None:
        return default
    path = Path(value)
    return path if path.is_absolute() else root / path


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """@04 CA1 CA2 CA3 CA4 build Settings from env (defaults to os.environ)."""
    if env is None:
        env = os.environ

    root_value = _get(env, "KB_ROOT")
    if root_value is None:
        root = _DEFAULT_ROOT
    else:
        root = Path(root_value)
        if not root.is_absolute():
            # @04 CA2 · provisional (P6): relative KB_ROOT resolves against the cwd
            root = root.resolve()

    # @04 CA1 · provisional: wiki falsa elegida por Claude a pedido de la persona;
    # se redirige a la wiki real en un plan futuro
    # @19 CA3 same fixture wiki as before (D-a); only the path moves under server/
    default_wiki = root / "server" / "tests" / "fixtures" / "wiki"

    return Settings(
        repo_root=root,
        wiki_dir=_override(env, "KB_WIKI_DIR", root, default_wiki),
        logs_dir=_override(env, "KB_LOGS_DIR", root, root / "server" / "logs"),
        messages_path=_override(
            env, "KB_MESSAGES_PATH", root, root / "server" / "messages" / "es-CL.yaml"
        ),
        prompts_dir=root / "server" / "prompts",
        chains_path=root / "server" / "chains.yaml",  # @19 CA3
    )
