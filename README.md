# ClientRequest

While Fred is in a Google Meet, Zoom or Teams call, ClientRequest watches the meeting window, reads a request the client shows on screen
(write a SQL query, a program, or a React UI), and writes a first draft into `Output/` for Fred to open in VS Code and show the client.

```
Output/SQL.sql  Output/PROGRAM.py  Output/REACT.jsx     the latest answer of each kind
Output/History/V001/SQL.sql, V002/REACT.jsx, ...        every request, numbered in order (only the file that was asked for)
```
Each file starts with the request as read, the assumptions made and questions for the client, then the draft. Drafts are not compiled
or tested (phase 1). `Output/` stays on this Mac (git-ignored): it holds the client's material.

## Run it
```
python3 scripts/clientrequest.py                        # A CLIENT SESSION: checks, keeps watching, opens the UI, one line per event;
                                                        # type commands here: . sql  . use PostgreSQL  ..  @ notes  @@  . help
python3 scripts/clientrequest.py ui                     # only the ClientRequest UI (rules, commands, drafts)
python3.12 scripts/setup.py --test                      # virtual environment, dependencies, tests
cd terraform/clientrequest && terraform init -backend-config=backend.s3.tfbackend && terraform apply && cd ../..   # once (work2)
python3 scripts/create-key.py                           # once: the Bedrock-only key, saved as AWS profile clientrequest
.venv/bin/python scripts/start-watch.py --check         # can it see the meeting window, read text, call Bedrock?
.venv/bin/python scripts/start-watch.py --follow        # start watching and show each request as it is drafted (in Kiro's terminal)
.venv/bin/python scripts/start-watch.py                 # start watching (background); --stop, --status, --foreground
.venv/bin/python scripts/start-watch.py --once shot.png # draft from one screenshot, without a meeting
```
Run Terraform with `env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY`. Start a session from any terminal (`python3 scripts/session.py` works:
the scripts switch to the project's Python). The watcher runs as a macOS background service through a small launcher,
`.clientrequest/bin/ClientRequest`, so macOS asks once ever to let "ClientRequest" record the screen (the session opens that prompt and
the Settings page, and carries on by itself once you turn it on). Don't delete that launcher: a rebuilt one has to be allowed again.
Every draft also adds one line to `Output/requests.log` (`SQL: <time> <file>: <request>`); `--follow` shows it live, and each new draft opens in Kiro (`open_with` in `config.json`).
Log: `~/Library/Logs/clientrequest.log`. Start over: delete `Output/History`, the three files in `Output/`, and `.clientrequest/`.

## How it works
- Every 3 seconds a silent screenshot of the meeting window only (Meet, Zoom or Teams; `config.json`), never the whole screen.
- Its text is read on the Mac (Apple Vision). Nothing leaves the Mac until the text has held still for two snapshots, changed since the
  last one acted on, and contains a verb and a kind word (SQL, program, React...).
- Then a fast model checks whether it is really a request and of which kind; a stronger model reads the screenshot and writes the draft.
  The same request is never drafted twice (remembered in `.clientrequest/`, also across restarts).
- Models (Bedrock, work2): Amazon Nova Pro (draft) and Nova Lite (check) now; Claude Sonnet and Haiku after the Anthropic use-case form is
  submitted in the Bedrock console (change `config.json`). About 1 to 3 cents per draft; nothing bills while idle.
- AWS: one IAM user, `clientrequest-mac`, that may only call the Claude and Nova models (`terraform/clientrequest`).

## iteration.001
Inputs: the meeting window, DailyNotes and Google Docs / Word windows on screen, and DailyNotes notes labeled ClientRequest.
Commands (`.` `..` `@` `@@`) run rules kept in SSM (`/clientrequest/rules/`); manual by default (a request waits as PENDING until `.`).
The ClientRequest UI shows and programs the rules. Details: `Docs/009-iterations.html`.

## Status
- Phase 1 (built and tested): watching, detection, drafts, Output and History. 10 unit tests; live drafts of all three kinds from screenshots.
- Phase 2 (designed, not built): commands to generate, build, test, demo and document; a public page showing the idea.

Listening (iteration.004): `scripts/setup.py` builds the listener app (`scripts/build-listen.py`); allow Speech Recognition and turn on
ClientRequest Listen in Screen & System Audio Recording once. Sessions then print `HEARD:` lines and write `Output/TRANSCRIPT.txt` (card 012).

Docs: open `Docs/index.html` (cards 001 to 007 the design, 008 how to run a session); rebuild with `python3 scripts/build_docs.py`.
Public pages: https://ffjconsultingllc.com/client-request/ (`scripts/publish-public-site.py`, leak-checked). Private copy with the
Startup card: Docs2 card 060 (`scripts/publish-docs.py`).
