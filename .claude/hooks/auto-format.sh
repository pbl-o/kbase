#!/usr/bin/env bash
# PostToolUse: formatea el archivo editado. Nunca bloquea; avisa a Claude si el lint deja errores.
set -uo pipefail

ROOT="${CLAUDE_PROJECT_DIR:-$(pwd)}"
INPUT=$(cat)
FILE_PATH=$(printf '%s' "$INPUT" | python3 -c 'import sys,json; d=json.load(sys.stdin); print((d.get("tool_input") or {}).get("file_path",""))' 2>/dev/null || echo "")

[[ -z "$FILE_PATH" || ! -f "$FILE_PATH" ]] && exit 0

case "$FILE_PATH" in
  *.py)
    if command -v ruff >/dev/null 2>&1; then
      ruff format --quiet "$FILE_PATH" || true
      if ! OUT=$(ruff check --fix --quiet "$FILE_PATH" 2>&1); then
        echo "ruff dejó errores en $FILE_PATH:" >&2
        echo "$OUT" | head -n 20 >&2
        exit 2   # en PostToolUse, exit 2 muestra el mensaje a Claude para que lo corrija
      fi
    fi
    ;;
  *.ts|*.tsx|*.js|*.jsx|*.css|*.json)
    PRETTIER="$ROOT/client/node_modules/.bin/prettier"
    if [[ "$FILE_PATH" == *"/client/"* || "$FILE_PATH" == client/* ]] && [[ -x "$PRETTIER" ]]; then
      (cd "$ROOT/client" && "$PRETTIER" --write --log-level warn "$FILE_PATH") || true
    fi
    ;;
esac
exit 0
