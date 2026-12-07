"""Run one mission from the repository root:

    uv run python main.py 1        # Astrophage Collection
    uv run python main.py 2        # Meet Ryland
    uv run python main.py 3        # Adrian Orbit
    uv run python main.py 4        # Zigzag Galaxy Run
    uv run python main.py 5        # Erid Docking (asks for the guesses)
    uv run python main.py 5 --guess 30 40 --guess 45 36   # flies these guesses
                                                          # (turn left [deg], distance [in])

Any other options are passed on to the mission script. Each mission's scripts
are copies of its branch (missions/<branch name>/); the branches stay where
flight code is changed.
"""

import runpy
import sys
from pathlib import Path

MISSIONS = Path(__file__).resolve().parent / "missions"
SCRIPTS = {
    "1": ("mission1_collect_the_astrophage", "astrophage_collection_script.py"),
    "2": ("mission2_rocky_and_ryland_rendezvous", "hand_mirror.py"),
    "3": ("mission3_orbit_adrian", "orbit_reactive.py"),
    "4": ("mission4_zip_through_the_galaxy", "maze_loop.py"),
    "5": ("mission5_dock_at_erid", "docking_input.py"),
}

if len(sys.argv) < 2 or sys.argv[1] not in SCRIPTS:
    raise SystemExit(__doc__)
folder, script = SCRIPTS[sys.argv[1]]
if sys.argv[1] == "5" and "--guess" in sys.argv:
    script = "fly_guesses.py"
path = MISSIONS / folder / script
# The scripts import their neighbours and the shared console/preflight by name.
sys.path[:0] = [str(path.parent), str(MISSIONS / "common")]
sys.argv = [str(path), *sys.argv[2:]]
runpy.run_path(str(path), run_name="__main__")
