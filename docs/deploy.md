# GitHub Actions deploy

The OVH test VPS runs MVS-Index at `/home/ubuntu/mvs-index`. The public site is served over HTTPS at `https://melvoice.com` and `https://www.melvoice.com`, and port 80 redirects there. Admin stays on `127.0.0.1:8080`.

Routine deploys pull published images. They do not build on the VPS, do not write `.env`, do not recreate Yuko, and do not reconnect Docker networks. Creating `mvs-shared` and attaching Postgres stay one-time manual steps. See [database.md](database.md).

## Images

| Compose service | Image |
|---|---|
| `api` | `ghcr.io/masariwot/mvs-index-api` |
| `worker` | `ghcr.io/masariwot/mvs-index-api` (same image as `api`) |
| `nginx` | `ghcr.io/masariwot/mvs-index-nginx` |

On a push to `main`, [`.github/workflows/docker-publish.yml`](../.github/workflows/docker-publish.yml) runs pytest, then publishes `:latest` and a short SHA tag for both images. Publish uses `GITHUB_TOKEN`. No Docker Hub secrets.

Local `docker compose up --build` still builds from the Dockerfiles.

## Deploy

Workflow: [`.github/workflows/deploy-ovh.yml`](../.github/workflows/deploy-ovh.yml). After Docker Publish succeeds for a push to `main`, the job waits until the SHA tags exist, then deploys that commit. Manual dispatch is still available.

Auto-deploy is always on. There is no feature-flag variable. Setup:

1. GitHub Environment `ovh-test` (optional: required reviewers or a wait timer).
2. Secrets on that environment, or as repository secrets. Enter the values on `MASARIwot/MVS-Index`. They cannot be read from the `anime_bot` repository, even when the VPS is the same host.
3. Optional manual run: **Actions → Deploy OVH (test) → Run workflow**, with `confirm_target` = `ovh-test`.

### Secret names

Add these names only. Do not put the values in the repository, issues, or docs.

| Name | Purpose |
|---|---|
| `OVH_SSH_HOST` | VPS hostname or IPv4 |
| `OVH_SSH_USER` | SSH user |
| `OVH_SSH_KEY` | Deploy private key |
| `OVH_SSH_KNOWN_HOSTS` | Output of `ssh-keyscan -H` for that host |

If any secret is missing, the deploy run fails.

Optional repository variable: `OVH_DEPLOY_PATH` (default `/home/ubuntu/mvs-index`).

## What a deploy does

1. Refuse a manual run unless `confirm_target` is exactly `ovh-test`.
2. Wait for `ghcr.io/masariwot/mvs-index-api:<short-sha>` and `ghcr.io/masariwot/mvs-index-nginx:<short-sha>`.
3. Optionally copy `docker-compose.yml` from the deployed commit.
4. SSH to the VPS, confirm `.env` already exists, pull the SHA images, retag them `:latest`, and recreate Compose services `api`, `worker`, and `nginx`.

The job prints `docker compose ps` and recent logs for those three services. It does not print secret values or `.env`.

A green Deploy OVH run means the VPS MVS-Index services were updated. A run that cannot deploy fails instead of skipping.

## HTTPS

The `certbot` service requests a Let's Encrypt certificate for `melvoice.com` and `www.melvoice.com` through the webroot challenge on port 80, then checks for renewal every 12 hours. Until the certificate exists, nginx serves plain HTTP. Within a minute of issuance or renewal, nginx loads the certificate and redirects all HTTP, including access by IP, to `https://melvoice.com`. The ACME challenge and `/healthz` stay available over HTTP. Ports 80 and 443 must be reachable. `docker-compose.local.yml` disables `certbot` and port 443.

## First-time host setup

The first checkout, database, `.env`, admin hash, and `mvs-shared` network stay manual. After those exist, later deploys only pull and recreate the MVS-Index services.
