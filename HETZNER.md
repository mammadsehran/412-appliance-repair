# Hosting on Hetzner

Moved from PythonAnywhere on 2026-12-18. www.412appliancerepair.com runs on the Hetzner server 5.222.45.140 next to the Agentic platform,
behind its Caddy (automatic HTTPS). The live deployment is defined in the Agentic_platform repo:
`hosted-apps/412-appliance-repair` and `deploy/hetzner-sites/` (Compose service `site-412`).

- Image: `Dockerfile` in this repo (gunicorn).
- Data: SQLite in the Docker volume `hetzner-sites_data_412`, mounted at `/app/data`.
- Secrets: `/opt/agentic-company/deploy/hetzner-sites/env/412-appliance-repair.env` on the server (never in git).
- DNS: Cloudflare, `www` A record -> 5.222.45.140 (DNS only). The apex redirects to www in Cloudflare.
