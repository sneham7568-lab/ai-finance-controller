PYTHON ?= python

run:
	streamlit run app.py

test:
	$(PYTHON) -m unittest discover -s tests -v

eval:
	$(PYTHON) evaluation/run_evaluation.py

diagrams:
	$(PYTHON) scripts/make_diagrams.py

docs-check:
	$(PYTHON) scripts/check_docs.py


data:
	$(PYTHON) scripts/gen_2000.py
	$(PYTHON) scripts/gen_5k.py
	$(PYTHON) scripts/gen_hard.py

.PHONY: run test eval diagrams docs-check data
