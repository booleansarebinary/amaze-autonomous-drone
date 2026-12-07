# Mission 4: Zip Through the Galaxy

The drone flies one lap of a loop maze by wall following, climbs over low obstacles, and lands where it took off.

## Run

From the repository root:

    uv sync
    uv run python dev_scripts/deck_check.py   # optional: check decks, floor and light
    uv run python main.py

main.py runs algorithms/maze_loop.py. Output from every mission uses the same
format, from algorithms/console.py.

## Test

    uv run python -m unittest discover -s tests -t .

## Docker

The Docker setup gives everyone the same Python and packages:

    docker compose build
    docker compose run --rm dev                      # shell inside the container
    docker compose run --rm dev uv run python -m unittest discover -s tests -t .

The repository is mounted into the container, so edits on your computer show
up straight away. Flying from the container needs the Crazyradio passed through
over USB, which only works on Linux (see docker-compose.yml). On Mac and
Windows, fly from your computer with uv.

## Layout

See docs/repo_layout.md. Mission notes are in docs/zip_through_the_galaxy.md.
