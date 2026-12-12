.PHONY: validate build lock render refresh
validate:
	python3 -m unittest discover -s tests -v
	python3 scripts/sync-common.py --check
	python3 scripts/sync-catalog.py --check
	python3 scripts/update-gateway-crds.py --check
build:
	bash scripts/build-charts.sh build
lock:
	bash scripts/build-charts.sh update
render:
	bash tests/render.sh
refresh:
	bash scripts/refresh-dependencies.sh
