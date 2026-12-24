PORT ?= 8471
SESSION := o3link-$(shell pwd -P | cksum | cut -d ' ' -f 1)-$(PORT)
URL := http://127.0.0.1:$(PORT)

.PHONY: setup build dev start attach stop check format
server = uvicorn backend.main:app --host 127.0.0.1 --port $(PORT) --no-access-log

setup:
	uv sync --locked
	cd frontend && bun install --frozen-lockfile

build:
	cd frontend && bun run build

dev:
	@set -e; O3LINK_ORIGIN=http://127.0.0.1:5173 uv run $(server) --reload --reload-dir backend & pid=$$!; \
	trap 'kill $$pid 2>/dev/null || true' EXIT INT TERM; \
	cd frontend && bun run dev

start:
	@command -v tmux >/dev/null || { echo 'Install tmux to run o3link in the background.' >&2; exit 1; }
	@command -v uv >/dev/null || { echo 'Install uv to run o3link.' >&2; exit 1; }
	@if test ! -f frontend/build/index.html || test -n "$$(find frontend/src frontend/vite.config.ts frontend/bun.lock -newer frontend/build/index.html -print -quit)"; then $(MAKE) build; fi
	@if tmux has-session -t "=$(SESSION)" 2>/dev/null; then \
		echo "o3link is already running."; \
	else \
		tmux new-session -d -s "$(SESSION)" -c "$$(pwd -P)" \
			-e "PATH=$$PATH" -e "O3LINK_ORIGIN=$(URL)" \
			-e "O3LINK_HOME=$${O3LINK_HOME:-$$HOME/Library/Application Support/o3link}" \
			$${O3LINK_WACLI:+-e "O3LINK_WACLI=$$O3LINK_WACLI"} \
			$${O3LINK_O3CHAT:+-e "O3LINK_O3CHAT=$$O3LINK_O3CHAT"} \
			"$$(command -v uv)" run --locked $(server) || exit 1; \
		for attempt in $$(seq 1 100); do \
			tmux has-session -t "=$(SESSION)" 2>/dev/null || { \
				echo "Startup failed. Check port $(PORT) or run uv run $(server) for details." >&2; exit 1; }; \
			tmux capture-pane -p -t "=$(SESSION):" | grep -Fq 'Uvicorn running' && break; \
			sleep 0.1; \
		done; \
		echo "o3link started."; \
	fi
	@curl -fsS --max-time 2 "$(URL)/mail" >/dev/null || { echo 'o3link not ready. Check make attach.' >&2; exit 1; }
	@uv run --locked python -m backend.start_sync || echo 'WhatsApp sync unavailable. Mail is still running.' >&2
	@echo "Open $(URL)/mail"
	@if [ "$$(uname)" = Darwin ]; then open "$(URL)/mail"; fi

attach:
	@tmux has-session -t "=$(SESSION)" 2>/dev/null || { echo 'Run make start first.' >&2; exit 1; }
	@echo 'Detach with Ctrl+B, then D.'
	@if [ -n "$$TMUX" ]; then tmux switch-client -t "=$(SESSION)"; else tmux attach-session -t "=$(SESSION)"; fi

stop:
	@if tmux has-session -t "=$(SESSION)" 2>/dev/null; then \
		tmux send-keys -t "=$(SESSION):" C-c; \
		for attempt in $$(seq 1 30); do \
			tmux has-session -t "=$(SESSION)" 2>/dev/null || break; \
			sleep 0.1; \
		done; \
		tmux kill-session -t "=$(SESSION)" 2>/dev/null || true; \
		echo 'Stopped o3link.'; \
	else \
		echo 'o3link is already stopped.'; \
	fi

check:
	uv run ruff check backend
	uv run ty check backend
	cd frontend && bun run check

format:
	uv run ruff format backend migrations
	cd frontend && bun run format
