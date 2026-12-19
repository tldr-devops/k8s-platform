#!/usr/bin/env python3
"""Fetch and verify only the pinned Linux/amd64 Kubernetes 1.36 envtest assets."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


LOCK = Path(__file__).with_name("assets.lock.json")
EXPECTED_VERSION = "1.36.0"
EXPECTED_URL = (
    "https://github.com/kubernetes-sigs/controller-tools/releases/download/"
    "envtest-v1.36.0/envtest-v1.36.0-linux-amd64.tar.gz"
)
EXPECTED_FILES = {"etcd", "kube-apiserver", "kubectl"}
ALLOWED_HOSTS = {
    "github.com",
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
}
MAX_ARCHIVE_BYTES = 80 * 1024 * 1024


def fail(reason: str, field: str) -> None:
    print(f"[envtest-assets] failed reason={reason} field={field}", file=sys.stderr)
    raise SystemExit(1)


class RestrictedRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        target = urlsplit(new_url)
        if (
            target.scheme != "https"
            or target.hostname not in ALLOWED_HOSTS
            or target.username
            or target.password
        ):
            raise URLError("asset redirect outside the reviewed HTTPS host set")
        return super().redirect_request(request, fp, code, message, headers, new_url)


def download(url: str, expected_digest: str, max_bytes: int, staging: Path) -> Path:
    if not re.fullmatch(r"[0-9a-f]{64}", expected_digest):
        fail("InvalidDigest", "sha256")
    if not 0 < max_bytes <= MAX_ARCHIVE_BYTES:
        fail("InvalidSizeLimit", "max_bytes")

    request = Request(url, headers={"User-Agent": "k8s-platform-envtest-assets"})
    opener = build_opener(RestrictedRedirects())
    descriptor, temporary_name = tempfile.mkstemp(prefix=".envtest-asset-", dir=staging)
    temporary = Path(temporary_name)
    digest = hashlib.sha256()
    size = 0
    try:
        with os.fdopen(descriptor, "wb") as output, opener.open(request, timeout=60) as response:
            final = urlsplit(response.geturl())
            if final.scheme != "https" or final.hostname not in ALLOWED_HOSTS:
                fail("UnexpectedRedirect", "source")
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    fail("SizeLimitExceeded", "asset")
                digest.update(chunk)
                output.write(chunk)
        if digest.hexdigest() != expected_digest:
            fail("DigestMismatch", "sha256")
        return temporary
    except (OSError, URLError, tarfile.TarError):
        temporary.unlink(missing_ok=True)
        fail("DownloadFailed", "asset")
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def extract_assets(archive_path: Path, destination: Path) -> None:
    found: set[str] = set()
    try:
        with tarfile.open(archive_path, mode="r:gz") as archive:
            for member in archive.getmembers():
                path = PurePosixPath(member.name)
                if path.is_absolute() or ".." in path.parts:
                    fail("UnsafeArchivePath", "member")
                if not member.isfile():
                    continue
                name = path.name
                if name not in EXPECTED_FILES:
                    continue
                if name in found:
                    fail("DuplicateArchiveMember", "member")
                source = archive.extractfile(member)
                if source is None:
                    fail("MissingArchiveData", "member")
                target = destination / name
                with source, target.open("xb") as output:
                    shutil.copyfileobj(source, output)
                target.chmod(0o755)
                found.add(name)
    except (OSError, tarfile.TarError):
        fail("InvalidArchive", "asset")
    if found != EXPECTED_FILES:
        fail("MissingArchiveMember", "asset")


def main() -> None:
    try:
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        fail("InvalidLock", "assets")
    if not isinstance(lock, dict) or set(lock) != {"envtest"}:
        fail("InvalidLock", "assets")

    entry = lock.get("envtest")
    if not isinstance(entry, dict):
        fail("InvalidLock", "envtest")
    if entry.get("version") != EXPECTED_VERSION or entry.get("url") != EXPECTED_URL:
        fail("UnexpectedSource", "envtest")
    files = entry.get("files")
    if not isinstance(files, list) or files != sorted(EXPECTED_FILES):
        fail("InvalidLock", "files")
    digest = entry.get("sha256")
    max_bytes = entry.get("max_bytes")
    if not isinstance(digest, str) or not isinstance(max_bytes, int):
        fail("InvalidLock", "envtest")
    parsed = urlsplit(EXPECTED_URL)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        fail("UnexpectedSource", "envtest")

    output = Path(sys.argv[1] if len(sys.argv) > 1 else "/opt/assets")
    output.mkdir(parents=True, exist_ok=True)
    destination = output / "envtest"
    destination.mkdir(exist_ok=True)
    archive = download(EXPECTED_URL, digest, max_bytes, output)
    try:
        extract_assets(archive, destination)
    finally:
        archive.unlink(missing_ok=True)
    print(
        f"[envtest-assets] version={EXPECTED_VERSION} sha256={digest} "
        "files=etcd,kube-apiserver,kubectl integrity=verified"
    )


if __name__ == "__main__":
    main()
