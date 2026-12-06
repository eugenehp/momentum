validate:
	python3 scripts/validate.py

validate-all:
	python3 scripts/validate.py --online --twin

login:
	python3 scripts/pangeai.py login

.PHONY: validate validate-all login

# static twin site -> public/, the same build Vercel runs on each GitHub push (vercel.json)
site:
	python3 twin/build_site.py --out public

.PHONY: site
