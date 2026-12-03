#!/usr/bin/env bash
# Audit of the repository with tools outside the project, run by hand (not in CI, Tobi
# 03.12.2026): the security of the GitHub workflows (zizmor, offline), known vulnerabilities in
# the locked runtime dependencies of the backend and the migration client (pip-audit) and in
# the dependencies of the web UI (pnpm audit). Needs the network; uvx fetches the tools at the
# versions below (Renovate raises them). Run it before a release, or the VS Code task
# "Lekto: Audit". Exit code 1 if a tool found something or failed.
set -uo pipefail

# renovate: datasource=pypi depName=zizmor
ZIZMOR_VERSION=1.33.1
# renovate: datasource=pypi depName=pip-audit
PIP_AUDIT_VERSION=2.10.1

root=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
status=0

step() { printf '\n== %s\n' "$*"; }
failed() {
  printf '   found something or failed: %s\n' "$*"
  status=1
}

step "GitHub workflows (zizmor $ZIZMOR_VERSION)"
uvx "zizmor@$ZIZMOR_VERSION" --offline "$root/.github/workflows" || failed "workflows"

for project in backend migration; do
  step "$project: runtime dependencies (pip-audit $PIP_AUDIT_VERSION)"
  if (cd "$root/$project" && uv export --frozen --no-dev --no-hashes --no-emit-project \
    --quiet --output-file "$work/$project.txt"); then
    uvx "pip-audit@$PIP_AUDIT_VERSION" --requirement "$work/$project.txt" --no-deps \
      --disable-pip --progress-spinner off || failed "$project"
  else
    failed "$project: uv export"
  fi
done

step "web UI: dependencies (pnpm audit)"
(cd "$root/web" && pnpm audit) || failed "web"

printf '\n'
if [ "$status" -eq 0 ]; then echo "Audit: nothing found."; else echo "Audit: see above."; fi
exit "$status"
