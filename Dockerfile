# syntax=docker/dockerfile:1

# Lekto image, one Dockerfile for development and operation so both use the same system packages.
#   base            Python and the system packages OCRmyPDF needs
#   deps            the locked dependencies in /opt/lekto/venv, no dev group
#   app             deps + the Lekto package
#   pnpm            the version of pnpm web/package.json names
#   s6              s6-overlay, unpacked (version and checksums pinned below)
#   web             the web UI (web/), built once on the build machine: static files only
#   dev             devcontainer: base + uv, Node.js, pnpm, Git
#   runtime         the production image: base + s6-overlay + app + web UI +
#                   deploy/image/rootfs (no Node.js)
# All stages build for linux/amd64 and linux/arm64, each natively on its own machine (CI uses an
# arm64 runner; building the other architecture locally runs under emulation and is slow).
#
#   docker build --target runtime -t lekto:local .
#
# The runtime image runs s6-overlay as PID 1 (see deploy/README.md): `init-lekto` and
# `init-migrations` once, then `svc-api` and `svc-worker` as LEKTO_ROLE says. The Lekto
# processes run as PUID:PGID (default 1000:1000), never as root. No secret is part of the
# image or of its build arguments: configuration is read from the environment at run time.

FROM node:26.13.1-trixie-slim@sha256:abe7e5a82b61a8ef67b315b85497c9e65173387ccf2f4a029248184b8e020be5 AS node
FROM ghcr.io/astral-sh/uv:0.11.33@sha256:77280f2f771df71f90786c314fe1bbc1e023feac652969bbf139c280babf2eb7 AS uv

# The pnpm web/package.json names (`packageManager`, Renovate raises it there), for the stages
# that install it. Only this line is copied on: a change of the dependencies alone keeps their
# layers.
FROM --platform=$BUILDPLATFORM node:26.13.1-trixie-slim@sha256:abe7e5a82b61a8ef67b315b85497c9e65173387ccf2f4a029248184b8e020be5 AS pnpm
COPY web/package.json /tmp/package.json
RUN node -p "require('/tmp/package.json').packageManager" > /pnpm-version

# --- base: Python and the system packages OCRmyPDF and WeasyPrint need ----------------------------
FROM python:3.15.2-slim-trixie@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Only for the build: keeps debconf from warning about a missing terminal.
ARG DEBIAN_FRONTEND=noninteractive

# apt gives up on a mirror that stops answering and tries again, instead of waiting without end
# (on the CI runner it waited 15 minutes for one, 06.11.2026); the stages on `base` keep this.
# The job `integration` installs the same packages but ca-certificates on the runner (`PACKAGES` in
# .github/scripts/ocr-packages.sh); .github/scripts/test_ocr_packages.py compares the two.
RUN printf 'Acquire::Retries "3";\nAcquire::http::Timeout "30";\nAcquire::https::Timeout "30";\n' \
        > /etc/apt/apt.conf.d/80-network \
    && apt-get update \
    && apt-get install --no-install-recommends -y \
        ca-certificates \
        ghostscript \
        libharfbuzz-subset0 \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        pngquant \
        qpdf \
        tesseract-ocr \
        tesseract-ocr-deu \
        tesseract-ocr-eng \
        unpaper \
    && rm -rf /var/lib/apt/lists/*

# --- deps: the locked dependencies, without the dev group and without Lekto itself --------------
# One layer that only a change of the lock file rebuilds; `app` builds on it. The environment's
# Python is the image's own (same path in `runtime`).
FROM base AS deps

COPY --from=uv /uv /usr/local/bin/
ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/lekto/venv
WORKDIR /build
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

# --- app: Lekto itself, installed (not editable) into the environment ---------------------------
FROM deps AS app

COPY backend/README.md ./
COPY backend/src ./src
RUN uv sync --frozen --no-dev --no-editable

# --- s6-overlay: process supervision, PID 1 of the runtime image --------------------------------
# Pinned version; each archive is checked against its SHA-256 (from the release's .sha256 files).
FROM scratch AS s6-noarch
ADD --checksum=sha256:5379750ed30a84bbd2e2dd74847ba6b5bd29cd0b2e3ea2ec58049b57eb2eda12 \
    https://github.com/just-containers/s6-overlay/releases/download/v3.2.3.2/s6-overlay-noarch.tar.xz \
    /s6-overlay-noarch.tar.xz

FROM scratch AS s6-amd64
ADD --checksum=sha256:e6befcc96a437a3831386ecfc51808c5d3e939dc5fe3c02ae9284599e8aa2408 \
    https://github.com/just-containers/s6-overlay/releases/download/v3.2.3.2/s6-overlay-x86_64.tar.xz \
    /s6-overlay-arch.tar.xz

FROM scratch AS s6-arm64
ADD --checksum=sha256:b17f17a82e7a515c682a91edaf2ffdabb73f891981b6c1fd712115693a2f8b4c \
    https://github.com/just-containers/s6-overlay/releases/download/v3.2.3.2/s6-overlay-aarch64.tar.xz \
    /s6-overlay-arch.tar.xz

# BuildKit sets TARGETARCH for every FROM line, without an ARG.
FROM s6-${TARGETARCH} AS s6-arch

FROM base AS s6
# Only to unpack the archives; xz-utils does not end up in the image.
ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install --no-install-recommends -y xz-utils \
    && rm -rf /var/lib/apt/lists/*
COPY --from=s6-noarch / /archives/
COPY --from=s6-arch / /archives/
RUN mkdir /s6 && for archive in /archives/*.tar.xz; do tar -C /s6 -Jxpf "$archive"; done

# --- web: the web UI, built on the build machine's platform -----------------------------------
# The result is static files, the same for every target platform: no emulation for arm64.
# Dependencies first, so that a change of the code alone keeps the install layer.
FROM --platform=$BUILDPLATFORM node:26.13.1-trixie-slim@sha256:abe7e5a82b61a8ef67b315b85497c9e65173387ccf2f4a029248184b8e020be5 AS web
COPY --from=pnpm /pnpm-version /tmp/pnpm-version
RUN npm install --global "$(cat /tmp/pnpm-version)"
WORKDIR /web
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm build

# --- dev: devcontainer ---------------------------------------------------------------------------
FROM base AS dev

RUN apt-get update \
    && apt-get install --no-install-recommends -y \
        curl \
        git \
        openssh-client \
        sudo \
    && rm -rf /var/lib/apt/lists/*

# Non-root user; passwordless sudo is needed by the devcontainer docker-outside-of-docker feature.
RUN useradd --create-home --uid 1000 --shell /bin/bash vscode \
    && echo "vscode ALL=(root) NOPASSWD:ALL" > /etc/sudoers.d/vscode \
    && chmod 0440 /etc/sudoers.d/vscode

# uv with a virtual environment of its own for each uv project of the workspace
# (.devcontainer/uv); the real binary beside it.
COPY --from=uv /uv /usr/local/lib/uv/uv
COPY --from=uv /uvx /usr/local/bin/
COPY .devcontainer/uv /usr/local/bin/uv

# Node.js LTS from the official image (same Debian release, both architectures).
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
COPY --from=pnpm /pnpm-version /tmp/pnpm-version
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && npm install --global "$(cat /tmp/pnpm-version)" \
    && rm /tmp/pnpm-version

# The virtual environment lives outside the bind-mounted workspace: a `.venv` created on the
# host (e.g. macOS) must not clash with it, and it stays fast on Docker Desktop. It sits in the
# home directory so that it follows the user if the devcontainer remaps the UID.
ENV UV_PROJECT_ENVIRONMENT=/home/vscode/.venv \
    UV_LINK_MODE=copy \
    PATH="/home/vscode/.venv/bin:$PATH"
RUN mkdir -p /home/vscode/.venv /home/vscode/.venvs /home/vscode/.cache/uv \
    && chown -R vscode:vscode /home/vscode/.venv /home/vscode/.venvs /home/vscode/.cache

USER vscode

# Mount targets for the persistent auth volumes (see "volumes" in
# .devcontainer/compose.yml). Created here as vscode so a fresh named volume inherits
# vscode ownership; otherwise Docker creates them root-owned and Claude Code /
# gh cannot write their credentials.
RUN mkdir -p /home/vscode/.claude /home/vscode/.config/gh

# Claude Code CLI for the terminal (~/.local/bin/claude); the VS Code extension brings its own
# binary, and both share the login stored in the claude-config volume. Pinned (O-12): the
# release's binary, checked against the checksum of its manifest, installs itself; Anthropic's
# installer script would fetch the newest binary first. Renovate raises the version.
# renovate: datasource=npm depName=@anthropic-ai/claude-code
ARG CLAUDE_CODE_VERSION=2.1.329
RUN set -eu; \
    case "$(uname -m)" in \
      aarch64) platform=linux-arm64 ;; \
      x86_64) platform=linux-x64 ;; \
      *) echo "no Claude Code for $(uname -m)" >&2; exit 1 ;; \
    esac; \
    release="https://downloads.claude.ai/claude-code-releases/${CLAUDE_CODE_VERSION}"; \
    checksum="$(curl -fsSL "$release/manifest.json" | python3 -c \
      'import json, sys; print(json.load(sys.stdin)["platforms"][sys.argv[1]]["checksum"])' \
      "$platform")"; \
    curl -fsSL "$release/$platform/claude" -o /tmp/claude; \
    echo "$checksum  /tmp/claude" | sha256sum -c -; \
    chmod +x /tmp/claude; \
    /tmp/claude install "${CLAUDE_CODE_VERSION}"; \
    rm /tmp/claude

ENV CLAUDE_CONFIG_DIR=/home/vscode/.claude

WORKDIR /workspaces/lekto

# --- runtime: production image ------------------------------------------------------------------
FROM base AS runtime

COPY --from=s6 /s6/ /
COPY --from=app /opt/lekto/venv /opt/lekto/venv
COPY --from=web /web/build /opt/lekto/ui
# The s6 services and scripts.
COPY deploy/image/rootfs/ /

# No program runs with the rights of its owner (setuid, setgid): the Lekto processes leave root
# through s6-applyuidgid, and none needs su, passwd, mount and the like (M13 3.4). Only
# s6-overlay-suexec keeps its bit: s6-overlay needs it in a container started with --user, and
# it runs as PID 1 only. Nothing of Lekto is writable for others (uv leaves its lock file so,
# M13 3.10). deploy/test-image.sh checks both.
RUN find / -xdev -perm /6000 -type f ! -name s6-overlay-suexec -exec chmod a-s {} + \
    && find /opt/lekto ! -type l -perm /022 -exec chmod go-w {} +

# The version of the release, from its tag (`.github/workflows/release.yml`); `lekto.__version__`
# reads it. Late in the file, so that another version only changes the last layers.
ARG LEKTO_VERSION=0.0.0.dev0

# /command holds the s6 programs (`docker exec` shells need it in PATH).
# s6-overlay: a failing init service stops the container (exit code 1, reason in the log).
# Shutdown on `docker stop`: the worker gets LEKTO_WORKER_SHUTDOWN_TIMEOUT (30 s) to finish
# its jobs, so s6 waits 40 s for the services; Compose `stop_grace_period` is 60 s. s6 sits out the
# whole S6_KILL_GRACETIME before it ends, so that stays short (1 s). Raise the first two together.
# Before the services start, `stage2-hook` writes the bundle `user` for LEKTO_ROLE to
# S6_RUNTIME_BUNDLEDIR: the service a role does not run is never started.
# The database and the objects live on the volume /data (the defaults of settings.py are
# relative paths). The API serves the web UI below /ui. PUID and PGID are not Lekto settings:
# the user of the Lekto processes.
ENV PATH="/command:/opt/lekto/venv/bin:$PATH" \
    S6_BEHAVIOUR_IF_STAGE2_FAILS=2 \
    S6_SERVICES_GRACETIME=40000 \
    S6_KILL_GRACETIME=1000 \
    S6_STAGE2_HOOK=/etc/s6-overlay/scripts/stage2-hook \
    S6_RUNTIME_BUNDLEDIR=/run/lekto/user-bundles.d \
    LEKTO_DB_SQLITE_PATH=/data/lekto.db \
    LEKTO_STORAGE_PATH=/data/objects \
    LEKTO_UI_DIR=/opt/lekto/ui \
    LEKTO_VERSION=$LEKTO_VERSION \
    PUID=1000 \
    PGID=1000

LABEL org.opencontainers.image.title="Lekto DMS" \
      org.opencontainers.image.description="Self-hosted, headless document management system" \
      org.opencontainers.image.source="https://github.com/lektohq/lekto" \
      org.opencontainers.image.licenses="GPL-3.0-only" \
      org.opencontainers.image.version="$LEKTO_VERSION"

VOLUME /data
EXPOSE 8000
HEALTHCHECK --start-period=120s --interval=30s --timeout=10s --retries=3 \
    CMD ["/usr/local/bin/lekto-healthcheck"]
ENTRYPOINT ["/init"]
