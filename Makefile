.PHONY: test lint eval api-dev web-dev db-up db-down db-reset test-integration create-user
test: # @01 CA4 @13 CA14 @19 CA7 @36 CA7
	@if [ -d server/tests ] && ls server/tests/test_*.py >/dev/null 2>&1; then cd server && uv run pytest -q -c pyproject.toml --rootdir=. tests; else echo "sin tests todavía"; fi
	cd studio && uv run pytest -q -c pyproject.toml --rootdir=. tests
	cd client && pnpm exec vitest run
lint: # @01 CA5 @02 CA6 @19 CA7 @36 CA7
	cd server && uv run ruff check --config pyproject.toml . && uv run ruff format --check --config pyproject.toml .
	cd studio && uv run ruff check --config pyproject.toml . && uv run ruff format --check --config pyproject.toml .
	cd client && pnpm run format:check && pnpm run typecheck
eval: # @07 CA15 @19 CA7
	@test -n "$(CHAIN)" -a -n "$(SPEC)" || (echo "uso: make eval CHAIN=dev SPEC=NN" && exit 2)
	cd server && uv run python -m eval_harness --chain $(CHAIN) --spec $(SPEC)
api-dev: # @21 CA1 CA2 carga el entorno solo dentro de esta receta, vía uv --env-file
	@test -f .env || (echo "falta .env en la raíz (ver .env.example)" && exit 2)
	@out=$$(uv run --no-project --env-file .env true 2>&1); [ -z "$$out" ] || { echo "no se pudo cargar .env (revisa que los valores vayan entre comillas)"; exit 2; }
	@cd server && exec uv run --env-file ../.env --with uvicorn uvicorn main:app --port 8000
web-dev: # @21 CA3
	cd client && pnpm dev
db-up: # @22 CA2 levanta solo postgres; el entorno se carga dentro de la receta
	@test -f .env || (echo "falta .env en la raíz (ver .env.example)" && exit 2)
	@out=$$(uv run --no-project --env-file .env true 2>&1); [ -z "$$out" ] || { echo "no se pudo cargar .env (revisa que los valores vayan entre comillas)"; exit 2; }
	@exec uv run --env-file .env --no-project docker compose -f deploy/compose.yaml up -d postgres
db-down: # @22 CA2 detiene postgres sin borrar el volumen (compose necesita POSTGRES_PASSWORD también aquí)
	@test -f .env || (echo "falta .env en la raíz (ver .env.example)" && exit 2)
	@out=$$(uv run --no-project --env-file .env true 2>&1); [ -z "$$out" ] || { echo "no se pudo cargar .env (revisa que los valores vayan entre comillas)"; exit 2; }
	@exec uv run --env-file .env --no-project docker compose -f deploy/compose.yaml down
db-reset: # @22 CA2 destructivo: borra el volumen pgdata local y vuelve a correr el SQL de inicio; solo local
	@test -f .env || (echo "falta .env en la raíz (ver .env.example)" && exit 2)
	@out=$$(uv run --no-project --env-file .env true 2>&1); [ -z "$$out" ] || { echo "no se pudo cargar .env (revisa que los valores vayan entre comillas)"; exit 2; }
	@uv run --env-file .env --no-project docker compose -f deploy/compose.yaml down -v
	@exec uv run --env-file .env --no-project docker compose -f deploy/compose.yaml up -d postgres
test-integration: # @23 CA7 pytest contra Postgres local (KB_TEST_DATABASE_URL); fuera de make test
	@test -f .env || (echo "falta .env en la raíz (ver .env.example)" && exit 2)
	@out=$$(uv run --no-project --env-file .env true 2>&1); [ -z "$$out" ] || { echo "no se pudo cargar .env (revisa que los valores vayan entre comillas)"; exit 2; }
	@cd server && exec uv run --env-file ../.env pytest -q -c pyproject.toml --rootdir=. tests_integration
create-user: # @26 CA8 alta de usuarios por terminal; la contraseña la pide la CLI
	@test -f .env || (echo "falta .env en la raíz (ver .env.example)" && exit 2)
	@out=$$(uv run --no-project --env-file .env true 2>&1); [ -z "$$out" ] || { echo "no se pudo cargar .env (revisa que los valores vayan entre comillas)"; exit 2; }
	@[ -n "$(EMAIL)" ] && [ -n "$(ROLE)" ] || (echo "uso: make create-user EMAIL=<email> ROLE=admin|user" && exit 2)
	@cd server && exec uv run --env-file ../.env python -m admin_cli create-user --email "$(EMAIL)" --role "$(ROLE)"
