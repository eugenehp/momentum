validate:
	python3 scripts/validate.py

validate-all:
	python3 scripts/validate.py --online --twin

login:
	python3 scripts/pangeai.py login

.PHONY: validate validate-all login
