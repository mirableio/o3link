.PHONY: setup build dev start check format
server = uv run uvicorn backend.main:app --host 127.0.0.1 --port 8471 --no-access-log

setup:
	uv sync --locked
	cd frontend && bun install --frozen-lockfile

build:
	cd frontend && bun run build

dev:
	@set -e; O3LINK_ORIGIN=http://127.0.0.1:5173 $(server) --reload --reload-dir backend & pid=$$!; \
	trap 'kill $$pid 2>/dev/null || true' EXIT INT TERM; \
	cd frontend && bun run dev

start:
	@if test ! -f frontend/build/index.html || test -n "$$(find frontend/src frontend/vite.config.ts frontend/bun.lock -newer frontend/build/index.html -print -quit)"; then $(MAKE) build; fi
	@(sleep 1; open http://127.0.0.1:8471/mail) &
	$(server)

check:
	uv run ruff check backend
	uv run ty check backend
	cd frontend && bun run check

format:
	uv run ruff format backend migrations
	cd frontend && bun run format
