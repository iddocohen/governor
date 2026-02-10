.PHONY: govern fmt lint test

BASE ?=
HEAD ?=
TASK ?= tasks/SELF-GOVERN.md

_govern_flags := --task $(TASK)
ifneq ($(BASE),)
_govern_flags += --base-sha $(BASE)
endif
ifneq ($(HEAD),)
_govern_flags += --head-sha $(HEAD)
endif

# Run the Governor against the repo
govern:
	python -m governor $(_govern_flags)

fmt:
	black .

lint:
	ruff .

test:
	pytest
