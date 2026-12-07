# Development environment: the same Python and packages on every computer.
# Usage is in README.md (docker compose run --rm dev).
FROM python:3.10-slim

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /uvx /bin/

# The virtual environment lives outside /app so mounting the repository over
# /app does not hide it.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH

WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-install-project

COPY . .
RUN uv sync --frozen

CMD ["bash"]
