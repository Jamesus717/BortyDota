# STRATZ relay

The "your games" report on /me/ needs one STRATZ GraphQL call per player (cached 6 h in D1).
STRATZ refuses calls from Cloudflare Workers: every Worker request with a valid token gets
`403 You can only use one Steam Account.` (checked 2026-12-09; Workers share egress IPs with other
STRATZ users). The same call from a home PC works. So the site sends the call through this relay:

```
/api/games (Pages Function) ──HTTPS + x-relay-secret──▶ relay.secretstats.co.uk (Cloudflare Tunnel)
        ──▶ cloudflared on the relay PC ──▶ stratz-relay.mjs on 127.0.0.1:8787 ──Bearer token──▶ api.stratz.com
```

## What it allows

- `POST /report` with header `x-relay-secret` and body `{"id": <32-bit account id>, "since": <unix s>, "take": 1..20}`.
  The relay sends **only** the query in `report_query.json` (shared with `functions/_lib/stratz.ts`) and
  returns STRATZ's status and body. A bad request gets 400/401/404/405/413; the cap or too many at once gets 429;
  STRATZ unreachable or slow gets 502/504. The relay marks its own answers with `x-relay: 1`,
  and its own 401/429 (STRATZ not called) with `x-relay-unsent: 1`.
- `GET /health` → `ok`.
- At most `DAILY_CAP` STRATZ calls per UTC day (default 300, kept in `relay-state.json`, so restarts don't reset it), and 2 at a time.
- STRATZ timeout 12 s (the site gives up at 15 s). Logs: one line per request (method, status, ms). Never the token, the secret, account ids or bodies.
- Listens on 127.0.0.1 only. The tunnel is the only way in.

When the relay or the tunnel is down, Cloudflare answers 502/530, `/api/games` returns `{"error": "offline"}`
(or the saved report), and /me/ says "The games report is offline right now".

## Site settings (Cloudflare Pages → dotawpa → production secrets)

| Name | Value |
|---|---|
| `STRATZ_RELAY_URL` | `https://relay.secretstats.co.uk/report` |
| `STRATZ_RELAY_SECRET` | same as `RELAY_SECRET` in relay.env |

With both set, the site uses the relay. Without them it calls STRATZ directly with `STRATZ_TOKEN` (local dev only).
Set them without printing them, for example:
`node -e "process.stdout.write(require('fs').readFileSync('C:/SecretStatsRelay/relay.env','utf8').match(/^RELAY_SECRET=(.*)$/m)[1].trim())" | npx wrangler pages secret put STRATZ_RELAY_SECRET --project-name dotawpa`

## Budget

The STRATZ token (15,000 calls/day) is shared with the Pi match collector. The collector stops itself when
300 calls are left for the day (`RESERVE["day"]` in `src/stratz_source.py`), and the site and relay each cap themselves at 300.
The collector can overshoot its reserve slightly (290 left was seen on 2026-12-09), so raise its day reserve to about 400 if reports start hitting STRATZ's own limit.

## Install on Windows (current: Kirbyon)

1. One-time Cloudflare login for cloudflared (opens a browser; pick `secretstats.co.uk`): `cloudflared tunnel login`
2. Create the tunnel and its DNS name:
   `cloudflared tunnel create secretstats-relay` then `cloudflared tunnel route dns secretstats-relay relay.secretstats.co.uk`
3. `C:\SecretStatsRelay\cloudflared.yml`:
   ```yaml
   tunnel: <tunnel id from step 2>
   credentials-file: C:\Users\<you>\.cloudflared\<tunnel id>.json
   ingress:
     - hostname: relay.secretstats.co.uk
       service: http://127.0.0.1:8787
     - service: http_status:404
   ```
4. `C:\SecretStatsRelay\relay.env` from `relay.env.example` (token + a random 32+ character secret).
5. From the repo: `powershell -ExecutionPolicy Bypass -File relay\install-windows.ps1`. This registers the scheduled tasks
   "SecretStats relay" and "SecretStats tunnel". Each runs `supervise.ps1`, which restarts its process 5 s after any exit.
   Run it as administrator for start-at-boot; otherwise the tasks start at logon. Logs: `C:\SecretStatsRelay\relay.log`, `tunnel.log`.

## Moving to the Linux server

1. `sudo useradd --system --home /opt/secretstats-relay secretstats`, then copy `stratz-relay.mjs`, `report_query.json`
   and `relay.env` to `/opt/secretstats-relay/` (`chmod 600 relay.env`, owned by `secretstats`). Node 18+ needed.
2. `sudo cp secretstats-relay.service /etc/systemd/system/ && sudo systemctl enable --now secretstats-relay`, then
   `curl 127.0.0.1:8787/health`.
3. Tunnel: install cloudflared, copy `~/.cloudflared/<tunnel id>.json` from the Windows PC to `/etc/cloudflared/`, write
   `/etc/cloudflared/config.yml` like step 3 above (Linux paths), then `sudo cloudflared service install`. Same tunnel,
   same hostname, so no site change is needed.
4. On Windows, stop the old copy: `Unregister-ScheduledTask "SecretStats relay","SecretStats tunnel" -Confirm:$false`
   (two connectors on one tunnel also work, so the switch has no downtime).
