.PHONY: test lint eval
test: # @01 CA4 @13 CA14 @19 CA7
	@if [ -d server/tests ] && ls server/tests/test_*.py >/dev/null 2>&1; then cd server && uv run pytest -q -c pyproject.toml --rootdir=. tests; else echo "sin tests todavía"; fi
	cd client && pnpm exec vitest run
lint: # @01 CA5 @02 CA6 @19 CA7
	cd server && uv run ruff check --config pyproject.toml . && uv run ruff format --check --config pyproject.toml .
	cd client && pnpm run format:check && pnpm run typecheck
eval: # @07 CA15 @19 CA7
	@test -n "$(CHAIN)" -a -n "$(SPEC)" || (echo "uso: make eval CHAIN=dev SPEC=NN" && exit 2)
	cd server && uv run python -m eval_harness --chain $(CHAIN) --spec $(SPEC)
