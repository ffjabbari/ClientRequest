#!/usr/bin/env python3
"""Build, check, and publish the public pages to https://ffjconsultingllc.com/client-request/ (only when Fred says so).
Settings in publish-public.env (git-ignored): AWS_PROFILE, SITE_BUCKET, CLOUDFRONT_DISTRIBUTION_ID.
The website's deploy-to-aws.sh must exclude client-request/* so its --delete keeps these pages.
"""
from __future__ import annotations
import os
import subprocess  # noqa: S404 (fixed argv: the AWS CLI)
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_public_site as P  # noqa: E402
PREFIX = "client-request"


def main() -> int:
    if P.build():
        print("Not published: fix the leaks above.", file=sys.stderr)
        return 1
    env = dict(x.split("=", 1) for x in (ROOT / "publish-public.env").read_text().splitlines() if "=" in x and not x.startswith("#"))
    child = {k: v for k, v in os.environ.items() if k not in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN")}
    p = ["--profile", env["AWS_PROFILE"].strip(), "--region", "us-east-1"]
    for cmd in (["aws", *p, "s3", "sync", str(P.OUT) + "/", f"s3://{env['SITE_BUCKET'].strip()}/{PREFIX}/", "--delete", "--exclude", ".DS_Store"],
                ["aws", *p, "cloudfront", "create-invalidation", "--distribution-id", env["CLOUDFRONT_DISTRIBUTION_ID"].strip(), "--paths", f"/{PREFIX}/*", f"/{PREFIX}",
                 "--query", "Invalidation.Id", "--output", "text"]):
        if subprocess.run(cmd, env=child, check=False).returncode:  # noqa: S603
            print("failed:", " ".join(cmd[:4]), file=sys.stderr)
            return 1
    print(f"Published to https://ffjconsultingllc.com/\{PREFIX\}/ (allow a few minutes).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
