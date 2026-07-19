.PHONY: test eval check

test:
	PYTHONPATH=src python3 -m unittest discover -s tests -v

eval:
	python3 evals/run_evals.py

check: test eval

