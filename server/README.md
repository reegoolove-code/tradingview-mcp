# Nabd SPX live server

Serves the website in `../website`, user accounts, and real-time market data from Interactive Brokers.

## What you need
1. **An IBKR account with market-data subscriptions** for US options (OPRA) and Cboe index data (SPX, VIX). Check the exact names and prices in the IBKR Client Portal under market data subscriptions. Without them IB sends delayed data or none.
2. **A licence check before launch.** Showing real-time exchange data to *other people* (your subscribers) is redistribution. Exchanges and IBKR have separate rules and fees for that. Personal-use subscriptions only cover you. Confirm with IBKR before opening the site to the public.
3. **A Linux server** (a small VPS is enough), a domain name, and **IB Gateway** running on that server (or on a machine it can reach).

## Install
```bash
git clone <your repo> nabd && cd nabd
python3 -m venv .venv && . .venv/bin/activate
pip install -r server/requirements.txt
cp server/.env.example server/.env      # then edit it: DATA_MODE=ibkr, SECRET_KEY, IB_PORT ...
python -c "import secrets; print(secrets.token_hex(32))"   # paste this as SECRET_KEY
```

In IB Gateway, under API settings: enable the socket API, set the port (4001 live, 4002 paper), allow connections from 127.0.0.1 only, and turn on read-only API (the server never places orders).

## Create your account (the owner account)
Run this on the server. It asks for your password, which is never stored in plain text:
```bash
python -m server.manage create-user --email you@example.com --name "Your name" --plan elite --admin
```
Other commands: `set-plan`, `reset-password`, `list`.

## Run
```bash
uvicorn server.app:app --env-file server/.env --host 127.0.0.1 --port 8000 --no-server-header --proxy-headers
```
Put a reverse proxy with automatic HTTPS in front of it. For example, a Caddy `Caddyfile` is two lines:
```
your-domain.example {
    reverse_proxy 127.0.0.1:8000
}
```
Behind a proxy, set `TRUST_PROXY=true` so bans and rate limits see the visitor's real IP address. Run uvicorn under systemd so it restarts on failure and on reboot.

## Private until launch
`SITE_PRIVATE=true` (the default) means only **admin** accounts can open any page or data. Everyone else is sent to the sign-in page. `REGISTRATION_OPEN=false` keeps public sign-up closed. On launch day set `SITE_PRIVATE=false` and `REGISTRATION_OPEN=true`, then restart.

## Data rules
- Admin, `pro` and `elite` accounts get real-time data, pushed every second over a WebSocket.
- Free and anonymous visitors get data delayed by `FREE_DELAY_MIN` (default 15). They never see real-time data, even right after a restart.
- `GET /api/status` shows the feed state. `GET /api/levels?sym=SPX` returns call wall, put wall, flip and net GEX.

## Security
Built in (`security.py`):
- **Content-Security-Policy:** only the site's own scripts can run. Inline scripts are pinned by hash, so injected script is blocked.
- **Clickjacking protection** (`frame-ancestors 'none'`), HSTS, nosniff, a strict referrer policy and a permissions policy.
- **Forged requests (CSRF):** POSTs must be same-origin JSON. WebSockets must come from your own site.
- **Login protection:** rate limits per IP and per account. 5 strikes in 10 minutes bans an IP for 1 hour.
- **Intrusion detection:** scans for `.env`, `.git`, `wp-admin`, path traversal, SQL injection, Log4Shell and similar patterns earn strikes and lead to automatic bans.
- **Limits:** request body size cap, a general rate limit per IP, and API docs turned off.
- **Passwords:** hashed with scrypt. Session cookies are signed, HttpOnly, SameSite=Lax, and Secure over HTTPS.
- **Security log:** every event goes to `SECURITY_LOG`. Admins can see recent events, active bans and config warnings at `/api/admin/security`.

Continuous checks:
- `.github/workflows/security.yml` runs on every push and every day. It runs the tests (including the security tests), `pip-audit` for known vulnerabilities in dependencies, `bandit` static analysis, and `gitleaks` to catch committed secrets.
- `.github/dependabot.yml` opens update pull requests weekly.
- On the server, schedule the outside probe daily (cron emails you if it fails):
  ```
  0 6 * * * cd /path/to/nabd && .venv/bin/python -m server.security_check https://your-domain.example
  ```

Also keep the server itself updated (`unattended-upgrades` on Ubuntu), allow only ports 80 and 443 in the firewall, use SSH keys rather than passwords, and back up `nabd.db`.

## Tests
```bash
pip install pytest httpx && python -m pytest server/tests -q
```
