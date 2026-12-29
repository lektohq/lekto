# Reverse proxy

Put a TLS proxy in front of Lekto before anyone but you uses it. Behind HTTPS the session cookie
is `Secure`, and the web UI installs as an app.

## Ready extensions

[`docker/`](https://github.com/lektohq/lekto/tree/main/docker) has three, each with a
certificate and HTTP/2:

| File | Certificate |
| --- | --- |
| `compose.caddy.yml` | from Let's Encrypt, by itself |
| `compose.traefik.yml` | from Let's Encrypt, through labels |
| `compose.nginx.yml` | one you bring |

Set `DOMAIN` in `.env` to the name Lekto is reached under; its DNS entry points to the machine.

```sh
docker compose -f compose.yml -f compose.caddy.yml up -d
```

Each extension closes Lekto's own port, so that only the proxy reaches it, and trusts the proxy
in front (`LEKTO_API_FORWARDED_ALLOW_IPS=*`): all three replace what clients send in
`X-Forwarded-For`. Each sets `LEKTO_PUBLIC_URL` to `https://DOMAIN` for the service `lekto`; the
worker of `compose.postgres.yml` is out of an extension's reach and takes it from `.env`.

## A proxy of your own

- Remove `LEKTO_SESSION_COOKIE_SECURE=false` (the default `true` makes the session cookie `Secure`).
- Name the proxy in `LEKTO_API_FORWARDED_ALLOW_IPS`: its addresses, comma-separated, or `*` only if
  the proxy sets `X-Forwarded-For` itself and replaces what clients send. Lekto counts failed
  sign-ins per client address from that header, and refuses to start with secure cookies and
  without it.
- Set `LEKTO_PUBLIC_URL` (for the API and the worker) to the address browsers use. Single sign-on
  needs it, as do a rule that asks a webhook and a webhook that serves a model call; without it,
  webhook templates have no link.
- Serve Lekto over HTTP/2. Over HTTP/1.1 a browser opens at most six connections to a host, and
  every open tab of Lekto holds one for its events (a hidden tab lets go of it after a few
  seconds).
- Do not buffer or cut short two paths: `/api/v1/events` (server-sent events, minutes to hours)
  and `/api/v1/mcp` (the MCP server).
- Let uploads through: the body limit allows `LEKTO_API_MAX_UPLOAD_SIZE`, and the time to read a
  request allows the slowest upload. Traefik v3 stops reading a request after 60 seconds, the body
  included (`respondingTimeouts.readTimeout`); `compose.traefik.yml` sets 15 minutes, which takes
  100 MiB from 1 Mbit/s on.
- Do not cache `/api/`: its answers are personal. Lekto sets the cache headers of the web UI
  itself (a year for the hashed files below `/ui/_app/immutable/`, everything else revalidated),
  and compresses its answers, so the proxy need not.
- While Lekto restarts, let the proxy answer with a 5xx: the web UI then keeps the person signed
  in and asks again until Lekto is back. A 404 it cannot tell from a page that does not exist.
  Traefik drops the router of a container that is not healthy and answers 404;
  `providers.docker.allowEmptyServices=true` keeps it (`compose.traefik.yml` sets it).

For nginx:

```nginx
client_max_body_size 100m;                 # LEKTO_API_MAX_UPLOAD_SIZE
location / {
    proxy_pass http://lekto:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
}
location ~ ^/api/v1/(events|mcp) {
    proxy_pass http://lekto:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;
    proxy_read_timeout 1h;
}
```

with `http2 on;` beside `listen 443 ssl;`.

## The web UI as an app

The web UI is at `/ui/` (`/` leads there). Behind HTTPS the browser offers to install it ("Install"
or "Add to Home Screen"); its service worker keeps the files of the web UI for a start without a
connection, never an answer of the API. After an [update](../run/updating.md) of Lekto, a page that
is open says **New version ready.** when the person comes back to it, or within half an hour;
**Reload** loads the new web UI and asks first about what is not saved. Over plain HTTP Lekto works
as a website.
