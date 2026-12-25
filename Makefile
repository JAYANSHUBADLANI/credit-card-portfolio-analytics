PYTHON ?= .venv/bin/python
# PySpark 3.5 needs Java 17. Override JAVA_HOME if yours lives elsewhere.
JAVA_HOME ?= /opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home
export JAVA_HOME

.PHONY: setup all panel kpis model sizing figures test clean

setup:
	python3.12 -m venv .venv
	$(PYTHON) -m pip install -e ".[dev]"

all: panel kpis model sizing figures

panel kpis model sizing figures:
	$(PYTHON) -m card_portfolio.cli $@

test:
	$(PYTHON) -m pytest -q

clean:
	rm -rf data/silver data/gold
