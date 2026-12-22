# prompt-web-service

A web UI for turning a raw, casually written prompt into an engineered, production-ready prompt. It is a Streamlit form that mirrors every parameter of the [prompt-aneal](https://github.com/olk/prompt-aneal) REST API, sends one request per submit and shows the result in tabs: the enhanced prompt, the system/user templates, the rules that fired, the placeholders left to fill in, metadata, tests and warnings.

![The prompt enhancer web UI](https://raw.githubusercontent.com/olk/prompt-aneal/main/docs/screen.png)

## What is this?

This Docker image contains the **web front end** of prompt-aneal. It holds no rules, no LLM client and no secrets: it renders the form, calls a running [olkowa/prompt-aneal-service](https://hub.docker.com/r/olkowa/prompt-aneal-service) over HTTP and displays what comes back. You:

- Paste a raw prompt, optionally set the task type, prompt type, shot type, role, examples, context, safety and advanced options
- Click **Enhance prompt**
- Read, copy or download the engineered prompt, and see which of the 99 advices fired and which `[AUTHOR: ...]` placeholders remain

## Key Features

- **Form Mirrors the API**: raw prompt, task type, prompt type, shot type, role, examples, and expanders for Context (audience, tone, word limit, variables, history, aliases), Safety (risk level, untrusted input) and Advanced (system/user split, input label, role, output format, reasoning mode, name, owner)
- **Help on Every Field**: tooltips explain what a field changes and which advices it triggers
- **Auto-Detect**: task type, prompt type and risk level can be left on auto-detect; the choices come from the API (`GET /api/v1/meta`, cached for 5 minutes)
- **Seven Result Tabs**: Enhanced prompt, System / user template, Applied rules, Author inputs, Metadata, Tests, Warnings, with a banner that counts open author inputs and warnings
- **Downloads**: the enhanced prompt as Markdown, the user template as `.md.j2`, the metadata as JSON
- **Stateless and Small**: nothing is stored on the server; runs as a non-root user; about 194 MB compressed, `linux/amd64`

```
┌──────────────────────────────────────────────────────────────┐
│  Browser ──── HTTP / WebSocket ────►  :8501                  │
│                                                              │
│        ┌─────────────────────────────┐                       │
│        │   prompt-web-service        │                       │
│        │   Streamlit · port 8501     │                       │
│        └──────────────┬──────────────┘                       │
│                       │  POST /api/v1/enhance                │
│                       │  GET  /api/v1/meta                   │
│        ┌──────────────▼──────────────┐   optional LLM call   │
│        │   prompt-aneal-service      │ ────────────────────► │
│        │   FastAPI · port 8000       │                       │
│        └─────────────────────────────┘                       │
└──────────────────────────────────────────────────────────────┘
```

This image is the **UI only** and needs a reachable prompt-service: [olkowa/prompt-aneal-service](https://hub.docker.com/r/olkowa/prompt-aneal-service).

| | |
|---|---|
| Tags | `0.2.0`, `latest` (pin the version for reproducible installs) |
| Platform | `linux/amd64` only; on arm64 build from the repository (`make docker-build`) |
| Base | `python:3.12-slim-bookworm` with Streamlit 1.68, runs as the non-root user `app` |
| Port | `8501` (HTTP and WebSocket) |
| Health check | `GET /_stcore/health` every 30 s, 10 s start period |
| Default command | `web-service --host 0.0.0.0 --port 8501` |

## Prerequisites

- **Docker**, on a `linux/amd64` host
- **A running prompt-service** that the web container can reach by name or address. Inside a container `localhost` is the container itself, so the default `PROMPT_SERVICE_URL=http://localhost:8000` does not work: always set it (see Quick Start)
- No LLM key is needed here; the key, if any, belongs to the prompt-service

## Quick Start

**With Docker Compose** (API and UI; `--wait` returns when both health checks pass):

```yaml
services:
  prompt-service:
    image: olkowa/prompt-aneal-service:0.2.0
    restart: unless-stopped
    ports:
      - "8000:8000"

  web-service:
    image: olkowa/prompt-web-service:0.2.0
    restart: unless-stopped
    environment:
      PROMPT_SERVICE_URL: http://prompt-service:8000
    depends_on:
      prompt-service:
        condition: service_healthy
    ports:
      - "8501:8501"
```

```bash
docker compose up -d --wait
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8501/_stcore/health     # 200
```

Open <http://localhost:8501>. This stack runs the rule pipeline only; to enable the LLM step, add the `PROMPT_SERVICE_LLM_*` variables to the `prompt-service` service as described in the [prompt-aneal-service overview](https://hub.docker.com/r/olkowa/prompt-aneal-service).

**With plain `docker run`:**

```bash
docker network create prompt-aneal
docker run -d --name prompt-aneal-service --network prompt-aneal -p 8000:8000 olkowa/prompt-aneal-service:0.2.0
docker run -d --name prompt-web-service --network prompt-aneal -p 8501:8501 \
  -e PROMPT_SERVICE_URL=http://prompt-aneal-service:8000 olkowa/prompt-web-service:0.2.0
```

An agent-executable runbook that also installs the stack as a systemd service is [INSTALL.md](https://github.com/olk/prompt-aneal/blob/main/INSTALL.md).

## Using the UI

1. Paste the raw prompt into **Raw prompt**. This is the only required field.
2. Optionally set **Task type**, **Prompt type** and **Shot type**, or leave them on auto-detect. For one-shot and few-shot prompts, enter exactly 1 or 2 examples under **Examples**.
3. Open the expanders for more control: **Context**, **Safety** and **Advanced**.
4. Click **Enhance prompt**. With an LLM configured in the prompt-service this takes 20 to 30 seconds; without one it takes a moment.
5. Read the result tabs. *Applied rules* lists the advice id, stage, action and detail of every rule that fired. *Author inputs* lists the `[AUTHOR: ...]` placeholders in the prompt that the service could not infer; fill them in before using the prompt.

A first try: paste `Summarize the error log below.` followed by a log excerpt, tick **Assign a role (A2.20)**, and click **Enhance prompt**.

## Configuration

| Variable | Default | Description |
|---|---|---|
| `PROMPT_SERVICE_URL` | `http://localhost:8000` | Base URL of the prompt-service. Set it to the service name or address in Docker |
| `WEB_SERVICE_REQUEST_TIMEOUT` | `300` | Seconds the UI waits for one enhance call (whole seconds). It must outlast the prompt-service LLM timeout (45 s by default) plus queueing |

The command line offers the same settings (`web-service --help`): `--prompt-service-url` and `--request-timeout`. The image starts the server with `--host 0.0.0.0 --port 8501`, and command-line flags beat environment variables, so the container port is fixed at 8501: publish it on another host port (`-p 9000:8501`), or override the command (`web-service --host 0.0.0.0 --port 9000`) to change the port inside the container.

Behind a reverse proxy, forward WebSocket connections as well as HTTP: Streamlit sends its UI updates over a WebSocket.

## Operations

```bash
docker logs --tail 100 prompt-web-service
docker restart prompt-web-service
docker stop prompt-web-service && docker rm prompt-web-service
```

Upgrade: `docker pull olkowa/prompt-web-service:<tag>`, then remove and start the container again (or `docker compose pull && docker compose up -d`). The UI is stateless, so there is nothing to back up.

- If the form does not load its options, or **Enhance prompt** fails, the UI probably cannot reach the prompt-service: check `PROMPT_SERVICE_URL` and that both containers share a network (`docker exec prompt-web-service python -c "import urllib.request; print(urllib.request.urlopen('http://prompt-aneal-service:8000/api/v1/health').read())"` prints the health JSON).
- **The UI has no authentication.** Anyone who can open the port can submit prompts, and the prompt-service sends them to its configured LLM provider. Bind the port to localhost (`-p 127.0.0.1:8501:8501`) or put an authenticating reverse proxy in front of it.

## Links

- **GitHub** (source, docs, issue tracker): [olk/prompt-aneal](https://github.com/olk/prompt-aneal)
- **Install runbook** (agent-executed, Docker Hub images, optional systemd service): [INSTALL.md](https://github.com/olk/prompt-aneal/blob/main/INSTALL.md)
- **systemd deployment guide**: [systemd/README.md](https://github.com/olk/prompt-aneal/blob/main/systemd/README.md)
- **API image**: [olkowa/prompt-aneal-service](https://hub.docker.com/r/olkowa/prompt-aneal-service)
- **License**: [GPL-3.0](https://github.com/olk/prompt-aneal/blob/main/LICENSE)

