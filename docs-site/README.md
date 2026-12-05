# docs.lekto.dev

The documentation site: the pages of [`docs/`](../docs/), built with [Zensical](https://zensical.org)
and served by Cloudflare. The pages stay plain GitHub Markdown, so they read the same on GitHub; no
admonitions, tabs or diagrams.

| Path | Content |
| --- | --- |
| [`zensical.toml`](../zensical.toml) | The site: name, navigation, Markdown extensions, theme (Zensical wants it above `docs/`) |
| `theme/` | What changes Zensical's theme: `assets/stylesheets/lekto.css` (lekto.dev's colours, Geist, header, navigation, search field, footer), the owl (`partials/logo.html`), the footer line (`partials/copyright.html`), the fonts' preload and the browser's title "Lekto DMS" (`main.html`), fonts and favicon |
| `wrangler.jsonc` | The Cloudflare Worker `lekto-docs` (static assets only) |
| `_redirects` | The addresses of pages that moved; `docs.yml` copies it into the site, a test checks that every target is a page |
| [`web/openapi.json`](../web/openapi.json) | The release's REST API; `docs.yml` copies it to `/openapi.json` |
| [`docs_headers.py`](../.github/scripts/docs_headers.py) | Writes `site/_headers`: the Content Security Policy, a year's cache for the fonts and the hashed assets; fails on anything from another host |
| [`docs.yml`](../.github/workflows/docs.yml) | Builds the latest release and deploys it |

## Preview

In the repository root (Zensical is in the backend's dev group):

```sh
uv run --project backend zensical serve -a localhost:8001   # rebuilds on changes; 8000 is the API's
uv run --project backend zensical build --strict            # into site/, fails on dead links
python3 .github/scripts/docs_headers.py site                # site/_headers, as the deploy writes it
cp docs-site/_redirects web/openapi.json site/              # as the deploy does
```

A link from `docs/` to a file outside it is a dead link for Zensical; such links point at GitHub.

## What it shows

The latest release: `docs.yml` runs when a release is published and checks out the newest release
that is not a prerelease (as lekto.dev shows it). Changes on `main`, the theme's too, go live with
the next release. A manual run (Actions → Docs → Run workflow) deploys the latest release again,
or the given tag or `main` (nothing else, so no other branch runs with the Cloudflare token).

## Rules

- **Nothing from other hosts but the GitHub API.** `font = false` keeps Google Fonts out, Geist
  comes from `theme/assets/fonts` (OFL, `Geist-OFL.txt`) and is preloaded, so the text does not
  switch fonts after the first paint. The repository beside the search (`repo_url`) shows its
  release, stars and forks: the visitor's browser asks `api.github.com` for them (Tobi's choice).
  The CSP allows the site itself, that host for requests only, and the inline scripts Zensical
  writes by their hash; inline styles are allowed, as on lekto.dev.
- **Cache.** The fonts and the theme's hashed scripts and stylesheets are kept for a year; a
  changed font needs a new file name. `lekto.css` has no hash and is checked on every load.
- **No analytics.**
- The look follows lekto.dev (`assets/css/main.css` of `lektohq/lekto.dev`): colours, Geist, the
  header (owl and "lekto", 64px; `site_name` is "lekto", and scrolled past a page's heading the
  header shows the page's title instead), grey navigation, its buttons for the search field, its footer.
  The column is 100px wider than lekto.dev's, for the configuration's tables. Light and dark by the
  system, with the theme's toggle.

## One-time setup

1. The environment `docs` (Settings → Environments): deployment branches and tags "Selected
   branches and tags" with the branch `main` and the tags `v*`; its secrets
   `CLOUDFLARE_API_TOKEN` (template "Edit Cloudflare Workers") and `CLOUDFLARE_ACCOUNT_ID`, not
   as repository secrets (those reach every workflow).
2. The first deploy: the first release that has `zensical.toml`, or a manual run with the ref
   `main` before it (older releases cannot be built).
3. After the first deploy: Cloudflare dashboard → Workers & Pages → `lekto-docs` → Settings →
   Domains & Routes → add the custom domain `docs.lekto.dev`.
