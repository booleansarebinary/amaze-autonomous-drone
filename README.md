# Mission Dashboard

The mission dashboard, the leaderboard, and the Open MCT telemetry view for the
drone missions.

## Mission dashboard (mission_dashboard/)

    cd mission_dashboard
    pnpm install
    pnpm dev

Live drone telemetry for it: see mission_dashboard/server/README.md.

The Python telemetry scripts need cflib and websockets, which `uv sync`
installs from the repository root. Run them with `uv run python <script>`.

## Leaderboard (leaderboard/)

    cd leaderboard
    npm install
    npm run dev

## Open MCT telemetry (dashboard/)

Run `npm install` in openmct-tutorial/ once; dashboard/index.html loads Open MCT
from there. Start dashboard/dataTest.py (with the drone) or
dashboard/dummyTelemetry.py (without one), then open dashboard/index.html.

## Docker

The Docker setup gives everyone the same Python, Node and packages:

    docker compose build
    docker compose up mission_dashboard     # http://localhost:8443
    docker compose up leaderboard           # http://localhost:5173
    docker compose run --rm dev             # Python shell for the telemetry scripts

The repository is mounted into the containers, so edits show up straight away.
Port 8765 (telemetry websocket) is published from the dev container, but only
scripts that listen on 0.0.0.0 (mission_dashboard/server/crazyflie_bridge.py)
can be reached through it; run the others from your computer. Talking to the
drone from a container needs the Crazyradio passed through over USB, which
only works on Linux.

## Layout

See docs/repo_layout.md. Notes are in docs/dashboard.md.
