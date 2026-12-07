# Mission Dashboard

The mission dashboard, the leaderboard, and the Open MCT telemetry view for the
AMAZE drone missions. None of them connects to the drone. Telemetry comes from
the telemetry hub, `telemetry_server.py`; for now it makes up fake data.

## Telemetry hub (telemetry_server.py)

    uv sync
    uv run python telemetry_server.py --fake

Serves ws://localhost:8765. Without `--fake` it only passes on what clients
send it, so a mission script can later send its telemetry there.

## Mission dashboard (mission_dashboard/)

    cd mission_dashboard
    pnpm install
    pnpm dev                    # http://localhost:8443

The journey shows the five missions in flight order (their initials spell
AMAZE). Erid Docking takes the players' guesses: a turn to the left (0-90
degrees) and a distance in inches. Each guess goes through the hub to the
leaderboard, so the hub has to be running.

The telemetry screen runs on built-in simulated data. Click "Dummy feed" in the
top bar to stream from the hub instead. To change the hub's address, copy
`.env.example` to `.env.local`.

## Leaderboard (leaderboard/)

    cd leaderboard
    npm install
    npm run dev                 # http://localhost:5173

Set the Erid Docking target on Mission setup (http://localhost:5173/?view=setup):
the turn to the left and the distance in inches. The board listens on the hub
for guesses from the mission dashboard and ranks each one by how far from the
target it would land, as a percentage of the target distance.

## Open MCT telemetry (dashboard/)

    cd openmct-tutorial && npm install && cd ..     # once
    uv run python -m http.server 8080               # from the repository root; keeps running

Then open http://localhost:8080/dashboard/index.html. Every value the hub sends
shows up under "Crazyflie", in a folder per group (Battery, Attitude, ...).
Values outside their limits turn yellow or red and are logged under the bell
icon; the limits are in `DETAILS` at the top of
dashboard/crazyflie-telemetry-plugin.js.

## Docker

The Docker setup gives everyone the same Python, Node and packages:

    docker compose build
    docker compose up telemetry             # hub with fake data, ws://localhost:8765
    docker compose up mission_dashboard     # http://localhost:8443
    docker compose up leaderboard           # http://localhost:5173
    docker compose run --rm dev             # Python shell

The repository is mounted into the containers, so edits show up straight away.

## Layout

See docs/repo_layout.md. Notes are in docs/dashboard.md.
