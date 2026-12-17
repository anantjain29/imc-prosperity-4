# Shortcuts for common tasks. Each target is a plain python3 command; see README.md.

PYTHON ?= python3
ROUND ?= 5
ROUNDS := 3 4 5

.PHONY: help test lint backtest backtest-all

help:  ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  %-14s %s\n", $$1, $$2}'

test:  ## Run unit tests and the per-round PnL regression check
	$(PYTHON) -m unittest

lint:  ## Lint with ruff (pip install ruff)
	ruff check .

backtest:  ## Backtest one round, e.g. make backtest ROUND=4
	$(PYTHON) tools/backtester.py --trader round$(ROUND)/trader.py --dataset round$(ROUND)/datasets

backtest-all:  ## Backtest every round (daily totals only)
	@for r in $(ROUNDS); do \
		echo "== round $$r"; \
		$(PYTHON) tools/backtester.py --trader round$$r/trader.py --dataset round$$r/datasets --products off || exit 1; \
	done
