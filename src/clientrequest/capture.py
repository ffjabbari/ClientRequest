"""Snapshots of the meeting window only (never the whole screen), and its text read on the Mac with Apple's Vision framework.
macOS asks once for Screen Recording permission for the app that runs this (Terminal, iTerm or VS Code)."""
from __future__ import annotations
import subprocess  # noqa: S404 (fixed argv: /usr/sbin/screencapture)
from pathlib import Path


FLOATING = {"Live Captions", "LiveCaptions"}  # apps whose window floats above the others (kCGWindowLayer is not 0)


def windows() -> list[dict]:
    """Windows on screen: id, app, title, size. Titles are empty until Screen Recording is allowed."""
    import Quartz
    opts = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    out = []
    for w in Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []:
        if w.get("kCGWindowLayer", 1) != 0 and str(w.get("kCGWindowOwnerName", "")) not in FLOATING:
            continue  # menus, the Dock and overlays; macOS Live Captions floats above every window and is kept
        b = w.get("kCGWindowBounds", {})
        out.append({"id": int(w["kCGWindowNumber"]), "app": str(w.get("kCGWindowOwnerName", "")), "title": str(w.get("kCGWindowName", "") or ""),
                    "area": int(b.get("Width", 0)) * int(b.get("Height", 0))})
    return out


def pick(wins: list[dict], rules: list[dict], min_area: int = 200_000) -> dict | None:
    """The largest window that matches a rule (app name, and a word in the title if the rule has one), in rule order.
    A rule with app "*" matches any app by its title (macOS Live Captions' window is found that way); "not_apps" leaves some out (System Settings has a Live Captions page)."""
    for r in rules:
        hits = [w for w in wins if (r["app"] == "*" or w["app"] == r["app"]) and w["app"] not in r.get("not_apps", ()) and (not r.get("title") or r["title"].lower() in w["title"].lower())
                and w["area"] > min_area]
        if hits:
            return max(hits, key=lambda w: w["area"])
    return None


def snapshot(window_id: int, path: Path) -> bool:
    """A silent screenshot of one window (-x no sound, -o no shadow, -l that window)."""
    r = subprocess.run(["/usr/sbin/screencapture", "-x", "-o", "-l", str(window_id), str(path)], capture_output=True, check=False)  # noqa: S603
    return r.returncode == 0 and path.exists() and path.stat().st_size > 1000


def read_text(path: Path) -> str:
    """The text in an image, top to bottom, recognized on this Mac (nothing is sent anywhere)."""
    import Vision
    from Foundation import NSURL
    handler = Vision.VNImageRequestHandler.alloc().initWithURL_options_(NSURL.fileURLWithPath_(str(path)), None)
    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    req.setUsesLanguageCorrection_(True)
    ok, _err = handler.performRequests_error_([req], None)
    if not ok:
        return ""
    lines = []
    for obs in req.results() or []:
        cand = obs.topCandidates_(1)
        if cand:
            box = obs.boundingBox()
            lines.append((-round(box.origin.y, 2), box.origin.x, str(cand[0].string())))
    return "\n".join(t for _, _, t in sorted(lines))


SETTINGS_PANE = "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"


def allowed() -> bool:
    """True if macOS lets this program read other apps' windows (Screen & System Audio Recording)."""
    import Quartz
    return bool(Quartz.CGPreflightScreenCaptureAccess())


def ask_permission() -> None:
    """Show macOS's own prompt (it adds this program to the Screen Recording list) and open that Settings page."""
    import Quartz
    Quartz.CGRequestScreenCaptureAccess()
    subprocess.run(["/usr/bin/open", SETTINGS_PANE], check=False, capture_output=True)  # noqa: S603
