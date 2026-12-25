# SmartWorker: rules for whoever works on this code

- **Har naye feature ke saath uska notification bhi banao, ya wajah likho ki kyu nahi.**
  The list is `KINDS` in `reminders.py`: a function for the condition and one line. What was
  decided for each table, date, sum of money and status is in `DECIDED` at the bottom of the
  same file. `tests/test_reminders.py` fails while something new has no decision.
- Home stays as the owner knows it. Notices go behind the bell or into a reminder, not onto Home.
- Every visible string goes through `_()` and has its Hindi in `i18n.py`.
- A new column goes into `SCHEMA_PATCHES` in `app.py`, empty on old rows, and nobody's figures move
  until the owner says so. Tell the owner to take a backup before it goes live.
- Secrets are environment variables, never in the repository.
- Work on the development branch. `main` is live: it deploys by itself, and only the owner says when.
- Each step is written down in `docs/CHANGE_HISTORY.md`.
