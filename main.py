"""Run this branch's mission from the repository root:

    uv run python main.py [options]

Any options are passed on to the mission script.
"""

import runpy
import sys
from pathlib import Path

MISSION = "algorithms/astrophage_collection_script.py"

script = Path(__file__).resolve().parent / MISSION
sys.path.insert(0, str(script.parent))
sys.argv[0] = str(script)
runpy.run_path(str(script), run_name="__main__")
