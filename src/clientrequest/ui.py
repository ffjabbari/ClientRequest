"""The ClientRequest UI (iteration.001): a local page (127.0.0.1, one-time token) that shows the session and programs its behavior:
the rules (create, delete, run, defaults), the mode and inputs, the pending request, a command box, recent drafts and activity.
Rules are saved in SSM; the running engine is told to reload them. Commands go to the engine like terminal commands."""
from __future__ import annotations
import json
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from clientrequest import commands, engine, rules as R
from clientrequest.watch import EVENTS, ROOT, STATE, open_in_editor

PAGE = Path(__file__).with_name("ui.html")


def _tail(path: Path, n: int) -> list[str]:
    return path.read_text().splitlines()[-n:] if path.exists() else []


class App:
    def __init__(self, cfg: dict, store: Any):
        self.cfg, self.store, self.token = cfg, store, secrets.token_urlsafe(18)

    def state(self) -> dict:
        st = json.loads(engine.STATE_FILE.read_text()) if engine.STATE_FILE.exists() else {}
        try:
            rules = self.store.load()
        except Exception:  # noqa: BLE001
            rules = st.get("rules", {})
        return {**st, "rules": rules, "defaults": R.expand(["default"], rules) if rules else [],
                "drafts": list(reversed(_tail(ROOT / self.cfg["output_dir"] / "requests.log", 30))),
                "events": list(reversed(_tail(EVENTS, 80))), "help": commands.__doc__, "kinds": list(R.KINDS), "does": list(R.DOES)}

    def put_rule(self, body: dict) -> dict:
        name = str(body.get("name", "")).strip().lower()
        r = self.store.put(name, body.get("rule") or {})
        if body.get("default") is not None:
            self.set_default(name, bool(body["default"]))
        engine.send("reload", "ui")
        return {"saved": name, "rule": r}

    def set_default(self, name: str, on: bool) -> dict:
        rules = self.store.load()
        if name not in rules:
            raise R.RuleError(f"no rule {name}")
        d = dict(rules.get("default") or {"does": "list", "items": []})
        items = [i for i in d.get("items", []) if i != name]
        if on:
            if rules[name]["does"] == "when":
                items = [i for i in items if rules.get(i, {}).get("does") != "when"]
            items.append(name)
        d["items"] = items
        self.store.put("default", d)
        engine.send("reload", "ui")
        return {"default": items}

    def delete_rule(self, name: str) -> dict:
        self.store.delete(name)
        rules = self.store.load()
        d = rules.get("default")
        if d and name in d.get("items", []):
            self.store.put("default", {**d, "items": [i for i in d["items"] if i != name]})
        engine.send("reload", "ui")
        return {"deleted": name}

    def command(self, line: str) -> dict:
        if not commands.parse(line, bare=True):
            raise R.RuleError("a command starts with . .. ... : @ or @@, or is note / doc (try . help)")
        engine.send(line, "ui")
        return {"sent": line}

    def open_file(self, rel: str) -> dict:
        p = (ROOT / rel).resolve()
        out = (ROOT / self.cfg["output_dir"]).resolve()
        if out not in p.parents or not p.is_file():
            raise R.RuleError("only drafts in Output/ can be opened")
        open_in_editor(self.cfg.get("open_with", ""), p)
        return {"opened": rel}


def handler(app: App):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet: the session terminal shows what matters
            pass

        def _send(self, code: int, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
            self.send_response(code)
            self.send_header("content-type", ctype)
            self.send_header("cache-control", "no-store")
            self.send_header("x-content-type-options", "nosniff")
            self.send_header("content-security-policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(data)

        def _ok(self) -> bool:
            if not secrets.compare_digest(self.headers.get("x-token", ""), app.token):
                self._send(403, {"error": "open the link the session printed (it carries the token)"})
                return False
            return True

        def _body(self) -> dict:
            n = int(self.headers.get("content-length", "0") or 0)
            data = json.loads(self.rfile.read(min(n, 100_000)) or b"{}") if n else {}
            return data if isinstance(data, dict) else {}

        def do_GET(self):  # noqa: N802
            if self.path in ("/", "/index.html"):
                return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if self.path == "/api/state" and self._ok():
                return self._send(200, app.state())
            if not self.path.startswith("/api/"):
                return self._send(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802
            if not self._ok():
                return
            try:
                b = self._body()
                if self.path == "/api/rules":
                    return self._send(200, app.put_rule(b))
                if self.path == "/api/default":
                    return self._send(200, app.set_default(str(b.get("name", "")), bool(b.get("on"))))
                if self.path == "/api/command":
                    return self._send(200, app.command(str(b.get("line", ""))))
                if self.path == "/api/open":
                    return self._send(200, app.open_file(str(b.get("file", ""))))
                return self._send(404, {"error": "not found"})
            except (R.RuleError, ValueError) as exc:
                return self._send(400, {"error": str(exc)})

        def do_DELETE(self):  # noqa: N802
            if not self._ok():
                return
            m = re.fullmatch(r"/api/rules/([a-z][a-z0-9-]{0,30})", self.path)
            if not m:
                return self._send(404, {"error": "not found"})
            try:
                return self._send(200, app.delete_rule(m.group(1)))
            except R.RuleError as exc:
                return self._send(400, {"error": str(exc)})
    return H


def serve(cfg: dict, store: Any, port: int | None = None) -> tuple[ThreadingHTTPServer, str]:
    """Start the UI in a background thread on 127.0.0.1. Returns the server and the link (with the token after #)."""
    app = App(cfg, store)
    srv = ThreadingHTTPServer(("127.0.0.1", port if port is not None else cfg.get("ui_port", 8790)), handler(app))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    STATE.mkdir(parents=True, exist_ok=True)
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/#token={app.token}"
