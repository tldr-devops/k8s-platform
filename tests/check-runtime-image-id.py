#!/usr/bin/env python3
"""Compare a reported Pod imageID with a caller-supplied runtime digest."""

import re
import sys


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: check-runtime-image-id.py IMAGE_ID EXPECTED_RUNTIME_DIGEST", file=sys.stderr)
        return 2
    image_id, expected = sys.argv[1:]
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", expected):
        print("expected runtime digest must be sha256 followed by 64 lowercase hex characters", file=sys.stderr)
        return 2
    reported = re.findall(r"sha256:[0-9a-f]{64}", image_id)
    if not reported:
        print("Pod imageID has no valid sha256 digest", file=sys.stderr)
        return 1
    if expected not in reported:
        print("Pod imageID digest differs from expected runtime digest", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
