SHELL := /bin/bash
VENV := .venv
PYTHON := $(VENV)/bin/python
DICTATOR := $(VENV)/bin/dictator

.PHONY: install run config stop status logs devices models doctor service-install package clean uninstall docker-build docker-run help

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-16s\033[0m %s\n", $$1, $$2}'

install: ## Full installation (uv + venv + default model + native auto-start)
	@chmod +x install.sh dictator.sh
	@./install.sh

package: ## Build standalone native bundle via PyInstaller
	@uv pip install --python $(PYTHON) -e ".[packaging]"
	@$(VENV)/bin/pyinstaller --clean --noconfirm packaging/dictator.spec
	@echo "Built native bundle in dist/Dictator"

run: ## Run manually in foreground (stops background service first)
	@systemctl --user stop dictator 2>/dev/null || true
	@$(DICTATOR) run

config: ## Open the Settings & Audio Device Manager UI
	@$(VENV)/bin/dictator-config

devices: ## List detected physical microphones
	@$(DICTATOR) devices

models: ## List available & cached speech models
	@$(DICTATOR) models

doctor: ## Run system diagnostics (display, mics, models, service)
	@$(DICTATOR) doctor

service-install: ## Install or repair systemd user service & desktop entry
	@$(DICTATOR) service install

stop: ## Stop the systemd service
	@$(DICTATOR) service stop

status: ## Show service status
	@systemctl --user status dictator --no-pager

logs: ## Follow live service logs
	@journalctl --user -u dictator -f

clean: ## Remove venv and Python caches
	@rm -rf $(VENV) __pycache__ src/dictator/__pycache__ src/dictator/ui/__pycache__
	@echo "Cleaned."

uninstall: ## Remove service, desktop entry, symlinks, and venv
	@$(DICTATOR) service uninstall 2>/dev/null || true
	@rm -f ~/.local/bin/dictator ~/.local/bin/dictator-config
	@rm -rf $(VENV) __pycache__
	@echo "Uninstalled."

docker-build: ## Build Docker image
	@docker build -t dictator .

docker-run: ## Run in Docker (requires --privileged for audio/X11)
	@docker run --rm -it \
		--privileged \
		--net=host \
		-e DISPLAY=$(DISPLAY) \
		-e PULSE_SERVER=unix:/run/user/$$(id -u)/pulse/native \
		-v /tmp/.X11-unix:/tmp/.X11-unix \
		-v $(XAUTHORITY):/root/.Xauthority:ro \
		-v /run/user/$$(id -u)/pulse:/run/user/$$(id -u)/pulse:ro \
		--device /dev/snd \
		dictator $(ARGS)
