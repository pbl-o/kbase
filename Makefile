.PHONY: test lint eval
test:
	@if [ -d tests ] && ls tests/test_*.py >/dev/null 2>&1; then cd api && uv run pytest -q ../tests; else echo "sin tests todavía"; fi
lint:
	@echo "lint: se configura en el primer spec (ruff + prettier)"
eval:
	@test -n "$(CHAIN)" -a -n "$(SPEC)" || (echo "uso: make eval CHAIN=dev SPEC=NN" && exit 2)
	@echo "eval: se implementa en un spec (CHAIN=$(CHAIN) SPEC=$(SPEC))" && exit 2
