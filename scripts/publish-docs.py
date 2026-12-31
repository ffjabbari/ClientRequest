#!/usr/bin/env python3
"""Publish the full card set (with the Startup card) to the private Docs2 area: https://ffjconsultingllc.com/docs2/clientrequest/
(behind the website's sign-in with MFA). Settings in publish.env (git-ignored): AWS_PROFILE, DOCS_BUCKET, CLOUDFRONT_DISTRIBUTION_ID.
The website's sync-docs2.sh must exclude clientrequest/* so its --delete keeps these pages.
"""
from __future__ import annotations
import os
import subprocess  # noqa: S404 (fixed argv: the AWS CLI)
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_docs as D  # noqa: E402
PREFIX = "docs2/clientrequest"


def main() -> int:
    D.main()
    env = dict(x.split("=", 1) for x in (ROOT / "publish.env").read_text().splitlines() if "=" in x and not x.startswith("#"))
    child = {k: v for k, v in os.environ.items() if k not in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN")}
    p = ["--profile", env["AWS_PROFILE"].strip(), "--region", "us-east-1"]
    for cmd in (["aws", *p, "s3", "sync", str(D.DOCS) + "/", f"s3://{env['DOCS_BUCKET'].strip()}/{PREFIX}/", "--delete", "--exclude", ".DS_Store"],
                ["aws", *p, "cloudfront", "create-invalidation", "--distribution-id", env["CLOUDFRONT_DISTRIBUTION_ID"].strip(), "--paths", f"/{PREFIX}/*",
                 "--query", "Invalidation.Id", "--output", "text"]):
        if subprocess.run(cmd, env=child, check=False).returncode:  # noqa: S603
            print("failed:", " ".join(cmd[:4]), file=sys.stderr)
            return 1
    print(f"Published the private copy to https://ffjconsultingllc.com/\{PREFIX\}/ (allow a few minutes).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
