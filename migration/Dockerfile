# syntax=docker/dockerfile:1
# lekto-migration: the migration client (Paperless-ngx to Lekto) as an image of its own, built
# and published with a release that changed `migration/` (`.github/workflows/release.yml`; else the
# previous release's image gets its tags). Build context: `migration/`.
#
#   docker build -t lekto-migration:local migration
#   docker run --rm -it -v "$PWD:/work" --env-file .env lekto-migration:local plan
#
# The plan, the state and the reports live in the working directory /work (a bind mount or a
# volume). The client runs as 1000:1000; `docker run --user` gives /work another owner.

FROM ghcr.io/astral-sh/uv:0.11.33@sha256:77280f2f771df71f90786c314fe1bbc1e023feac652969bbf139c280babf2eb7 AS uv

# --- build: the locked dependencies, then the client, into one environment -----------------------
FROM python:3.15.2-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS build

COPY --from=uv /uv /usr/local/bin/
ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/lekto-migration/venv
WORKDIR /build
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev
COPY README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

# --- runtime ---------------------------------------------------------------------------------------
FROM python:3.15.2-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e

COPY --from=build /opt/lekto-migration/venv /opt/lekto-migration/venv

# As in Lekto's image (Dockerfile, M13 3.4 and 3.10): no program runs with the rights of its owner
# (setuid, setgid), the client needs none of su, passwd, mount and the like; nothing of the client
# is writable for others (uv leaves its lock file so). CI checks both (`ci.yml`, `migration`).
RUN find / -xdev -perm /6000 -type f -exec chmod a-s {} + \
    && find /opt/lekto-migration ! -type l -perm /022 -exec chmod go-w {} +

# The version of the release, from its tag; only as a label (the client names no version).
ARG LEKTO_VERSION=0.0.0.dev0

ENV PATH="/opt/lekto-migration/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

LABEL org.opencontainers.image.title="Lekto migration" \
      org.opencontainers.image.description="Takes over a Paperless-ngx archive into Lekto through the two REST APIs" \
      org.opencontainers.image.source="https://github.com/lektohq/lekto" \
      org.opencontainers.image.licenses="GPL-3.0-only" \
      org.opencontainers.image.version="$LEKTO_VERSION"

# Owned by the user that runs, so that a named volume mounted there starts writable (a volume
# takes the owner of the image's directory the first time).
RUN install -d -o 1000 -g 1000 /work
WORKDIR /work
USER 1000:1000
ENTRYPOINT ["lekto-migration"]
CMD ["--help"]
