.PHONY: validate test-all test-unit test-contracts test-render test-runtime test-documentation test-e2e build lock render refresh
validate:
	$(MAKE) test-all
	python3 scripts/check-doc-links.py
	python3 scripts/sync-common.py --check
	python3 scripts/update-gateway-crds.py --check
test-all:
	python3 -m unittest discover -s tests -v
test-unit:
	python3 -m unittest discover -s tests -p test_ci_scope.py -v
	python3 -m unittest discover -s tests -p test_platform_release.py -v
test-contracts:
	python3 -m unittest discover -s tests -p test_catalog.py -v
	python3 -m unittest discover -s tests -p test_contract.py -v
	python3 -m unittest discover -s tests -p test_render_scope.py -v
test-render:
	python3 -m unittest discover -s tests -p test_auth_render.py -v
	python3 -m unittest discover -s tests -p test_connectivity.py -v
	python3 -m unittest discover -s tests -p test_foundation_render.py -v
	python3 -m unittest discover -s tests -p test_provider_selection.py -v
test-runtime:
	python3 -m unittest discover -s tests -p test_dns_runtime.py -v
test-documentation:
	python3 -m unittest discover -s tests -p test_doc_links.py -v
	python3 -m unittest discover -s tests -p test_documentation.py -v
	python3 -m unittest discover -s tests -p test_catalog.py -v
	python3 scripts/check-doc-links.py
test-e2e:
	bash tests/e2e-kind.sh
build:
	python3 scripts/sync-common.py --check
	python3 scripts/ci-chart-tests.py --all-roots-developer
lock:
	@set -e; \
	python3 scripts/sync-common.py --check; \
	helm repo add k8s-platform-clickstack https://clickhouse.github.io/ClickStack-helm-charts --force-update >/dev/null; \
	helm repo add k8s-platform-opentelemetry https://open-telemetry.github.io/opentelemetry-helm-charts --force-update >/dev/null; \
	chart_order=$$(python3 scripts/chart-order.py); \
	for chart in $$chart_order; do \
	  path=$$(python3 scripts/chart_paths.py "$$chart"); \
	  if grep -q '^dependencies:' "$$path/Chart.yaml"; then \
	    ( cd "$$path" && helm dependency update . ); \
	  fi; \
	done
render:
	python3 tests/render.py
refresh:
	bash scripts/refresh-dependencies.sh
