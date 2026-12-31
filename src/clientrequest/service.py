"""The watcher as a macOS background service (a LaunchAgent), so it runs whatever terminal Fred uses, or none, and macOS restarts it
if it stops. It is started through a tiny launcher program, ClientRequest, so macOS asks once to let "ClientRequest" record the screen
and remembers that, whichever terminal started the session and across Python upgrades.
"""
from __future__ import annotations
import os
import plistlib
import subprocess  # noqa: S404 (fixed argv: clang, codesign, launchctl)
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LABEL = "com.ffj.clientrequest"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
LAUNCHER = ROOT / ".clientrequest" / "bin" / "ClientRequest"
LOG = Path.home() / "Library" / "Logs" / "clientrequest.log"
C_SOURCE = r"""
// ClientRequest launcher: starts the watcher (the project's Python) as its child, so macOS attributes screen recording to this
// small, stable program. Forwards a stop signal to the watcher and exits with its status.
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <sys/wait.h>
#include <unistd.h>
extern char **environ;
static pid_t child = 0;
static void forward(int sig) { if (child > 0) kill(child, sig); }
int main(void) {
    char *argv[] = { PYTHON, SCRIPT, "--foreground", NULL };
    signal(SIGTERM, forward);
    signal(SIGINT, forward);
    if (chdir(ROOTDIR) != 0) { perror("chdir"); return 2; }
    if (posix_spawn(&child, PYTHON, NULL, NULL, argv, environ) != 0) { perror("posix_spawn"); return 2; }
    int status = 0;
    while (waitpid(child, &status, 0) < 0) {}
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
"""


def build_launcher(force: bool = False) -> Path:
    """Compile and sign the launcher once. Rebuilding changes its signature, and macOS would ask for the permission again."""
    if LAUNCHER.exists() and not force:
        return LAUNCHER
    LAUNCHER.parent.mkdir(parents=True, exist_ok=True)
    src = LAUNCHER.with_suffix(".c")
    src.write_text(C_SOURCE)
    q = lambda s: f'"{s}"'  # noqa: E731 (C string literals)
    defs = [f"-DPYTHON={q(ROOT / '.venv' / 'bin' / 'python')}", f"-DSCRIPT={q(ROOT / 'scripts' / 'start-watch.py')}", f"-DROOTDIR={q(ROOT)}"]
    subprocess.run(["/usr/bin/clang", "-O2", *defs, "-o", str(LAUNCHER), str(src)], check=True, capture_output=True)  # noqa: S603
    subprocess.run(["/usr/bin/codesign", "-s", "-", "-f", "-i", LABEL, str(LAUNCHER)], check=True, capture_output=True)  # noqa: S603
    return LAUNCHER


def _launchctl(*args: str) -> int:
    return subprocess.run(["/bin/launchctl", *args], check=False, capture_output=True).returncode  # noqa: S603


def start() -> None:
    """Install (or refresh) the LaunchAgent and start it. It keeps the watcher running until stop()."""
    build_launcher()
    LOG.parent.mkdir(parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_bytes(plistlib.dumps({
        "Label": LABEL, "ProgramArguments": [str(LAUNCHER)], "WorkingDirectory": str(ROOT),
        "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 10, "ProcessType": "Interactive",
        "StandardOutPath": str(LOG), "StandardErrorPath": str(LOG),
        "EnvironmentVariables": {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"},
    }))
    domain = f"gui/{os.getuid()}"
    _launchctl("bootout", f"{domain}/{LABEL}")
    if _launchctl("bootstrap", domain, str(PLIST)):
        raise RuntimeError(f"launchctl could not start {LABEL}")


def stop() -> None:
    """Stop the watcher and keep it stopped (the service is unloaded; the plist stays for next time)."""
    _launchctl("bootout", f"gui/{os.getuid()}/{LABEL}")


def loaded() -> bool:
    return _launchctl("print", f"gui/{os.getuid()}/{LABEL}") == 0
