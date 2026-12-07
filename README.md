# AMAZE: missions and dashboards

The five drone missions, the mission dashboard, the leaderboard, and the Open
MCT telemetry view. Nothing in the browser connects to the drone: everything
goes through the telemetry hub, `telemetry_server.py`, and only the mission
runner starts missions (and so uses the radio).

## Run everything

    uv sync                             # once, and after pulling
    uv run python start.py              # with the drone
    uv run python start.py --fake       # no drone: fake telemetry and flights

This starts the hub, the mission runner, the dashboard, the leaderboard and
Open MCT in one terminal and prints their addresses. The first time, it tells
you which `npm install` / `pnpm install` to run. Ctrl+C stops everything; a
mission that is flying lands first.

- Stop mission on the dashboard only lands the mission; everything else keeps
  running and the next mission can start.
- Each mission connects to the drone when it starts and disconnects when it
  ends, so the drone can be switched off and on between missions. A mission
  started while the drone is off fails with a message; press Start again once
  it is on.

The sections below run each part on its own.

## Missions (missions/)

    uv run python main.py 1      # 1 Astrophage Collection ... 5 Erid Docking

Each mission's scripts are copies from its branch (mission1_collect_the_astrophage
and so on). Change flight code on the branch, then copy it here. Every mission
sends battery, attitude and position to the hub once connected
(missions/common/telemetry.py); if the hub is not running it flies anyway.

## Mission runner (mission_runner.py)

    uv run python mission_runner.py           # on the laptop with the Crazyradio
    uv run python mission_runner.py --fake    # fake flights, no drone

Start Mission on the dashboard's journey asks the runner to run that mission;
for Erid Docking it flies the round's guesses. Stop mission (bottom bar, click
twice) sends the mission Ctrl+C, so it lands the way Ctrl+C in a terminal does.
The mission's status, flight time and console lines show on the dashboard.

## Telemetry hub (telemetry_server.py)

    uv sync
    uv run python telemetry_server.py --fake

Serves ws://localhost:8765. Without `--fake` it only passes on what clients
send it (missions, the runner, the dashboard). With `--fake` it makes up
telemetry whenever no mission is sending.

## Mission dashboard (mission_dashboard/)

    cd mission_dashboard
    pnpm install
    pnpm dev                    # http://localhost:8443

The journey shows the five missions in flight order (their initials spell
AMAZE). Erid Docking takes the players' guesses: a turn to the left (0-90
degrees) and a distance in inches. Each guess goes through the hub to the
leaderboard, so the hub has to be running.

The flight screen shows what the drone sends while a mission flies: battery,
roll/pitch/yaw on the 3D drone, and height; plus the mission's status, flight
time and log. To use another hub, copy `.env.example` to `.env.local`.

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
