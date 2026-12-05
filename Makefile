.PHONY: test run docker-run

test:
	python -m unittest discover -s tests -v

run:
	python -m unittest discover -s tests -v && python -m src.main

docker-run:
	docker build -t yubi-bond-engine . && docker run --rm yubi-bond-engine
