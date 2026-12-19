#!/usr/bin/env python3
"""Check relative Markdown links and fragments without network access."""
import pathlib
import re
import sys
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[1]
LINK = re.compile(r"(?<!!)\[[^\]]*\]\((?:<([^>]+)>|([^\s)]+))(?:\s+[^)]*)?\)")
REF = re.compile(r"^\s*\[([^]]+)\]:\s*<?([^\s>]+)", re.M)
HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$", re.M)


def slug(text):
    text = re.sub(r"`([^`]*)`", r"\1", text).lower()
    text = re.sub(r"[^\w -]", "", text)
    return re.sub(r"\s+", "-", text.strip())


def anchors(path):
    text = path.read_text(encoding="utf-8")
    result = set(re.findall(r'<a\s+[^>]*id=["\']([^"\']+)', text, re.I))
    counts = {}
    for heading in HEADING.findall(text):
        base = slug(heading)
        n = counts.get(base, 0)
        counts[base] = n + 1
        result.add(base if n == 0 else f"{base}-{n}")
    return result


def markdown_files():
    return sorted(p for p in ROOT.rglob("*.md") if ".git" not in p.parts)


def check(files=None):
    errors = []
    for source in files or markdown_files():
        text = source.read_text(encoding="utf-8")
        # Link-like syntax in code examples is not a Markdown link. Mask it
        # without changing offsets so diagnostics still point at source lines.
        visible = re.sub(r"(`+)(.*?)\1", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
        links = [(m.group(2) or m.group(3), m.start()) for m in LINK.finditer(visible)]
        links.extend((m.group(2), m.start()) for m in REF.finditer(visible))
        for raw, pos in links:
            parsed = urllib.parse.urlsplit(raw)
            target = urllib.parse.unquote(parsed.path)
            fragment = urllib.parse.unquote(parsed.fragment)
            if parsed.scheme or parsed.netloc:
                continue
            if not target:
                destination = source
            else:
                destination = (source.parent / target).resolve()
            try:
                destination.relative_to(ROOT)
            except ValueError:
                errors.append(f"{source.relative_to(ROOT)}:{text.count(chr(10), 0, pos)+1}: path escapes repository: {raw}")
                continue
            if destination.is_dir() and not fragment:
                continue
            if not destination.exists():
                errors.append(f"{source.relative_to(ROOT)}:{text.count(chr(10), 0, pos)+1}: missing file: {raw}")
            elif fragment and not valid_fragment(destination, fragment):
                errors.append(f"{source.relative_to(ROOT)}:{text.count(chr(10), 0, pos)+1}: missing anchor: {raw}")
    return errors


def valid_fragment(destination, fragment):
    if destination.is_dir():
        return False
    if destination.suffix.lower() == ".md":
        return fragment in anchors(destination)
    # GitHub-style source line links are valid for text files as well as headings.
    match = re.fullmatch(r"L(\d+)(?:-L?(\d+))?", fragment)
    if not match:
        return False
    line_count = len(destination.read_text(encoding="utf-8").splitlines())
    start = int(match.group(1))
    end = int(match.group(2) or start)
    return 1 <= start <= end <= line_count


def main():
    errors = check()
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"Documentation links passed ({len(markdown_files())} Markdown files; local only)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
