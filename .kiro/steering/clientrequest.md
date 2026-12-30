# ClientRequest workspace

The full rules are in `~/.kiro/steering/clientrequest.md` (user-level, every workspace). In short:
- A client session is started by Fred in a terminal: `.venv/bin/python scripts/session.py` (checks, keeps the watcher alive, one line per
  request or problem, Mac notifications for problems).
- When Fred types "ClientRequest session" or "follow" in a chat: loop on exactly `.venv/bin/python scripts/start-watch.py --next 840`
  (cwd: this repo) and reply with only the printed lines. Never ask questions or wait for Fred during a session.
- `Output/SQL.sql`, `Output/PROGRAM.py`, `Output/REACT.jsx` are the latest drafts; `Output/History/Vnnn/` holds every request in order.
- `Output/` is git-ignored (client material). Run the tests, restart the watcher, commit and push after any change to the app.
