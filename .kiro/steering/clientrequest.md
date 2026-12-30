# ClientRequest workspace

The full rules are in `~/.kiro/steering/clientrequest.md` (user-level, every workspace). In short:
- When Fred types "follow": run exactly `.venv/bin/python scripts/start-watch.py --next 840` (cwd: this repo), reply with only the
  printed line(s) (`SQL: <time> <file>: <request>`, `PROGRAM: ...`, `REACT: ...`), nothing else, and run it again until Fred writes.
- `Output/SQL.sql`, `Output/PROGRAM.py`, `Output/REACT.jsx` are the latest drafts; `Output/History/Vnnn/` holds every request in order.
- `Output/` is git-ignored (client material). Run the tests, restart the watcher, commit and push after any change to the app.
