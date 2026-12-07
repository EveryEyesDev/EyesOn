# The backend image (ADR-0015): CI builds it on every pull request and
# publishes it to GitHub (ghcr.io) only after a merge to main with every
# check passed. The server pulls it from there.
#
# Two stages: in the first uv installs the dependencies, in the second only
# the result is copied. The final image contains neither uv nor build files.

FROM python:3.13-slim AS build
# uv from an image with a pinned version, released more than a week ago.
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
# Dependencies first: if the code changes but the dependencies do not, Docker
# reuses this layer and the build is faster.
# --locked: exactly the versions in uv.lock that CI tested.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY app ./app
COPY migrations ./migrations

FROM python:3.13-slim
# An unprivileged user: if someone managed to run code in the container, it
# would not be root.
RUN useradd --system --uid 10001 --no-create-home eyeson
WORKDIR /app
COPY --from=build --chown=eyeson /app /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER eyeson
EXPOSE 8000
# Database migrations first, then the server. If a migration fails the
# container does not start and the previous one stays up (see
# deploy/update.sh). In between, FIC imports cut off by the restart are
# closed (ADR-0006).
# --proxy-headers: Caddy sits in front and passes the browser's real IP.
CMD ["sh", "-c", "alembic upgrade head && python -m app.cli close-interrupted-imports && exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*' --no-server-header"]
