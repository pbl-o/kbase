"""Tests de @37: ejecución aislada de la lectura (controles previos, subproceso y topes).

Plan: §1 CA7 y CA8; §2 "Pasos de read_workbook" y "Pasos de xlsx_worker.py".
Reemplazan `xlsx_reader.WORKER` por programas falsos escritos en `tmp_path`; los
programas reales del studio solo se usan para los topes de memoria, tiempo y escritura.
"""

from __future__ import annotations

import dataclasses
import io
import json
import os
import time
import zipfile
from pathlib import Path

import pytest

STUDIO = Path(__file__).resolve().parents[1]
ENGINE_MISSING = "xlsx engine is not available"
VALID_OUTPUT = {"sheets": ["Hoja1"], "cells": [], "notices": []}
VALID_CELL = {
    "sheet": "Hoja1",
    "ref": "A1",
    "kind": "text",
    "value": "hola",
    "formula": None,
    "number_format": None,
    "merged_range": None,
    "hidden": False,
}


def fake_worker(tmp_path: Path, name: str, body: str) -> Path:
    """Programa falso: recibe los mismos argumentos que el real y corre con `-I`."""
    path = tmp_path / f"{name}.py"
    path.write_text(
        "import json, os, sys, time\n"
        f"STUDIO = {str(STUDIO)!r}\n"
        f"TMP = {str(tmp_path)!r}\n" + body,
        encoding="utf-8",
    )
    return path


def use_worker(monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    from wiki_studio import xlsx_reader

    monkeypatch.setattr(xlsx_reader, "WORKER", path)


def read(data: bytes, limits=None):
    from wiki_studio.xlsx_reader import Limits, read_workbook

    return read_workbook(data, "libro.xlsx", limits if limits is not None else Limits())


def rejected_code(data: bytes, limits=None) -> str:
    from wiki_studio.xlsx_reader import XlsxError

    with pytest.raises(XlsxError) as caught:
        read(data, limits)
    return caught.value.code


def engine_missing(data: bytes, limits=None) -> RuntimeError:
    with pytest.raises(RuntimeError) as caught:
        read(data, limits)
    error = caught.value
    assert type(error) is RuntimeError
    assert str(error) == ENGINE_MISSING
    assert error.__cause__ is None
    return error


def emit(output: object) -> str:
    return f"sys.stdin.buffer.read()\nsys.stdout.write(json.dumps({output!r}))\n"


# --------------------------------------------------------------------------- CA7


def test_37_ca7_previous_checks_do_not_launch(make_xlsx, monkeypatch, tmp_path):
    """@37 CA7 tamaño, partes internas y contenido descomprimido se revisan sin lanzar el subproceso."""
    from wiki_studio.xlsx_reader import Limits, XlsxError, read_workbook

    marker = tmp_path / "launched"
    worker = fake_worker(
        tmp_path,
        "marker",
        "open(os.path.join(TMP, 'launched'), 'a').close()\n" + emit(VALID_OUTPUT),
    )
    use_worker(monkeypatch, worker)

    data = make_xlsx(make_xlsx.sheet("Hoja1"))
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
    exact = Limits(
        max_file_bytes=len(data),
        max_entries=len(infos),
        max_uncompressed_bytes=sum(info.file_size for info in infos),
    )
    over = {
        "max_file_bytes": "file_too_large",
        "max_entries": "too_many_entries",
        "max_uncompressed_bytes": "uncompressed_too_large",
    }
    for field, code in over.items():
        limits = dataclasses.replace(exact, **{field: getattr(exact, field) - 1})
        assert rejected_code(data, limits) == code, field
        assert not marker.exists(), field
    for data_, filename, code in (
        (data, "libro.csv", "unsupported_extension"),
        (data, "libro.xlsm", "macros_not_allowed"),
        (
            bytes.fromhex("D0CF11E0A1B11AE1") + b"\x00" * 512,
            "libro.xlsx",
            "encrypted_or_legacy",
        ),
    ):
        with pytest.raises(XlsxError) as caught:
            read_workbook(data_, filename, Limits())
        assert caught.value.code == code
        assert not marker.exists(), code

    # con valores iguales a los límites, sí se lanza y se lee
    content = read(data, exact)
    assert marker.exists()
    assert (content.sheets, content.cells, content.notices) == (("Hoja1",), (), ())


def test_37_ca7_memory_and_time_limits(make_xlsx):
    """@37 CA7 con un tope de memoria o de tiempo muy chico, el programa real da invalid_workbook."""
    from wiki_studio.xlsx_reader import Limits

    c, r = make_xlsx.cell, make_xlsx.row
    data = make_xlsx(
        make_xlsx.sheet(
            "Hoja1",
            *(
                r(n, c(f"A{n}", f"texto {n}", t="inlineStr"), c(f"B{n}", n))
                for n in range(1, 501)
            ),
        )
    )
    assert len(read(data).cells) == 1000  # control con los topes por defecto

    assert (
        rejected_code(data, Limits(max_memory_bytes=16 * 1_048_576))
        == "invalid_workbook"
    )
    started = time.monotonic()
    assert rejected_code(data, Limits(max_seconds=0.01)) == "invalid_workbook"
    assert time.monotonic() - started < 5


# --------------------------------------------------------------------------- CA8


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_37_ca8_bad_worker_results(make_xlsx, monkeypatch, tmp_path):
    """@37 CA8 muerte, demora, salida excesiva, no JSON o forma incorrecta → invalid_workbook; código 2 → RuntimeError."""
    from wiki_studio.xlsx_reader import Limits

    data = make_xlsx(make_xlsx.sheet("Hoja1"))

    # control: un programa falso con salida válida se acepta y se le agrega file
    use_worker(
        monkeypatch,
        fake_worker(tmp_path, "valid", emit({**VALID_OUTPUT, "cells": [VALID_CELL]})),
    )
    content = read(data)
    assert [(cell.file, cell.ref, cell.value) for cell in content.cells] == [
        ("libro.xlsx", "A1", "hola")
    ]

    bad_outputs = {
        "missing_key": {"sheets": ["Hoja1"], "cells": []},
        "extra_key": {**VALID_OUTPUT, "extra": 1},
        "sheets_not_list": {**VALID_OUTPUT, "sheets": "Hoja1"},
        "value_list": {**VALID_OUTPUT, "cells": [{**VALID_CELL, "value": ["x"]}]},
        "unknown_kind": {**VALID_OUTPUT, "cells": [{**VALID_CELL, "kind": "macro"}]},
        "hidden_str": {**VALID_OUTPUT, "cells": [{**VALID_CELL, "hidden": "no"}]},
        "cell_with_file": {**VALID_OUTPUT, "cells": [{**VALID_CELL, "file": "x.xlsx"}]},
        "cell_missing_field": {
            **VALID_OUTPUT,
            "cells": [{k: v for k, v in VALID_CELL.items() if k != "hidden"}],
        },
        "sheet_list": {**VALID_OUTPUT, "cells": [{**VALID_CELL, "sheet": ["Hoja1"]}]},
        "kind_object": {**VALID_OUTPUT, "cells": [{**VALID_CELL, "kind": {"k": 1}}]},
        "notice_code_list": {
            **VALID_OUTPUT,
            "notices": [{"code": ["x"], "sheet": None, "ref": None}],
        },
        "notice_sheet_list": {
            **VALID_OUTPUT,
            "notices": [{"code": "hidden_rows", "sheet": ["Hoja1"], "ref": None}],
        },
        "unknown_notice": {
            **VALID_OUTPUT,
            "notices": [{"code": "unknown_code", "sheet": None, "ref": None}],
        },
    }
    bodies = {name: emit(output) for name, output in bad_outputs.items()}
    nan_cell = json.dumps(
        {**VALID_OUTPUT, "cells": [{**VALID_CELL, "value": 0}]}
    ).replace('"value": 0', '"value": NaN')
    bodies |= {
        "nan": f"sys.stdin.buffer.read()\nsys.stdout.write({nan_cell!r})\n",
        "deep_json": "sys.stdin.buffer.read()\nsys.stdout.write('[' * 100000)\n",
        "not_json": "sys.stdin.buffer.read()\nsys.stdout.write('hola')\n",
        "pickle": "import pickle\nsys.stdin.buffer.read()\nsys.stdout.buffer.write(pickle.dumps({}))\n",
        "exit_1": "sys.stdin.buffer.read()\nsys.exit(1)\n",
        "killed": "import signal\nos.kill(os.getpid(), signal.SIGKILL)\n",
        "valid_then_exit_3": emit(VALID_OUTPUT) + "sys.stdout.flush()\nsys.exit(3)\n",
    }
    for name, body in bodies.items():
        use_worker(monkeypatch, fake_worker(tmp_path, name, body))
        assert rejected_code(data) == "invalid_workbook", name

    # salida de más: con JSON válido rellenado y con escritura sin fin
    use_worker(
        monkeypatch,
        fake_worker(
            tmp_path,
            "padded",
            "sys.stdin.buffer.read()\n"
            f"sys.stdout.write(json.dumps({VALID_OUTPUT!r}) + ' ' * 2000)\n",
        ),
    )
    assert rejected_code(data, Limits(max_output_bytes=1000)) == "invalid_workbook"
    endless = "sys.stdin.buffer.read()\nwhile True:\n    sys.stdout.buffer.write(b' ' * 65536)\n"
    use_worker(monkeypatch, fake_worker(tmp_path, "endless", endless))
    started = time.monotonic()
    assert (
        rejected_code(data, Limits(max_output_bytes=1000, max_seconds=1.0))
        == "invalid_workbook"
    )
    assert time.monotonic() - started < 10

    # no termina a tiempo: se mata y no queda corriendo
    pid_file = tmp_path / "pid"
    sleeper = (
        "open(os.path.join(TMP, 'pid'), 'w').write(str(os.getpid()))\n"
        "sys.stdin.buffer.read()\ntime.sleep(60)\n"
    )
    use_worker(monkeypatch, fake_worker(tmp_path, "sleeper", sleeper))
    started = time.monotonic()
    assert rejected_code(data, Limits(max_seconds=0.5)) == "invalid_workbook"
    assert time.monotonic() - started < 10
    assert not alive(int(pid_file.read_text()))

    # código 2: motor no disponible, también sin leer una entrada de más de 64 KiB
    use_worker(monkeypatch, fake_worker(tmp_path, "exit_2", "sys.exit(2)\n"))
    big = make_xlsx(
        make_xlsx.sheet(
            "Hoja1",
            *(
                make_xlsx.row(
                    n, make_xlsx.cell(f"A{n}", f"{n:06d}" * 20, t="inlineStr")
                )
                for n in range(1, 801)
            ),
        ),
        compression=zipfile.ZIP_STORED,
    )
    assert 65_536 < len(big) < 1_048_576
    engine_missing(data)
    engine_missing(big)

    # no se puede lanzar el programa: falta el script o falta el intérprete
    use_worker(monkeypatch, tmp_path / "missing_worker.py")
    engine_missing(data)
    from wiki_studio import xlsx_reader

    monkeypatch.setattr(xlsx_reader.sys, "executable", str(tmp_path / "no-python"))
    engine_missing(data)


def test_37_ca8_no_environment_no_writes(make_xlsx, monkeypatch, tmp_path):
    """@37 CA8 el subproceso no ve las variables del studio y, con los topes aplicados, no escribe archivos."""
    secret_name = "WIKI_STUDIO_TEST_SECRET"
    secret_value = "valor-que-no-debe-verse"
    monkeypatch.setenv(secret_name, secret_value)
    data = make_xlsx(make_xlsx.sheet("Hoja1"))

    env_dump = (
        "open(os.path.join(TMP, 'env.json'), 'w').write(json.dumps(dict(os.environ)))\n"
        + emit(VALID_OUTPUT)
    )
    use_worker(monkeypatch, fake_worker(tmp_path, "env_dump", env_dump))
    read(data)
    seen = (tmp_path / "env.json").read_text(encoding="utf-8")
    assert secret_name not in json.loads(seen)
    assert secret_value not in seen

    writer = (
        "sys.path.insert(0, STUDIO)\n"
        "from wiki_studio.xlsx_worker import apply_limits\n"
        "apply_limits(int(float(sys.argv[1])), float(sys.argv[2]))\n"
        "try:\n"
        "    with open(os.path.join(TMP, 'written.txt'), 'w') as fh:\n"
        "        fh.write('contenido' * 1000)\n"
        "    result = 'write-ok'\n"
        "except OSError:\n"
        "    result = 'write-failed'\n"
        "sys.stdin.buffer.read()\n"
        "cell = dict(sheet='Hoja1', ref='A1', kind='text', value=result, formula=None,\n"
        "            number_format=None, merged_range=None, hidden=False)\n"
        "sys.stdout.write(json.dumps(dict(sheets=['Hoja1'], cells=[cell], notices=[])))\n"
    )
    use_worker(monkeypatch, fake_worker(tmp_path, "writer", writer))
    content = read(data)
    assert [cell.value for cell in content.cells] == ["write-failed"]
    written = tmp_path / "written.txt"
    assert not written.exists() or written.read_bytes() == b""


def test_37_ca8_other_system_refused(monkeypatch, tmp_path):
    """@37 CA8 fuera de Linux, apply_limits lanza RuntimeError y el programa real sale con código 2."""
    data = (
        Path(__file__).resolve().parent / "fixtures" / "xlsx" / "gatos_razas.xlsx"
    ).read_bytes()
    real_worker = STUDIO / "wiki_studio" / "xlsx_worker.py"

    checker = (
        "sys.path.insert(0, STUDIO)\n"
        "from wiki_studio.xlsx_worker import apply_limits\n"
        "sys.platform = 'win32'\n"
        "try:\n"
        "    apply_limits(int(float(sys.argv[1])), float(sys.argv[2]))\n"
        "    result = 'applied'\n"
        "except RuntimeError:\n"
        "    result = 'refused'\n"
        "sys.stdin.buffer.read()\n"
        "cell = dict(sheet='Hoja1', ref='A1', kind='text', value=result, formula=None,\n"
        "            number_format=None, merged_range=None, hidden=False)\n"
        "sys.stdout.write(json.dumps(dict(sheets=['Hoja1'], cells=[cell], notices=[])))\n"
    )
    use_worker(monkeypatch, fake_worker(tmp_path, "checker", checker))
    assert [cell.value for cell in read(data).cells] == ["refused"]

    def wrapper(platform: str | None) -> str:
        change = f"sys.platform = {platform!r}\n" if platform else ""
        return (
            "import runpy\n"
            f"REAL = {str(real_worker)!r}\n"
            + change
            + "sys.argv = [REAL, *sys.argv[1:]]\n"
            "runpy.run_path(REAL, run_name='__main__')\n"
        )

    use_worker(monkeypatch, fake_worker(tmp_path, "linux", wrapper(None)))
    assert len(read(data).cells) > 0  # control: el programa real, por la misma vía

    for platform in ("win32", "darwin"):
        use_worker(monkeypatch, fake_worker(tmp_path, platform, wrapper(platform)))
        engine_missing(data)
