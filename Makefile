LAB = docker compose -p nimbus-lab -f compose.yaml -f compose.lab.yaml
RUN = $(LAB) run --rm --no-deps agent

.env:
	python3 tools/env.py

build: .env
	docker compose build agent

up: build
	docker compose up -d --wait

seed:
	docker compose exec -T agent python -m app.seed

down:
	docker compose down

lab: build
	$(LAB) up -d --wait domain

test: lab
	$(RUN) python -m unittest -v

eval: lab
	$(RUN) python -m app.seed
	$(RUN) python -m app.evaluate

extra: lab
	$(LAB) run --rm --no-deps -T agent python - < tools/questions.py

load: lab
	$(RUN) python -m app.seed
	$(RUN) python -m app.load

lab-down:
	$(LAB) down
