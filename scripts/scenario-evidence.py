#!/usr/bin/env python3
"""Run the existing public application render checks and emit JSON evidence."""
import argparse
import datetime
import json
import pathlib
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.test_documentation import DocumentationContracts

# These are existing executable public application checks, not a second scenario registry.
CHECKS = (
    "test_public_chart_values_examples_validate_and_render",
    "test_external_otlp_example_is_optional_and_backend_neutral",
    "test_scheduled_job_example_renders_schedule_and_job_pod_settings",
    "test_portable_application_renders_shared_base_with_environment_refs",
    "test_opt_in_tenant_and_internal_application_compose_offline",
    "test_existing_private_route_targets_rendered_application_service",
)

# Trace each executable contract to the closest existing user scenario; the
# report does not claim that the full scenario's acceptance outcome was tested.
SCENARIOS = {
    "test_public_chart_values_examples_validate_and_render": "US-001",
    "test_external_otlp_example_is_optional_and_backend_neutral": "US-082",
    "test_scheduled_job_example_renders_schedule_and_job_pod_settings": "US-015",
    "test_portable_application_renders_shared_base_with_environment_refs": "US-010",
    "test_opt_in_tenant_and_internal_application_compose_offline": "US-048",
    "test_existing_private_route_targets_rendered_application_service": "US-011",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=pathlib.Path, help="write report to this path (default: stdout)")
    args = parser.parse_args()
    suite = unittest.TestSuite(DocumentationContracts(name) for name in CHECKS)
    class RecordingResult(unittest.TestResult):
        successes = []

        def addSuccess(self, test):
            self.successes.append(test)
            super().addSuccess(test)

    result = RecordingResult()
    suite.run(result)
    for test, traceback in (*result.failures, *result.errors):
        print(f"FAIL: {test.id()}\n{traceback}", file=sys.stderr)
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                             text=True, capture_output=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        sha = None
    outcomes = {test.id().rsplit(".", 1)[-1]: "passed" for test in result.successes}
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT,
                           text=True, capture_output=True)
    worktree_state = "unknown" if dirty.returncode else ("dirty" if dirty.stdout else "clean")
    report = {
        "schema_version": 1,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "git_sha": sha,
        "git_sha_scope": "HEAD commit only; does not identify uncommitted worktree contents",
        "worktree_state": worktree_state,
        "verification_level": "offline-render",
        "environment": "local repository; helm template; no cluster",
        "results": [{
            "check": name,
            "requirement_id": None,
            "scenario_id": SCENARIOS[name],
            "scenario_scope": "related existing scenario; this check verifies only the stated offline contract",
            "chart": "applications",
            "chart_version": None,
            "kubernetes_version": None,
            "verification_level": "offline-render",
            "result": outcomes.get(name, "failed" if result.failures or result.errors else "not_run"),
            "evidence": "tests/test_documentation.py::" + name,
            "known_limitations": ["Helm schema validation/render only; no API, runtime, integration, or readiness evidence."],
        } for name in CHECKS],
    }
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0 if not result.failures and not result.errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
