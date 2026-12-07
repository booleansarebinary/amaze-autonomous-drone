# Repository layout

How every mission branch and dashboard_main is organised. The clean-up that
set this up only moved, renamed and reformatted files. It did not change what
any code does.

## Branches

| Branch | What it is |
| --- | --- |
| main | Shared starting point |
| mission1_orbit_tau_ceti | Mission 1: orbit Tau Ceti |
| mission2_rocky_and_ryland_rendezvous | Mission 2: Rocky and Ryland rendezvous (hand mirror) |
| mission3_collect_the_astrophage | Mission 3: collect the astrophage |
| mission4_zip_through_the_galaxy | Mission 4: zip through the galaxy (maze) |
| mission5_dock_at_erid | Mission 5: dock at Erid |
| dashboard_main | Mission dashboard, leaderboard and Open MCT telemetry |
| old_algorithms, old_dashboard | Work from old branches, one folder per branch |

The full history of every deleted branch is kept as a tag named `archive/<branch>`.

## Folders on a mission branch

```
README.md            what the mission is, how to run it, how to test it
docs/<mission>.md    one outline doc for the mission
algorithms/          the mission's flight code
tests/               unit tests, test_<module>.py
dev_scripts/         helper scripts that are not part of a flight
old/                 earlier versions, scratch scripts, logs, old docs
pyproject.toml       Python project (uv); uv.lock and .python-version go with it
Dockerfile           container setup; docker-compose.yml and main.py go with it
.gitignore
```

Run the tests from the repository root:

```
uv run python -m unittest discover -s tests -t .
```

## Folders on dashboard_main

```
README.md
docs/dashboard.md      outline doc
mission_dashboard/     React mission dashboard (was "Mission Dashboard")
leaderboard/           leaderboard app (was amaze-leaderboard)
dashboard/             Open MCT plugins and telemetry scripts
openmct-tutorial/      Open MCT install that dashboard/index.html loads; keep it beside dashboard/
old/                   earlier versions, scratch scripts, unused third-party copies
```

## Rules

1. No logic changes. Only moves, renames, formatting, and fixing a path that a
   move would otherwise break.
2. Python is formatted with `ruff format`, line length 100. JavaScript and
   TypeScript keep their own app's formatting.
3. Unit tests live in `tests/` and are named `test_<module>.py`.
4. Not tracked: cflib cache files, `__pycache__/`, `.DS_Store`, flight logs.
   These are listed in `.gitignore`.
5. `placeholder.md` files are removed. So are folders that only held one.
6. Extraneous files go to `old/`. This covers earlier versions, test scripts
   such as `test.py` and `hop.py`, logs, older docs and AI-tool files.
7. Mission code stays in `algorithms/` unless its owner says it has been
   superseded.
8. Documentation is one outline doc per branch, filled in by hand. Older docs
   move to `old/docs/`.
9. The README is plain and short, with no emojis.
10. IDE settings (`.idea/`, `.run/`) are left as they are.
