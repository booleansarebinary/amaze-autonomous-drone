# Mission 3: Orbit Adrian

The drone flies a circle around a fixed point, using the Flow deck position estimate.

## Run

From the repository root:

    uv sync
    uv run python dev_scripts/deck_check.py   # optional: check decks, floor and light
    uv run python main.py

main.py runs algorithms/orbit.py. Output from every mission uses the same
format, from algorithms/console.py.

## Docker

The Docker setup gives everyone the same Python and packages:

    docker compose build
    docker compose run --rm dev                      # shell inside the container

The repository is mounted into the container, so edits on your computer show
up straight away. Flying from the container needs the Crazyradio passed through
over USB, which only works on Linux (see docker-compose.yml). On Mac and
Windows, fly from your computer with uv.

## Layout

See docs/repo_layout.md. Mission notes are in docs/orbit_adrian.md.
