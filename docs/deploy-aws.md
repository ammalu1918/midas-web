# Deploying Midas on one AWS VM

Everything runs on one EC2 machine with Docker Compose: PostgreSQL, the agent, the web app and a
Caddy proxy that gets the HTTPS certificate. Only ports 80 and 443 are open to the world.

```
internet ─443→ proxy (Caddy) ─→ web (FastAPI + React) ─→ db (PostgreSQL)
                                   │  └─ weekend refresh (uv run, in the same container)
                                   └──→ agent (A2A, bearer token) ─→ picks.duckdb
```

The files are in `deploy/`: `Dockerfile` (one image, two roles), `docker-compose.yml`, `Caddyfile`,
`env.example`, `backup.sh`. The web app and the agent share one volume, `data`, which holds
`picks.duckdb`, `reports/` and `predictions/`. PostgreSQL has its own volume, `pgdata`.

A Kubernetes/Helm layout is not included: the agent's DuckDB file allows one writer at a time, so a
single machine is the simplest correct shape for now.

## 1. What you need

- An AWS account, and a DNS name you control (Route 53 or any registrar).
- Google OAuth client (see README, "Google sign-in"). You add the redirect URI in step 5.
- Keys: Anthropic, Polygon, and the SEC user agent (`Your Name you@example.com`).
- The `midas` checkout (the agent code) beside this repo on your laptop, and its `picks.duckdb`.

## 2. Create the VM

Suggested: `t3.large` (2 vCPU, 8 GB; the agent and the prediction run use real memory), Ubuntu 24.04
LTS, a 60 GB gp3 root volume, and an Elastic IP so the address survives a stop.

Security group (inbound only):

| Port | From | Why |
|------|------|-----|
| 443, 80 | anywhere | the site; 80 is only for the certificate and the redirect |
| 22 | your IP only | SSH (or skip it and use Session Manager) |

PostgreSQL (5432) and the agent (9999) are **not** published and must stay closed.

Create an A record `midas.example.com` → the Elastic IP, and wait until it resolves.

## 3. Prepare the machine

```sh
ssh ubuntu@midas.example.com
sudo apt-get update && sudo apt-get install -y ca-certificates curl git awscli
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu && exit        # log in again so the group applies
```

Get the code (two repos side by side):

```sh
sudo mkdir -p /opt && sudo chown ubuntu /opt && cd /opt
git clone git@github.com:ammalu1918/midas-web.git
git clone git@github.com:gayu-research/midas.git     # the agent; needs a deploy key or token
```

## 4. Configure

```sh
cd /opt/midas-web/deploy
cp env.example .env && chmod 600 .env
```

Fill in `.env`: the domain, Google credentials, three secrets (`openssl rand -hex 32` for
`MIDAS_WEB_SESSION_SECRET` and `MIDAS_A2A_TOKEN`, `openssl rand -hex 24` for the database password,
written into both password lines), and the API keys. `.env` is ignored by git; keep a copy in AWS
Secrets Manager or a password manager.

## 5. Google sign-in

In Google Cloud Console, add `https://midas.example.com/auth/callback` to the OAuth client's
authorized redirect URIs. `MIDAS_WEB_BASE_URL` must be exactly `https://midas.example.com`.

## 6. Build and start

```sh
cd /opt/midas-web/deploy
docker compose build           # a few minutes the first time
docker compose up -d db        # wait until healthy: docker compose ps
```

### Load the existing data (optional but recommended)

From your laptop, with the old stack still available:

```sh
# PostgreSQL: the allow list, saved reports, paper portfolio, entries
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > midas.sql
scp midas.sql ubuntu@midas.example.com:/tmp/
# on the VM:
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < /tmp/midas.sql

# DuckDB file (1.2 GB), reports and predictions, with the agent stopped on both sides
tar -C ~/midas -cf - picks.duckdb reports predictions | ssh ubuntu@midas.example.com 'cat > /tmp/data.tar'
# on the VM, after `docker compose up -d agent` has created the volume and then `docker compose stop agent`:
docker compose run --rm --no-deps -T --entrypoint sh agent -c 'tar -C /data/midas -xf -' < /tmp/data.tar
```

Without the DuckDB file the agent starts empty and the first `refresh` has to rebuild history; the
Polygon plan limits how far back that can reach (about three years), so copying the file is better.
With a fresh database, skip the `psql` step; the app creates its tables on first start.

### Start everything

```sh
docker compose up -d
docker compose ps              # db, agent, web healthy; proxy up
docker compose logs -f web proxy
```

Open `https://midas.example.com`. The first visit takes a few seconds while Caddy gets the
certificate. If it fails, check that the DNS record resolves to the Elastic IP and that ports 80 and
443 are open.

## 7. First user

Nobody can sign in until the allow list has someone:

```sh
docker compose exec web /opt/venv-web/bin/python -m midas_web.core.users add --admin you@example.com
docker compose exec web /opt/venv-web/bin/python -m midas_web.core.users list
```

## 8. Backups

```sh
sudo mkdir -p /var/backups/midas && sudo chown ubuntu /var/backups/midas
crontab -e
15 6 * * *  BACKUP_S3=s3://your-bucket/midas /opt/midas-web/deploy/backup.sh >> /var/log/midas-backup.log 2>&1
```

Give the instance an IAM role allowing `s3:PutObject` on that prefix (no access keys on the
machine). Also turn on a daily EBS snapshot (Data Lifecycle Manager) of the root volume, which holds
both Docker volumes. **Test a restore once**: an untested backup is not a backup.

## 9. Operating it

| Task | Command (in `/opt/midas-web/deploy`) |
|------|------|
| Status | `docker compose ps` |
| Logs | `docker compose logs -f --tail 200 web agent` |
| Update | `git -C /opt/midas-web pull --ff-only && git -C /opt/midas pull --ff-only && docker compose build && docker compose up -d` |
| Roll back | `git checkout <old commit>` in both repos, then build and `up -d` again |
| Restart one service | `docker compose restart web` |
| Run the weekly job now | `docker compose exec web /opt/venv-web/bin/python -m midas_web.reporting.weekly_job --midas /data/midas` |

The web app makes the weekend report by itself (the refresh, the momentum top 10 and the prediction
list) once Friday's prices are complete, and catches up if the machine was off. Take a database
backup before any update that changes the schema.

## 10. Security notes

- Secrets live only in `deploy/.env` (mode 600) and in the containers' environment; none are in the
  image. Rotate any key you have pasted into chat or a ticket.
- The agent refuses to listen on a non-local address without `MIDAS_A2A_TOKEN`, and is reachable
  only on the Compose network. Keep port 9999 closed in the security group.
- Containers run as a non-root user with all capabilities dropped. Keep the OS patched
  (`unattended-upgrades`) and update the base images by rebuilding with `docker compose build --pull`.
- Every report and prediction is paper-only and unvalidated (see the scorecard); this deployment
  adds no trading access.
