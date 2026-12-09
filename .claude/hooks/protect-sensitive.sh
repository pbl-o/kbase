#!/usr/bin/env bash
# PreToolUse: protege secretos, logs, la aprobación humana de planes y el prefijo [@NN] de los commits.
# Exit 2 = bloquear (el mensaje de stderr llega a Claude). Entrada ilegible = se deja pasar
# (los "deny" de settings.json son la segunda barrera).
set -uo pipefail

INPUT=$(cat)
printf '%s' "$INPUT" | python3 -c '
import json, os, re, sys

try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)

tool = d.get("tool_name") or ""
ti = d.get("tool_input") or {}
path = ti.get("file_path") or ti.get("notebook_path") or ti.get("path") or ""
cmd = ti.get("command") or ""
base = os.path.basename(path)

def block(msg):
    print("BLOQUEADO: " + msg, file=sys.stderr)
    sys.exit(2)

# 1. Secretos: .env y variantes (excepto .env.example), llaves, carpeta secrets/
if path:
    if (base == ".env" or base.startswith(".env.")) and base != ".env.example":
        block(f"acceso a secretos no permitido ({path}).")
    if base.endswith((".pem", ".key")) or "/secrets/" in path or path.startswith("secrets/"):
        block(f"acceso a secretos no permitido ({path}).")

# 2. Logs de la Beta: solo los escribe la API
if tool != "Read" and re.search(r"logs/(traces|gaps)\.jsonl$", path):
    block("logs/traces.jsonl y logs/gaps.jsonl solo los escribe la API.")

# 3. Planes: "Estado: aprobado" solo lo pone una persona · @18 CA4 CA5 · @20 CA1 CA2 CA3
# Cubre specs/ y sus subcarpetas de etapa (specs/beta-2-0/) a cualquier profundidad.
# Único lugar donde vive la carpeta de planes: si se mueve, se cambia solo esta línea.
SPECS_DIR = "docs/plans/specs"
APPROVED = re.compile(r"Estado:\s*aprobado", re.I)
if re.search(r"(^|/)" + re.escape(SPECS_DIR) + r"/(?:[^/]+/)*[^/]+\.md$", path) and tool in ("Edit", "MultiEdit", "Write"):
    if tool == "Write":
        new = ti.get("content") or ""
        try:
            old = open(path, encoding="utf-8").read()
        except OSError:
            old = ""
        if APPROVED.search(new) and not APPROVED.search(old):
            block("solo una persona puede marcar un plan como aprobado.")
    else:
        edits = ti.get("edits") or [ti]
        for e in edits:
            if APPROVED.search(e.get("new_string") or "") and not APPROVED.search(e.get("old_string") or ""):
                block("solo una persona puede marcar un plan como aprobado.")

# 4. Bash: secretos, logs y prefijo de commit
if tool == "Bash" and cmd:
    # @21 CA5 apertura y cierre ampliados: comillas, <, =, ;, |, &, ), >
    if re.search(r"(^|[\s/'"'"'\"<=])\.env(\s|$|[;|&)<>'"'"'\"]|\.(?!example))", cmd):
        block("comandos sobre .env no permitidos.")
    if re.search(r"logs/(traces|gaps)\.jsonl", cmd) and re.search(r">|\brm\b|\bmv\b|truncate|sed -i|\btee\b", cmd):
        block("no se puede modificar logs/ desde la terminal.")
    if re.search(r"\bgit\s+commit\b", cmd) and re.search(r"(\s-m\b|\s--message\b|\s-[a-z]*m\b)", cmd):
        if not re.search(r"\[@\d{2,3}\]", cmd) and "--amend --no-edit" not in cmd:
            block("el mensaje de commit debe empezar con [@NN] (id de la spec).")

sys.exit(0)
'
