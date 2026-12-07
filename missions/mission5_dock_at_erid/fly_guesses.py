"""Fly guesses given on the command line, without asking for them.

    uv run python main.py 5 --guess TURN INCHES [--guess TURN INCHES ...]

The mission runner uses this when the dashboard starts Erid Docking with the
players' guesses. The leaderboard scores the guesses; this only flies them,
with the same dock() as docking_input.py.
"""

import argparse

from docking import dock

INCH = 0.0254  # [m]

parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
parser.add_argument(
    "--guess",
    action="append",
    nargs=2,
    type=float,
    required=True,
    metavar=("TURN", "INCHES"),
    help="turn left [deg] and forward distance [in]; repeat for each player",
)
guesses = parser.parse_args().guess
dock([turn for turn, _ in guesses], [inches * INCH for _, inches in guesses])
