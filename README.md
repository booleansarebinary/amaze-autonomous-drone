# Mission 3: Collect the Astrophage

The drone plans a route around known obstacles with A*, flies to each target, hovers there, and returns home.

## Run

From the repository root:

    uv sync
    uv run python -m algorithms.astrophage_collection_script --dry-run   # drop --dry-run to fly

## Test

    uv run python -m unittest discover -s tests -t .

## Layout

See docs/repo_layout.md. Mission notes are in docs/collect_the_astrophage.md.
