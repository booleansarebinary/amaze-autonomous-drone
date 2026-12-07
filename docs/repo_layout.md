# Repository layout

How every mission branch and dashboard_main is organised. The clean-up that
set this up only moved, renamed and reformatted files. It did not change what
any code does.

## Branches

| Branch | What it is |
| --- | --- |
| main | Shared starting point |
| mission1_collect_the_astrophage | Mission 1: collect the astrophage |
| mission2_rocky_and_ryland_rendezvous | Mission 2: Rocky and Ryland rendezvous (hand mirror) |
| mission3_orbit_adrian | Mission 3: orbit Adrian |
| mission4_zip_through_the_galaxy | Mission 4: zip through the galaxy (maze) |
| mission5_dock_at_erid | Mission 5: dock at Erid |
| dashboard_main | Mission dashboard, leaderboard and Open MCT telemetry |
| dev | dashboard_main plus copies of all five missions, run from the dashboard |
| old_algorithms, old_dashboard | Work from old branches, one folder per branch |

The full history of every deleted branch is kept as a tag named `archive/<branch>`.

## Folders on a mission branch

```
README.md            what the mission is, how to run it, how to test it
docs/<mission>.md    one outline doc for the mission
main.py              runs the mission: uv run python main.py
algorithms/          the mission's flight code; console.py (output format) and
                     preflight.py (radio address, crash recovery, deck and battery checks) are shared
tests/               unit tests, test_<module>.py
dev_scripts/         helper scripts that are not part of a flight; deck_check.py is shared
old/                 earlier versions, scratch scripts, logs, old docs
pyproject.toml       Python project (uv); uv.lock and .python-version go with it
Dockerfile           dev environment; docker-compose.yml and .dockerignore go with it
.gitignore
```

From the repository root:

```
uv run python main.py                               run the mission
uv run python -m unittest discover -s tests -t .    run the tests
docker compose run --rm dev                         shell in the dev environment
```

## Folders on dashboard_main

```
README.md
docs/dashboard.md      outline doc
mission_dashboard/     React mission dashboard (was "Mission Dashboard")
leaderboard/           leaderboard app (was amaze-leaderboard)
dashboard/             Open MCT page and plugin
telemetry_server.py    telemetry hub the dashboards connect to; never connects to the drone
openmct-tutorial/      Open MCT install that dashboard/index.html loads; keep it beside dashboard/
old/                   earlier versions, scratch scripts, unused third-party copies
Dockerfile             dev environment; docker-compose.yml also runs the hub and the two web apps
```

## Folders on dev

The same as dashboard_main, plus the five missions. Flight code is still
changed on the mission branches and copied here.

```
start.py               starts everything: uv run python start.py [--fake]
main.py                runs a mission: uv run python main.py <1-5>
mission_runner.py      runs the missions when the dashboard asks (through the hub)
missions/common/       console.py and preflight.py from the branches, and telemetry.py
                       (sends battery, attitude and position to the hub; started by preflight)
missions/<branch>/     the mission's scripts from algorithms/ on its branch
                       (mission5 also has fly_guesses.py: flies the dashboard's guesses)
dev_scripts/           fake_mission1.py, fake_mission5.py (no drone), deck_check.py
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
10. Each mission branch has a `main.py` that runs the mission script, so the
    run command is `uv run python main.py` on every branch. Options after it
    are passed to the mission script.
11. Mission output goes through `algorithms/console.py` (`say`, `warn`,
    `error`), so every mission prints `[  12.3s] TAG           message`. The
    file is the same on every branch.
12. Docker is for a consistent development environment: the same Python and
    packages from `uv.lock` on every computer. `Dockerfile`,
    `docker-compose.yml` and `.dockerignore` are the same on every mission
    branch. Flying from a container needs USB passthrough, which only works on
    Linux; on Mac and Windows fly from the host with uv.
13. Machine-specific IDE files are not tracked. `.idea/` is ignored except
    shared run configurations (`.idea/runConfigurations/`, `.run/`).
14. Every mission prints "Connecting to ..." and then calls
    `preflight(scf, DECKS)` from `algorithms/preflight.py` right after
    connecting. Missions 1 and 3 also call `recover_if_locked()` before
    connecting: a drone left crashed or locked by the last run is recovered,
    or rebooted over the radio. Only missions that reset the position
    estimate after connecting use it; the maze flew badly after a radio
    reboot without that reset. In the others, unplug the battery after a crash. It checks each deck the mission needs (a missing deck stops it
    before takeoff) and reads the battery (below 3.7 V it warns; it never stops
    a takeoff). The radio address is `URI` in the same file; set `CFLIB_URI`
    to fly another drone. The file is the same on every branch.
15. Every mission prints "Done." when it has landed, and "Ctrl+C -- ..." when
    stopped by Ctrl+C.
16. `dev_scripts/deck_check.py` is on every mission branch:
    `uv run python dev_scripts/deck_check.py` checks the decks, the floor and
    the light with the motors off.
