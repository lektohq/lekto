# docs.lekto.dev

The documentation site: the pages of [`docs/`](../docs/), built with [Zensical](https://zensical.org)
and served by Cloudflare. The pages stay plain GitHub Markdown, so they read the same on GitHub; no
admonitions, tabs or diagrams.

| Path | Content |
| --- | --- |
| [`zensical.toml`](../zensical.toml) | The site: name, navigation, Markdown extensions, theme (Zensical wants it above `docs/`) |
| `theme/` | What changes Zensical's theme: `assets/stylesheets/lekto.css` (lekto.dev's colours, Geist), the owl (`partials/logo.html`), the footer (`partials/copyright.html`), fonts and favicon |
| `wrangler.jsonc` | The Cloudflare Worker `lekto-docs` (static assets only) |
| [`docs_headers.py`](../.github/scripts/docs_headers.py) | Writes `site/_headers` with the Content Security Policy; fails on anything from another host |
| [`docs.yml`](../.github/workflows/docs.yml) | Builds the latest release and deploys it |

## Preview

In the repository root (Zensical is in the backend's dev group):

```sh
uv run --project backend zensical serve -a localhost:8001   # rebuilds on changes; 8000 is the API's
uv run --project backend zensical build --strict            # into site/, fails on dead links
python3 .github/scripts/docs_headers.py site                # site/_headers, as the deploy writes it
```

A link from `docs/` to a file outside it is a dead link for Zensical; such links point at GitHub.

## What it shows

The latest release: `docs.yml` runs when a release is published and checks out the newest release
that is not a prerelease (as lekto.dev shows it). Changes on `main`, the theme's too, go live with
the next release. A manual run (Actions → Docs → Run workflow) deploys the latest release again,
or the given tag or `main` (nothing else, so no other branch runs with the Cloudflare token).

## Rules

- **Nothing from other hosts.** `font = false` keeps Google Fonts out, Geist comes from
  `theme/assets/fonts` (OFL, `Geist-OFL.txt`). No `repo_url`: the theme would ask the GitHub API
  for the stars in the visitor's browser. The CSP allows only the site itself, and the inline
  scripts Zensical writes by their hash; inline styles are allowed, as on lekto.dev.
- **No analytics.**
- The colours follow lekto.dev (`assets/css/main.css` of `lektohq/lekto.dev`), light and dark by
  the system, with the theme's toggle.

## One-time setup

1. Secrets in this repository: `CLOUDFLARE_API_TOKEN` (template "Edit Cloudflare Workers") and
   `CLOUDFLARE_ACCOUNT_ID`.
2. The first deploy: the first release that has `zensical.toml`, or a manual run with the ref
   `main` before it (older releases cannot be built).
3. After the first deploy: Cloudflare dashboard → Workers & Pages → `lekto-docs` → Settings →
   Domains & Routes → add the custom domain `docs.lekto.dev`.
