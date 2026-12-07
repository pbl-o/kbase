# Propuesta: deny de trazas en `.claude/settings.json` (@19 CA13)

## Cambio exacto
En `.claude/settings.json`, dentro de `permissions.deny`, reemplazar la línea:

```
      "Read(./logs/traces.jsonl)",
```

por:

```
      "Read(./server/logs/traces.jsonl)",
```

No cambia nada más del archivo.

## Motivo
- @19 mueve `logs/` a `server/logs/`. La regla vieja apunta a una ruta que deja de existir, así que la lectura de `server/logs/traces.jsonl` quedaría sin el `deny` de `settings.json` (regla 6 de `CLAUDE.md`).
- El hook `protect-sensitive.sh` ya protege la escritura en la ruta nueva, porque su patrón `logs/(traces|gaps)\.jsonl$` no depende de la carpeta padre (@19 CA10). La lectura, en cambio, solo la cubre este `deny`.
- Claude Code no edita los permisos de seguridad (decisión D-d): el cambio lo aplica una persona.

## Pasos manuales
1. Abrir `.claude/settings.json` y aplicar el reemplazo de arriba.
2. Verificar que el JSON sigue siendo válido: `python3 -m json.tool .claude/settings.json > /dev/null`.
3. Correr `make test`: `test_19_ca13_settings_deny_points_to_server_logs` pasa a verde.
4. Avisar a Claude Code para que haga el commit `[@19]`, que incluye este cambio de `settings.json`.

Hasta que se aplique, ese test queda en rojo a propósito y el commit `[@19]` no se hace.
