"""Subprocess program of the xlsx reader: applies limits, runs the engine, writes JSON. @37 CA7 CA8

Run as `python -I xlsx_worker.py <memory bytes> <seconds>`, with the file on stdin.
Exit code 2 means the engine or the limits are not available; the file is not read.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

# The package is not installed and `-I` ignores the current folder: add the folder
# that contains `wiki_studio`, computed from this file (also in the isolated copy).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ENGINE_UNAVAILABLE = 2


def apply_limits(memory: int, seconds: float) -> None:
    """@37 CA7 CA8 memory, CPU time and file writes; Linux only (plan §2, "Por qué Linux")."""
    if sys.platform != "linux":
        raise RuntimeError("xlsx limits need linux")
    import resource

    cpu = max(1, math.ceil(seconds))
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))


def main(argv: list[str]) -> int:
    """@37 CA8 trusted imports first, then limits, then the untrusted file."""
    try:
        from wiki_studio.xlsx_engine import extract

        apply_limits(int(argv[1]), float(argv[2]))
    except Exception:  # noqa: BLE001 any failure here means the engine is unusable
        return ENGINE_UNAVAILABLE
    result = extract(sys.stdin.buffer.read())
    sys.stdout.buffer.write(
        json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
