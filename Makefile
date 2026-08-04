PY := .venv/bin/python

# Every target here shares a name with a directory (sql/, data/, app/, tests/).
# Without .PHONY, make sees the directory, decides the target is up to date and
# silently does nothing -- which is exactly what `make sql` did.
.PHONY: setup pipeline pipeline-all test sql app compare all clean

all: pipeline test          ## build the database and verify it

setup:                      ## create .venv and install dev dependencies
	python3 -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r requirements-dev.txt

pipeline:                   ## build the default source (Online Retail II)
	$(PY) -m src.pipeline

pipeline-all:               ## build every registered source
	$(PY) -m src.pipeline --all

test:                       ## run the test suite
	$(PY) -m pytest tests/ -q

app:                        ## launch the Streamlit dashboard
	.venv/bin/streamlit run app/streamlit_app.py

sql:                        ## run the business questions and print the results
	$(PY) -m src.run_queries

compare:                    ## contrast every built source side by side
	$(PY) -m src.compare

clean:                      ## drop generated artefacts (keeps the raw downloads)
	rm -f data/*.duckdb
	rm -rf .pytest_cache **/__pycache__
