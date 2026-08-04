PY := .venv/bin/python

# Every target here shares a name with a directory (sql/, data/, app/, tests/).
# Without .PHONY, make sees the directory, decides the target is up to date and
# silently does nothing -- which is exactly what `make sql` did.
.PHONY: setup data pipeline test sql app all clean

all: pipeline test          ## build the database and verify it

setup:                      ## create .venv and install dependencies
	python3 -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r requirements.txt

data:                       ## download the raw dataset and cache it as parquet
	$(PY) -m src.load

pipeline:                   ## build data/retail.duckdb (implies data)
	$(PY) -m src.pipeline

test:                       ## run the test suite
	$(PY) -m pytest tests/ -q

app:                        ## launch the Streamlit dashboard
	.venv/bin/streamlit run app/streamlit_app.py

sql:                        ## run the business questions and print the results
	$(PY) -m src.run_queries

clean:                      ## drop generated artefacts (keeps the raw download)
	rm -f data/retail.duckdb
	rm -rf .pytest_cache **/__pycache__
