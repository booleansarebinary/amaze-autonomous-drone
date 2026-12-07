# Mission 1: Collect the Astrophage

The drone plans a route around known obstacles with A*, flies to each target, hovers there, and returns home.

## Run

From the repository root:

    uv sync
    uv run python dev_scripts/deck_check.py   # optional: check decks, floor and light
    uv run python main.py
    uv run python main.py --dry-run   # plan and print the route, no flight

main.py runs algorithms/astrophage_collection_script.py. Output from every mission uses the same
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

See docs/repo_layout.md. Mission notes are in docs/collect_the_astrophage.md.
