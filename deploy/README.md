# Deployment

The app runs on **one Amazon Lightsail instance** in eu-west-2 (London), in the student's
separate coursework AWS account, never a work account (CLAUDE.md, "AWS account for
deployment"). Every AWS command names the profile with `--profile pfai-deploy`.

The instance runs the same containers as a local run, plus Caddy for HTTPS:

```
browser --HTTPS--> caddy (ports 80, 443) --> app (Streamlit, 8501) --> db (PostgreSQL 16)
                   └──────────────── one Lightsail instance, Docker Compose ────────────────┘
```

## Resources

| Resource | Name | Settings |
|---|---|---|
| Lightsail instance | `pfai-basket` | Ubuntu 24.04, `small_3_0` (2 vCPU, 2 GB, 60 GB disk), $12 a month. Docker and Compose installed by the start-up script. Security updates install automatically (Ubuntu's default) |
| Static IP | `pfai-basket-ip` | Free while attached. The site's address is this IP + `.sslip.io` |
| Firewall | | 80 and 443 open to everyone; 22 (SSH) only from the student's IP |
| SSH key pair | `pfai-lightsail` | Private key only on the student's Mac (`~/.ssh/pfai-lightsail`) |
| Cognito user pool | `pfai-basket-users` | Essentials tier, managed login (version 2) |
| Cognito app client | `pfai-basket-streamlit` | Confidential, authorization code grant |

**HTTPS**: Cognito accepts only HTTPS callback URLs (apart from localhost). sslip.io turns
any IP into a hostname (`13.41.39.158.sslip.io` resolves to `13.41.39.158`), so Caddy can
get a free Let's Encrypt certificate for it with no domain to buy. Caddy renews it.

## Cognito user pool (M45)

| Setting | Value | Why |
|---|---|---|
| Sign-in identifier | Email | Users log in with their email address |
| Self-registration | On | Anyone can sign up (W9) |
| Required attribute | `email`, verified by a code | Proves the person owns the address |
| App client | Confidential (with a secret), authorization code grant | `st.login()` uses OIDC with a client secret |
| Scopes | `openid`, `email`, `profile` | `st.user.sub` and `st.user.email` come from these |
| Callback URLs | `http://localhost:8501/oauth2callback` and `https://<static IP>.sslip.io/oauth2callback` | Must match `redirect_uri` exactly |
| Managed login | On, with a Cognito domain and Cognito's default branding | Cognito's pages do sign-up, verification, login and password reset. Version 2 shows an error page until the client has a branding style |

`aws cognito-idp update-user-pool-client` resets every setting it is not given, so a
change to the callback URLs must repeat all the settings above.

## Files

| File | Where it lives | What it does |
|---|---|---|
| `deploy/compose.yml` | git | Production services: `caddy`, `app`, `db`. Only Caddy publishes ports; the database is reachable only by the app |
| `deploy/Caddyfile` | git | HTTPS for `SITE_ADDRESS`, forwarded to the app |
| `deploy/create_server_secrets.sh` | git | Run once: writes the two secret files on the server |
| `deploy/deploy.sh` | git | Copies the project to the server and rebuilds and restarts it |
| `deploy/.env` | **server only** | `POSTGRES_PASSWORD`, `SITE_ADDRESS` |
| `.streamlit/secrets.toml` | **server only** | The `[auth]` settings for `st.login()` |

The secret files are mode 600 on the server and are never printed, copied back or
committed. `create_server_secrets.sh` refuses to overwrite them, because PostgreSQL keeps
the password it was first given even if `.env` changes later.

## First deployment

```bash
deploy/create_server_secrets.sh
deploy/deploy.sh
```

## Deploy a new version

```bash
deploy/deploy.sh
```

The script shows the account and waits for `y`, copies the project with `rsync` (skipping
everything `.dockerignore` lists: git history, the report, course materials, local
secrets), then runs `docker compose -f deploy/compose.yml up -d --build` on the server. The
database volume is kept, so users and their datasets survive a deploy.

## Checking it

```bash
curl -s https://13.41.39.158.sslip.io/_stcore/health
ssh -i ~/.ssh/pfai-lightsail ubuntu@13.41.39.158 \
  'cd pfai-basket && docker compose -f deploy/compose.yml ps && docker compose -f deploy/compose.yml logs --tail 20 app'
```

If SSH times out, the student's IP has changed: update port 22 in the instance's
firewall (Lightsail console, Networking tab).

## Tearing it down

After marking: delete the instance, then release the static IP (an unattached static IP
is charged), delete the user pool (its domain first), the key pair, and the IAM user's
access key.
