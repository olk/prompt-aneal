# systemd integration

This directory contains the systemd unit that starts the **prompt-aneal**
Docker Compose stack (`prompt-service` + `web-service`) on boot.

## File layout

This directory ships the production compose file:

| File | Purpose |
|---|---|
| `docker/docker-compose.yml` (repo root) | **Development**. Fixed `container_name`s, relative config volume (`../config`), host ports `:8000`/`:8501`, designed for `make docker-up` / `make docker-down`. |
| `systemd/docker-compose.yml` (this dir) | **Production / systemd**. No `container_name` (project-prefixed names), absolute config path, host ports `:8010`/`:8510`, designed for `systemctl enable`. |

Both describe the **same two services** and the same image tags — they differ
only in deployment concerns (names, paths, ports, restart policy). Don't edit
one expecting the other to pick up the change.

There is intentionally **no** `docker-compose.cpu.yml` here (the sibling
`architecture-pattern-mcp` stack has one for its TEI GPU/CPU lane): both
prompt-aneal services are CPU-only, so dev and prod run the same images.

## Prerequisites

- systemd-based Linux host (Arch, Debian, Ubuntu, Fedora, …).
- Docker Engine with the Compose plugin (`docker compose version`).
- `graemer` is in the `docker` group.
- Network access at boot.
- **Both images pre-built locally** (see Step 0 below).

## Step 0 — Pre-flight: build the images

The systemd service runs `docker compose up -d` against **pre-built images**.
The unit has `ExecStartPre` checks that fail loudly if either image is
missing, so build first:

```bash
# From the repo root:
make docker-build
# Produces: prompt-aneal-service:0.1.0 + :latest,
#           prompt-web-service:0.1.0 + :latest.
# The unit requires the :latest tags.
```

## Step 1 — Coexist with the dev compose

The systemd-managed project is given a distinct name
(`prompt-aneal-systemd`, set via `COMPOSE_PROJECT_NAME` in the `.env` file),
project-prefixed container names, and different host ports (`:8010`/`:8510`
vs `:8000`/`:8501`). Both stacks can run **concurrently** — no need to stop
one before starting the other:

```bash
make docker-up                        # dev on :8000/:8501
sudo systemctl start prompt-aneal    # prod on :8010/:8510
```

## Step 2 — Install

```bash
# 1. Create the deployment directory tree.
sudo install -d /etc/prompt-aneal/config

# 2. Copy the production compose file.
sudo install -m 644 systemd/docker-compose.yml /etc/prompt-aneal/

# 3. Copy the application config from the repo.
sudo install -m 644 config/configure.json /etc/prompt-aneal/config/

# 4. Create the secret + project-name file (root:docker 640) and edit it.
#     640 root:docker — not 600 root:root — so the systemd service
#     running as User=graemer (a member of the `docker` group) can read this
#     file when docker compose auto-loads it.  The `docker` group is
#     effectively privileged; this is the standard trade-off for non-root
#     systemd services that manage Docker containers.
sudo install -o root -g docker -m 640 /dev/null /etc/prompt-aneal/.env
sudo $EDITOR /etc/prompt-aneal/.env
# File contents:
#   OPENCODE_API_KEY=sk-...
#   COMPOSE_PROJECT_NAME=prompt-aneal-systemd

# 5. Install the unit file.
sudo install -m 644 systemd/prompt-aneal.service \
                /etc/systemd/system/

# 6. Reload systemd, enable, and start.
sudo systemctl daemon-reload
sudo systemctl enable --now prompt-aneal.service
```

The `.env` file lives **inside** `/etc/prompt-aneal/` alongside the compose
file, keeping the entire deployment self-contained.

### LLM configuration

The prompt-service calls the LLM via the **litellm SDK**, which follows
`<provider>/<model>` syntax (e.g. `openai/muse-spark-1.3-contributor`). It is
configured through the `PROMPT_SERVICE_LLM_PROVIDER`, `PROMPT_SERVICE_LLM_MODEL`,
`PROMPT_SERVICE_LLM_BASE_URL`, and `PROMPT_SERVICE_LLM_API_KEY` settings — the
API key in the `.env` file (step 4) must match the provider you configure.
Leave `PROMPT_SERVICE_LLM_MODEL` empty to run the deterministic rule pipeline
only. For the full list of providers and model names see the
[LiteLLM Providers documentation](https://docs.litellm.ai/docs/providers).

## Step 3 — Verify

`systemctl status` reports `active (exited)` within seconds of boot, and both
containers are healthy within ~40 s (image `HEALTHCHECK`
`start-period: 10s`, no model load). The unit does **not** wait for
healthchecks.

```bash
systemctl status prompt-aneal                          # service state
journalctl -u prompt-aneal -n 50                       # last 50 log lines
docker compose -p prompt-aneal-systemd -f /etc/prompt-aneal/docker-compose.yml ps
curl -s http://localhost:8010/api/v1/health            # {"status":"ok",...}
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8510/_stcore/health  # 200
```

## Day-to-day commands

```bash
sudo systemctl start prompt-aneal          # start
sudo systemctl stop prompt-aneal           # stop (compose down)
sudo systemctl restart prompt-aneal        # stop + start
sudo systemctl reload prompt-aneal         # recreate containers to pick up
                                           # compose / env file edits
journalctl -u prompt-aneal -n 200          # recent logs
docker compose -p prompt-aneal-systemd -f /etc/prompt-aneal/docker-compose.yml logs -f
```

`restart` stops the stack (SIGTERM, 10 s grace, then SIGKILL via
`compose down`) and brings it back up. `reload` is lighter: it recreates
changed containers in place and is the right tool after editing the compose
file or the `.env` file.

## Updating the stack (new code → new containers)

```bash
# 1. Rebuild images in the repo.
make docker-build

# 2. Recreate containers without full stop/start.
sudo systemctl reload prompt-aneal
```

## Restart policy

Container restart policies live in `systemd/docker-compose.yml`
(`on-failure` for both services). The systemd unit deliberately does **not**
set `Restart=`, so we don't double-manage the stack: containers own their
in-run restarts, the unit only manages the stack's presence at boot.

## Uninstall

```bash
sudo systemctl disable --now prompt-aneal.service
sudo rm /etc/systemd/system/prompt-aneal.service
sudo systemctl daemon-reload
sudo rm -rf /etc/prompt-aneal
```

## Troubleshooting

- **`docker image inspect` failed** → images aren't built locally. Run
  `make docker-build` from the repo (the unit needs the `:latest` tags).
- **`Failed to load environment file`** → `/etc/prompt-aneal/.env` is missing
  or unreadable. Recreate with step 2.4.
- **`active (exited)` but `docker compose ps` shows `Exit`/`Restarting`** → a
  container is crash-looping. Check
  `docker compose -p prompt-aneal-systemd logs <svc>`.
- **`active (exited)` but no containers** → `docker compose up -d` failed;
  check `journalctl -u prompt-aneal`.
- **Port already in use** → another stack occupies `:8010`/`:8510`. Set
  `PROMPT_SERVICE_PORT` / `WEB_SERVICE_PORT` in `/etc/prompt-aneal/.env` and
  reload.
- **web-service `unhealthy`** → it waits on prompt-service health first;
  check prompt-service logs before web-service logs.

## Files

- `prompt-aneal.service` — the systemd unit.
- `docker-compose.yml` — production Compose (installed to `/etc/prompt-aneal/`).
- `README.md` — this file.
