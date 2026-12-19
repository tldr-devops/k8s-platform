#!/usr/bin/env python3
"""Discover the newest four stable Kubernetes releases from kubernetes.io."""

import argparse
import json
import re
import sys
from html.parser import HTMLParser
from urllib.request import Request, urlopen

RELEASES_URL = "https://kubernetes.io/releases/"


class ReleaseParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.level = 0
        self.current_minor = None
        self.awaiting_latest = False
        self.releases = {}

    def handle_starttag(self, tag, attrs):
        if tag in {"h2", "h3", "h4"}:
            self.level += 1

    def handle_endtag(self, tag):
        if tag in {"h2", "h3", "h4"}:
            self.level = max(0, self.level - 1)

    def handle_data(self, data):
        text = data.strip()
        if not text:
            return
        if re.fullmatch(r"1\.\d+", text):
            self.current_minor = text
        elif self.current_minor:
            if text == "End-of-Life Releases":
                self.current_minor = None
            elif text.rstrip(":") == "Latest Release":
                self.awaiting_latest = True
            elif self.awaiting_latest:
                match = re.match(r"(1\.\d+\.\d+)\b", text)
                if match and match.group(1).startswith(self.current_minor + "."):
                    self.releases[self.current_minor] = match.group(1)
                self.awaiting_latest = False


def parse_releases(html, count=4):
    parser = ReleaseParser()
    parser.feed(html)
    versions = sorted(
        parser.releases.items(),
        key=lambda item: tuple(map(int, item[0].split("."))),
        reverse=True,
    )
    if len(versions) < count:
        raise ValueError(f"Upstream release page contains fewer than {count} stable release lines")
    return [{"minor": minor, "version": version} for minor, version in versions[:count]]


def fetch_releases():
    request = Request(RELEASES_URL, headers={"User-Agent": "k8s-platform-compatibility-check"})
    with urlopen(request, timeout=20) as response:
        if response.status != 200:
            raise RuntimeError(f"Kubernetes upstream release page returned HTTP {response.status}")
        return response.read().decode("utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", help="Parse a saved upstream HTML fixture instead of making a request")
    args = parser.parse_args()
    html = open(args.fixture, encoding="utf-8").read() if args.fixture else fetch_releases()
    try:
        print(json.dumps({"include": parse_releases(html)}, separators=(",", ":")))
    except ValueError as error:
        print(f"Kubernetes release discovery failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
