#!/usr/bin/env python3
"""Run exact-version render checks for every discovered Kubernetes release."""

import argparse
import json
import os
import re
import subprocess
import sys


def validate_releases(value):
    releases = json.loads(value)
    if not isinstance(releases, dict) or set(releases) != {"include"}:
        raise ValueError("Invalid Kubernetes releases payload")
    include = releases["include"]
    if not isinstance(include, list) or len(include) != 4:
        raise ValueError("Expected exactly four discovered Kubernetes releases")
    versions = []
    minors = []
    for release in include:
        if not isinstance(release, dict) or set(release) != {"minor", "version"}:
            raise ValueError("Invalid Kubernetes release entry")
        minor, version = release["minor"], release["version"]
        if not isinstance(minor, str) or not re.fullmatch(r"1\.\d+", minor):
            raise ValueError("Invalid Kubernetes release minor")
        if not isinstance(version, str) or not re.fullmatch(re.escape(minor) + r"\.\d+", version):
            raise ValueError("Release patch version does not match its minor")
        versions.append(tuple(map(int, version.split("."))))
        minors.append(minor)
    if len(set(minors)) != len(minors) or versions != sorted(versions, reverse=True):
        raise ValueError("Discovered Kubernetes releases must be unique and newest-minor-first")
    return include


def run_releases(releases, output_root, runner=subprocess.run):
    failures = []
    for release in releases:
        version = release["version"]
        command = [
            sys.executable, "tests/render.py", "--minor", version,
            "--output-root", output_root,
        ]
        print(f"=== Kubernetes {version} render corpus ===", flush=True)
        try:
            result = runner(command, check=False)
            if result.returncode:
                failures.append((version, f"exit status {result.returncode}"))
        except OSError as error:
            failures.append((version, str(error)))
    if failures:
        for version, reason in failures:
            print(f"FAILED Kubernetes {version}: {reason}", file=sys.stderr)
        print(f"Compatibility render failures: {len(failures)}/{len(releases)}", file=sys.stderr)
        return 1
    print(f"Compatibility render corpus passed for all {len(releases)} releases")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", required=True)
    args = parser.parse_args(argv)
    try:
        releases = validate_releases(os.environ["RELEASES"])
    except (KeyError, json.JSONDecodeError, ValueError) as error:
        parser.error(str(error))
    return run_releases(releases, args.output_root)


if __name__ == "__main__":
    raise SystemExit(main())
