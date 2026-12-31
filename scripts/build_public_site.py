#!/usr/bin/env python3
"""Build the public architecture pages (cards 001 to 007, never the Startup card) into public-site/ and check them for leaks.
  python3 scripts/build_public_site.py          build and check (nothing is published if the check fails)
  python3 scripts/publish-public-site.py        build, check, then publish to https://ffjconsultingllc.com/client-request/
"""
from __future__ import annotations
import re
import shutil
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_docs as D  # noqa: E402
OUT = ROOT / "public-site"
FORBIDDEN = [  # (pattern, why it must not be public): the same rules as the website's other project pages
    (r"(?i)\binterview|\bworksheet|\brecruiter|\bjob (spec|description)|ameren|charter communications|tiger analytics", "interview or employer material"),
    (r"\b\d{12}\b", "possible AWS account id"),
    (r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}", "email address"),
    (r"(?i)ffj-docs2|docs2|us-east-1_[A-Za-z0-9]{6,}|E3545N3N8YO2FZ|arn:aws:|execute-api|amazoncognito|\.auth\.", "private infrastructure identifier"),
    (r"(?i)github\.com/ffjabbari|ffjabbari|clientrequest-mac|profile clientrequest|PPKU", "private repository or credential detail"),
    (r"127\.0\.0\.1|localhost|file://|/Users/|~/REPO_CURSOR|\.venv/", "local-only path or run instruction"),
    (r"AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}", "AWS access key"),
    (r"314[- ]?370|\+1314", "personal detail"),
]


def check(out: Path) -> list[str]:
    problems = []
    for f in sorted(out.rglob("*.html")):
        text = re.sub(r"<script[^>]*>.*?</script>", "", f.read_text(), flags=re.S)
        for pat, why in FORBIDDEN:
            for m in re.finditer(pat, text):
                problems.append(f"{f.name}: {why}: {m.group(0)!r}")
        for link in re.findall(r'href="([^"#:]+\.html)', text):
            if not link.startswith("/") and not (f.parent / link).exists():
                problems.append(f"{f.name}: broken link {link}")
    return problems


def build() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    public = [c for c in D.CARDS if c[6]]
    D.write(OUT, public, '<a class="back" href="/">← FFJ Consulting</a>', "")
    problems = check(OUT)
    for p in problems:
        print("LEAK:", p)
    print(f"public-site/: {len(public)} cards; check {'FAILED' if problems else 'passed'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(build())
