# Install prompt-aneal (runbook for AI agents)

This file tells an AI agent how to install the **prompt-aneal** stack from Docker Hub images: `prompt-service` (REST API) and `web-service` (Streamlit UI). It can run the containers directly (default) or install them as a systemd service. Run the steps in order, run every verification, and stop on the first failure you cannot resolve with the table in step 8. All commands are non-interactive bash.

## Rules

- Never invent or print secrets. The LLM API key comes from the human or from a secret store, and is passed through environment variables, never typed into a command line or into this file.
- Never stop, remove or modify containers, images, networks or files that this runbook did not create. The development stack of this project uses container names `prompt-aneal-service` and `prompt-web-service` and ports 8000 and 8501; do not touch it.
- Never run `docker system prune`, `rm -rf` outside the paths named below, or `docker login` with credentials you were not given.
- Never print environment dumps or rendered configuration: no unfiltered `docker inspect`, `docker compose config`, `env` or `printenv`, and no `set -x`. They contain the API key. Print only the single variable you need.
- If you run as root and `sudo` is not installed, omit `sudo` from every command.
- Do not substitute other images or other sources if the Docker Hub pull fails. Stop and report (step 2).
- Do not install the systemd service unless the human asked for it or for start at boot.

## 0. Decide the inputs

| Input | Values | Default |
|---|---|---|
| `MODE` | `docker` (containers started with `docker run`) or `systemd` (service started at boot) | `docker` |
| `TAG` | image tag on Docker Hub | `latest` |
| `LLM` | `llm` (needs an API key) or `rules-only` (deterministic rule pipeline, no LLM) | `llm` if the human gave a key, otherwise `rules-only` |
| API and web ports | host ports | `docker`: 8000 and 8501; `systemd`: 8010 and 8510 |

For `LLM=llm` the human must provide the key as the environment variable `PROMPT_SERVICE_LLM_API_KEY`. If the human did not name a provider, use the defaults below (Muse Spark 1.3 Contributor through the OpenCode Go gateway):

```bash
export MODE=docker TAG=latest LLM=rules-only        # set per the table above
export IMAGE_API=olkowa/prompt-aneal-service:$TAG IMAGE_WEB=olkowa/prompt-web-service:$TAG
export LLM_PROVIDER=${LLM_PROVIDER:-openai}
export LLM_MODEL=${LLM_MODEL:-openai/muse-spark-1.3-contributor}
export LLM_BASE_URL=${LLM_BASE_URL:-https://opencode.ai/zen/go/v1}
export LLM_SESSION_ID=${LLM_SESSION_ID:-prompt-service}   # the OpenCode gateway requires this header
test "$LLM" = rules-only || test -n "$PROMPT_SERVICE_LLM_API_KEY" || { echo "LLM=llm needs PROMPT_SERVICE_LLM_API_KEY"; false; }
```

`LLM_MODEL` must be `<provider>/<model>` for a provider known to [LiteLLM](https://docs.litellm.ai/docs/providers).

## 1. Preflight (read only)

```bash
docker version --format '{{.Server.Version}}'          # must print a version
docker compose version --short                         # needed for MODE=systemd
curl --version | head -1
ss -ltn | grep -E ':(8000|8501|8010|8510)\b' || echo "default ports free"
docker ps -a --format '{{.Names}}'                     # names already in use
```

For `MODE=systemd` also check:

```bash
systemctl --version | head -1
sudo -n true && echo "sudo ok"                         # root is needed for /etc and systemctl
getent group docker                                    # the docker group must exist
command -v docker                                      # note the path, normally /usr/bin/docker
```

Pick the host ports now. If a default port is already listening, choose the next free one and tell the human. Do not stop the process that holds it.

```bash
export API_PORT=8000 WEB_PORT=8501                     # MODE=systemd: 8010 and 8510
```

## 2. Pull the images

The stack uses the pulled images by their Docker Hub names. Nothing is retagged, so local images with other names (for example a development build named `prompt-aneal-service:latest`) stay untouched.

```bash
docker pull "$IMAGE_API"
docker pull "$IMAGE_WEB"
docker image inspect "$IMAGE_API" "$IMAGE_WEB" --format '{{index .RepoTags 0}} {{.Architecture}}'
```

Expected: two lines, one per image. Docker Hub pull failures:

- `repository does not exist or may require authorization`, or `pull access denied`: the tag does not exist, or the repositories are private or were unpublished. If the human gave Docker Hub credentials, run `docker login` and retry once. Otherwise **stop and report** that `olkowa/prompt-aneal-service` and `olkowa/prompt-web-service` are not pullable.
- `no matching manifest for linux/<arch>`: the images are published for `linux/amd64` only. Stop and report, or follow the build-from-source bullet below if the human allows it.
- Only if the human explicitly allows building from source (the repository is public): `git clone https://github.com/olk/prompt-aneal.git && cd prompt-aneal && make docker-build` builds the local images `prompt-aneal-service:latest` and `prompt-web-service:latest` (this replaces any local image with those names). Then run `export IMAGE_API=prompt-aneal-service:latest IMAGE_WEB=prompt-web-service:latest` and continue at step 3.

## 3. Start the stack

Do step 3A for `MODE=docker`, or step 3B for `MODE=systemd`.

### 3A. MODE=docker

```bash
docker network inspect prompt-aneal >/dev/null 2>&1 || docker network create prompt-aneal

LLM_ARGS=()
if [ "$LLM" = llm ]; then
  LLM_ARGS=(-e PROMPT_SERVICE_LLM_PROVIDER="$LLM_PROVIDER" -e PROMPT_SERVICE_LLM_MODEL="$LLM_MODEL"
            -e PROMPT_SERVICE_LLM_BASE_URL="$LLM_BASE_URL" -e PROMPT_SERVICE_LLM_SESSION_ID="$LLM_SESSION_ID"
            -e PROMPT_SERVICE_LLM_API_KEY)             # no value: Docker copies it from the environment
fi

docker run -d --name prompt-aneal-api --restart unless-stopped --network prompt-aneal \
  -p "$API_PORT":8000 "${LLM_ARGS[@]}" "$IMAGE_API"
docker run -d --name prompt-aneal-web --restart unless-stopped --network prompt-aneal \
  -p "$WEB_PORT":8501 -e PROMPT_SERVICE_URL=http://prompt-aneal-api:8000 "$IMAGE_WEB"
```

If `docker run` reports that a name is in use, a previous run of this runbook exists: inspect it with `docker ps -a --filter name=prompt-aneal-`, and only if it is yours, replace it with `docker rm -f prompt-aneal-api prompt-aneal-web` and run the commands again. The image has no config file; the service reads its settings from the environment.

Continue at step 4.

### 3B. MODE=systemd

The unit runs `docker compose up -d` in `/etc/prompt-aneal` as a service user, which must be `root` or a member of the `docker` group.

The three files written in 3B.2, 3B.3 and 3B.5 are copies of `systemd/docker-compose.yml`, `config/configure.json` and `systemd/prompt-aneal.service` from the repository, so no checkout is needed. The compose copy has no comments and leaves out the unused `PROMPT_SERVICE_LOGGING_LEVEL` line. The compose file and the unit use placeholders for the image references, and the unit also for the user and the docker path; they name the pulled Docker Hub images, so nothing is retagged. With a checkout at hand you may install the repository files instead (`systemd/README.md`, step 2; they expect the local names `prompt-aneal-service:latest` and `prompt-web-service:latest`) and set `User=` yourself.

**3B.1 Choose the service user and the docker path**

```bash
SERVICE_USER=${SERVICE_USER:-$(id -un)}
[ "$SERVICE_USER" = root ] || id -nG "$SERVICE_USER" | tr ' ' '\n' | grep -qx docker || { echo "$SERVICE_USER is neither root nor in the docker group"; false; }
DOCKER_BIN=$(command -v docker)
test ! -e /etc/prompt-aneal/docker-compose.yml || { echo "/etc/prompt-aneal already holds an install; ask the human"; false; }
```

**3B.2 Write the compose file**

```bash
sudo install -d /etc/prompt-aneal/config
sudo tee /etc/prompt-aneal/docker-compose.yml >/dev/null <<'EOF'
services:
  prompt-service:
    image: __API_IMAGE__
    restart: on-failure
    environment:
      CONFIG_PATH: /app/config/configure.json
      PROMPT_SERVICE_HOST: 0.0.0.0
      PROMPT_SERVICE_PORT: 8000
      PROMPT_SERVICE_WORKERS: ${PROMPT_SERVICE_WORKERS:-2}
      PROMPT_SERVICE_MAX_INFLIGHT: ${PROMPT_SERVICE_MAX_INFLIGHT:-16}
      PROMPT_SERVICE_LLM_PROVIDER: ${PROMPT_SERVICE_LLM_PROVIDER:-openai}
      PROMPT_SERVICE_LLM_MODEL: ${PROMPT_SERVICE_LLM_MODEL:-openai/muse-spark-1.3-contributor}
      PROMPT_SERVICE_LLM_BASE_URL: ${PROMPT_SERVICE_LLM_BASE_URL:-https://opencode.ai/zen/go/v1}
      PROMPT_SERVICE_LLM_API_KEY: ${PROMPT_SERVICE_LLM_API_KEY:-${OPENCODE_API_KEY:-}}
      PROMPT_SERVICE_LLM_SESSION_ID: ${PROMPT_SERVICE_LLM_SESSION_ID:-prompt-service}
      PROMPT_SERVICE_LLM_TEMPERATURE: ${PROMPT_SERVICE_LLM_TEMPERATURE:-0.1}
      PROMPT_SERVICE_LLM_TOP_P: ${PROMPT_SERVICE_LLM_TOP_P:-1.0}
      PROMPT_SERVICE_LLM_TOP_K: ${PROMPT_SERVICE_LLM_TOP_K:-20}
      PROMPT_SERVICE_LLM_REASONING_EFFORT: ${PROMPT_SERVICE_LLM_REASONING_EFFORT:-}
      PROMPT_SERVICE_LLM_RESPONSE_FORMAT: ${PROMPT_SERVICE_LLM_RESPONSE_FORMAT:-json_object}
      PROMPT_SERVICE_LLM_TIMEOUT: ${PROMPT_SERVICE_LLM_TIMEOUT:-45}
      PROMPT_SERVICE_LLM_MAX_CONCURRENCY: ${PROMPT_SERVICE_LLM_MAX_CONCURRENCY:-8}
      PROMPT_SERVICE_LITELLM_LOG_LEVEL: ${PROMPT_SERVICE_LITELLM_LOG_LEVEL:-WARNING}
    ports:
      - "${PROMPT_SERVICE_PORT:-8010}:8000"
    volumes:
      - /etc/prompt-aneal/config:/app/config:ro

  web-service:
    image: __WEB_IMAGE__
    restart: on-failure
    environment:
      PROMPT_SERVICE_URL: http://prompt-service:8000
    depends_on:
      prompt-service:
        condition: service_healthy
    ports:
      - "${WEB_SERVICE_PORT:-8510}:8501"
EOF
sudo sed -i -e "s|__API_IMAGE__|$IMAGE_API|" -e "s|__WEB_IMAGE__|$IMAGE_WEB|" /etc/prompt-aneal/docker-compose.yml
```

For `LLM=rules-only`, the Compose default model would be used (Compose treats an empty value as unset), so blank the model in the file itself:

```bash
[ "$LLM" != rules-only ] || sudo sed -i 's|^\(      PROMPT_SERVICE_LLM_MODEL:\).*|\1 ""|' /etc/prompt-aneal/docker-compose.yml
```

**3B.3 Write the application config**

```bash
sudo tee /etc/prompt-aneal/config/configure.json >/dev/null <<'EOF'
{
  "generator": {
    "provider": "{env:PROMPT_SERVICE_LLM_PROVIDER:-openai}",
    "config": {
      "model": "{env:PROMPT_SERVICE_LLM_MODEL:-}",
      "base_url": "{env:PROMPT_SERVICE_LLM_BASE_URL:-}",
      "api_key": "{env:PROMPT_SERVICE_LLM_API_KEY:-}",
      "session_id": "{env:PROMPT_SERVICE_LLM_SESSION_ID:-}",
      "temperature": "{env:PROMPT_SERVICE_LLM_TEMPERATURE:-0.1}",
      "top_p": "{env:PROMPT_SERVICE_LLM_TOP_P:-1.0}",
      "top_k": "{env:PROMPT_SERVICE_LLM_TOP_K:-20}",
      "reasoning_effort": "{env:PROMPT_SERVICE_LLM_REASONING_EFFORT:-}",
      "response_format": "{env:PROMPT_SERVICE_LLM_RESPONSE_FORMAT:-json_object}",
      "timeout": "{env:PROMPT_SERVICE_LLM_TIMEOUT:-45}",
      "max_concurrency": "{env:PROMPT_SERVICE_LLM_MAX_CONCURRENCY:-8}"
    }
  },
  "host": "{env:PROMPT_SERVICE_HOST:-0.0.0.0}",
  "port": "{env:PROMPT_SERVICE_PORT:-8000}",
  "workers": "{env:PROMPT_SERVICE_WORKERS:-2}",
  "max_inflight": "{env:PROMPT_SERVICE_MAX_INFLIGHT:-16}",
  "logging_level": "{env:PROMPT_SERVICE_LOGGING_LEVEL:-INFO}",
  "litellm_log_level": "{env:PROMPT_SERVICE_LITELLM_LOG_LEVEL:-WARNING}"
}
EOF
```

**3B.4 Write the environment file** (secrets and project name; readable by the `docker` group, not by others)

```bash
sudo install -o root -g docker -m 640 /dev/null /etc/prompt-aneal/.env
{
  echo "COMPOSE_PROJECT_NAME=prompt-aneal-systemd"
  echo "PROMPT_SERVICE_PORT=$API_PORT"
  echo "WEB_SERVICE_PORT=$WEB_PORT"
  if [ "$LLM" = llm ]; then
    echo "PROMPT_SERVICE_LLM_PROVIDER=$LLM_PROVIDER"
    echo "PROMPT_SERVICE_LLM_MODEL=$LLM_MODEL"
    echo "PROMPT_SERVICE_LLM_BASE_URL=$LLM_BASE_URL"
    echo "PROMPT_SERVICE_LLM_SESSION_ID=$LLM_SESSION_ID"
    echo "PROMPT_SERVICE_LLM_API_KEY=$PROMPT_SERVICE_LLM_API_KEY"
  fi
} | sudo tee /etc/prompt-aneal/.env >/dev/null
sudo ls -l /etc/prompt-aneal/.env                      # expect -rw-r----- root docker
```

**3B.5 Write and install the unit**

```bash
sudo tee /etc/systemd/system/prompt-aneal.service >/dev/null <<'EOF'
[Unit]
Description=prompt-aneal Docker Compose stack (prompt-service + web-service)
Requires=docker.service
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
User=__SERVICE_USER__
WorkingDirectory=/etc/prompt-aneal
EnvironmentFile=/etc/prompt-aneal/.env
ExecStartPre=__DOCKER__ image inspect __API_IMAGE__
ExecStartPre=__DOCKER__ image inspect __WEB_IMAGE__
ExecStartPre=__DOCKER__ compose config --quiet
ExecStart=__DOCKER__ compose up -d --remove-orphans
ExecReload=__DOCKER__ compose up -d --remove-orphans
ExecStop=__DOCKER__ compose down
TimeoutStartSec=0
TimeoutStopSec=180

[Install]
WantedBy=multi-user.target
EOF
sudo sed -i -e "s|__SERVICE_USER__|$SERVICE_USER|" -e "s|__DOCKER__|$DOCKER_BIN|g" -e "s|__API_IMAGE__|$IMAGE_API|" -e "s|__WEB_IMAGE__|$IMAGE_WEB|" /etc/systemd/system/prompt-aneal.service
sudo systemd-analyze verify /etc/systemd/system/prompt-aneal.service
```

`systemd-analyze verify` must print no error for the unit.

**3B.6 Enable and start**

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now prompt-aneal.service
systemctl is-active prompt-aneal.service              # expect: active (a oneshot unit with RemainAfterExit shows active)
docker compose -p prompt-aneal-systemd -f /etc/prompt-aneal/docker-compose.yml ps
```

The unit does not wait for the health checks; step 4 does.

## 4. Verify

Wait until both services answer (the images have a 10 s start period; allow up to 60 s):

```bash
for i in $(seq 1 60); do
  curl -sf "http://localhost:$API_PORT/api/v1/health" >/dev/null && curl -sf "http://localhost:$WEB_PORT/_stcore/health" >/dev/null && break
  sleep 1
done
curl -s "http://localhost:$API_PORT/api/v1/health"; echo
curl -s -o /dev/null -w 'web ui: %{http_code}\n' "http://localhost:$WEB_PORT/_stcore/health"
```

Expected: `{"status":"ok","inference":"ok"}` (`LLM=llm`) or `{"status":"ok","inference":"disabled"}` (`LLM=rules-only`), and `web ui: 200`.

Then run one enhance request. With `LLM=llm` it makes one model call, which can take 20 to 30 seconds, so allow two minutes:

```bash
RESP=$(curl -s -m 120 -X POST "http://localhost:$API_PORT/api/v1/enhance" -H 'content-type: application/json' \
  -d '{"raw_prompt": "Summarize the error log below.\n\nERROR db timeout at 02:14", "assign_role": true}')
printf '%s' "$RESP" | grep -o '"inference":{"status":"[a-z_]*"}'
printf '%s' "$RESP" | grep -o '"enhanced_prompt":"[^"]\{20\}'
```

Expected: both lines print. The first shows `"status":"ok"` with `LLM=llm` and `"status":"disabled"` with `LLM=rules-only`; the second shows the opening of the enhanced prompt. If the first line is missing or shows `failed`, the model call failed or the request did not complete: see step 8.

## 5. Report to the human

State the mode, the image references and IDs (`docker image inspect "$IMAGE_API" "$IMAGE_WEB" --format '{{.RepoTags}} {{.Id}}'`), the API URL `http://localhost:<API_PORT>` (interactive docs at `/docs`), the web UI URL `http://localhost:<WEB_PORT>`, whether the LLM is enabled, and for `MODE=systemd` the unit name `prompt-aneal.service` and the path `/etc/prompt-aneal`. Never include the API key.

## 6. Manage and update

`MODE=docker`:

```bash
docker logs --tail 100 prompt-aneal-api               # service log
docker restart prompt-aneal-api prompt-aneal-web
```

To update to the same `TAG`: repeat step 2, then `docker rm -f prompt-aneal-api prompt-aneal-web` and repeat step 3A. For another `TAG`, set `TAG`, `IMAGE_API` and `IMAGE_WEB` again before step 2.

`MODE=systemd`:

```bash
systemctl status prompt-aneal
journalctl -u prompt-aneal -n 50
docker compose -p prompt-aneal-systemd -f /etc/prompt-aneal/docker-compose.yml logs --tail 100
sudo systemctl reload prompt-aneal                    # recreate containers after a new image or after editing .env or the compose file
```

To update to the same `TAG`: repeat step 2, then `sudo systemctl reload prompt-aneal` and repeat step 4. For another `TAG`, replace the old image reference in `/etc/prompt-aneal/docker-compose.yml` and in the `ExecStartPre` lines of the unit, then run `sudo systemctl daemon-reload` before the reload.

## 7. Uninstall (only when the human asks)

`MODE=docker`:

```bash
docker rm -f prompt-aneal-api prompt-aneal-web
docker network rm prompt-aneal                        # refuses while other containers are attached; then leave it
```

`MODE=systemd`:

```bash
sudo systemctl disable --now prompt-aneal.service
sudo rm /etc/systemd/system/prompt-aneal.service
sudo systemctl daemon-reload
sudo rm -rf /etc/prompt-aneal
```

Remove the images (`docker rmi "$IMAGE_API" "$IMAGE_WEB"`) only if the human asks for it.

## 8. Troubleshooting

| Symptom | Cause and action |
|---|---|
| `permission denied` on `/var/run/docker.sock` | The user is not in the `docker` group. Use `sudo` for docker, or ask the human to add the user. Do not change socket permissions. |
| `port is already allocated` or `address already in use` | Another process holds the port. Choose another `API_PORT` or `WEB_PORT` and repeat step 3. Do not stop the other process. |
| `/_stcore/health` does not answer but the API does | The web service waits for the API health check; wait up to 60 s, then read `docker logs prompt-aneal-web` (or the compose logs). |
| `/health` shows `"inference":"failed"` or the enhance `status` is `failed` | The model call failed and the service fell back to the rules. Read the log line `LLM inference failed, falling back to rules: <error>`. Typical causes: wrong or missing key (`401`), wrong model name or provider prefix, `response_format` rejected by the gateway (set `PROMPT_SERVICE_LLM_RESPONSE_FORMAT=off`), missing `PROMPT_SERVICE_LLM_SESSION_ID` for the OpenCode gateway, timeout (raise `PROMPT_SERVICE_LLM_TIMEOUT`, whole seconds). After repeated failures `inference` becomes `circuit_open` for 30 s. |
| `/health` shows `"inference":"disabled"` but `LLM=llm` was chosen | The model is empty. In `MODE=docker`, print the one variable with `docker exec prompt-aneal-api printenv PROMPT_SERVICE_LLM_MODEL` (never the whole environment). In `MODE=systemd`, run `docker compose -p prompt-aneal-systemd -f /etc/prompt-aneal/docker-compose.yml exec prompt-service printenv PROMPT_SERVICE_LLM_MODEL`, check `.env`, and check that step 3B.2 did not blank the model. |
| `/health` shows `"inference":"ok"` but `LLM=rules-only` was chosen | In `MODE=systemd` the model line in the compose file was not blanked (3B.2). |
| `Failed to load environment file` (systemd) | `/etc/prompt-aneal/.env` is missing or not readable by the service user. Repeat 3B.4. |
| `docker image inspect` fails in `ExecStartPre` | The image references in the unit are not present locally. Repeat step 2 with the same `TAG` and check the `ExecStartPre` lines of the unit. |
| Unit is `active` but containers are `Exited` or `Restarting` | Read `docker compose -p prompt-aneal-systemd -f /etc/prompt-aneal/docker-compose.yml logs`. |
| `systemd-analyze verify` reports `Command __DOCKER__ is not executable` | The placeholders in the unit were not replaced; repeat the sed in 3B.5. |

## Done when

- Step 4 printed the expected health output for both services and the enhance request returned a non-empty prompt with the expected `status`.
- For `MODE=systemd`: `systemctl is-enabled prompt-aneal.service` prints `enabled`.
- You reported to the human as described in step 5.
