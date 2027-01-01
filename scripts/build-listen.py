#!/usr/bin/env python3
"""Build ClientRequest's listener (mac/listen/) into the app .clientrequest/ClientRequest Listen.app.
It is its own small background app (no Dock icon) because macOS asks for Speech Recognition per app, and the launcher
.clientrequest/bin/ClientRequest (which holds the Screen Recording permission for the watcher) has no place to declare it.
The listener needs two permissions, asked once: Speech Recognition, and Screen & System Audio Recording (for the Mac's sound).
  python3 scripts/build-listen.py            build once
  python3 scripts/build-listen.py --force    rebuild (macOS then asks for both permissions again)
Needs the Xcode command line tools (swiftc)."""
from __future__ import annotations
import shutil
import subprocess  # noqa: S404 (fixed argv: swiftc, codesign)
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "mac" / "listen"
APP = ROOT / ".clientrequest" / "ClientRequest Listen.app"
EXE = APP / "Contents" / "MacOS" / "cr-listen"


def main(argv: list[str]) -> int:
    if EXE.exists() and "--force" not in argv:
        print(f"{APP.relative_to(ROOT)} is already built (--force rebuilds it; macOS then asks for its permissions again)")
        return 0
    if APP.exists():
        shutil.rmtree(APP)
    EXE.parent.mkdir(parents=True)
    shutil.copy(SRC / "Info.plist", APP / "Contents" / "Info.plist")
    build = ["swiftc", "-O", str(SRC / "Listen.swift"), "-o", str(EXE), "-framework", "ScreenCaptureKit", "-framework", "Speech"]
    sign = ["codesign", "--force", "--sign", "-", "--identifier", "com.ffj.clientrequest.listen", str(APP)]
    for cmd in (build, sign):
        if subprocess.run(cmd, check=False).returncode:  # noqa: S603
            print("failed:", cmd[0], file=sys.stderr)
            return 1
    print(f"built {APP.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
