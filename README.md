# prompt-aneal

prompt-aneal turns a raw, casually written prompt into an engineered, production-ready prompt. It applies the 99 advices of four prompt-engineering guides (`docs/advices.md`, A1.1 to A4.24) as a deterministic, ordered rule pipeline: structure, wording, few-shot patterns, system/user split, reliability and prompt-injection hardening. An optional LLM call reads the raw prompt first and pre-fills what the rules need (task type, steps, output sections, input materials, an improved wording for the background text). If no model is configured, or the call fails, the rule pipeline runs alone.

The project ships two services:

- **prompt-service**: FastAPI REST API (`/api/v1/enhance`) that returns the enhanced prompt, the system/user templates, metadata, the list of applied rules, tests, warnings and the placeholders an author still has to fill in.
- **web-service**: Streamlit form that mirrors every API parameter and renders the result in tabs.

Both services are stateless; nothing is stored.

![The prompt enhancer web UI](docs/screen.png)

## Installation

AI agents and scripted installs: follow [`INSTALL.md`](INSTALL.md), a step-by-step runbook that pulls the Docker Hub images, starts both services and optionally installs them as a systemd service. The manual options are below.

### From source (git clone)

Requirements: Python 3.12 or newer and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/olk/prompt-aneal.git
cd prompt-aneal
uv sync --all-extras            # API, web UI and dev tools
```

Start both services in two terminals:

```bash
uv run prompt-service --port 8000
uv run web-service --prompt-service-url http://localhost:8000
```

The API is then on <http://localhost:8000> and the web UI on <http://localhost:8501>.

To run the same checkout as containers, build the images and start the compose stack (needs Docker with the Compose plugin):

```bash
make docker-build               # prompt-aneal-service and prompt-web-service, tags :0.1.0 and :latest
make docker-up                  # starts both and waits until they are healthy
make docker-down                # stops and removes them
```

### From Docker Hub

No checkout is needed. The images are [`olkowa/prompt-aneal-service`](https://hub.docker.com/r/olkowa/prompt-aneal-service) and [`olkowa/prompt-web-service`](https://hub.docker.com/r/olkowa/prompt-web-service), tags `0.1.0` and `latest`, `linux/amd64` only. Their Docker Hub overviews are in [`docker/hub/`](docker/hub/). On another CPU architecture, build the images from a checkout with `make docker-build` and skip the pull and retag steps below.

```bash
docker pull olkowa/prompt-aneal-service:latest
docker pull olkowa/prompt-web-service:latest

docker network create prompt-aneal
docker run -d --name prompt-aneal-service --network prompt-aneal -p 8000:8000 \
  -e PROMPT_SERVICE_LLM_MODEL=openai/muse-spark-1.3-contributor \
  -e PROMPT_SERVICE_LLM_BASE_URL=https://opencode.ai/zen/go/v1 \
  -e PROMPT_SERVICE_LLM_SESSION_ID=prompt-service \
  -e PROMPT_SERVICE_LLM_API_KEY=sk-... \
  olkowa/prompt-aneal-service:latest
docker run -d --name prompt-web-service --network prompt-aneal -p 8501:8501 \
  -e PROMPT_SERVICE_URL=http://prompt-aneal-service:8000 \
  olkowa/prompt-web-service:latest
```

The OpenCode gateway requires the session header, which the service sends when `PROMPT_SERVICE_LLM_SESSION_ID` is set. Leave out the four `PROMPT_SERVICE_LLM_*` variables to run the rule pipeline only. The image contains no config file, so the service reads its settings from the environment (see [Configuration](#configuration)).

The compose files and the systemd unit refer to the local tags `prompt-aneal-service:latest` and `prompt-web-service:latest`. After pulling from Docker Hub, give the images those names:

```bash
docker tag olkowa/prompt-aneal-service:latest prompt-aneal-service:latest
docker tag olkowa/prompt-web-service:latest prompt-web-service:latest
```

Then `docker compose -f docker/docker-compose.yml up -d --wait` (from a checkout) or the systemd service below works without `make docker-build`.

## Configuration

### Settings and the config file

`prompt-service` reads `config/configure.json`. Its values are `{env:VAR:-default}` expressions, so every setting can be overridden by an environment variable. The file is looked up in this order:

1. the `CONFIG_PATH` environment variable (or `--config PATH`),
2. `config/configure.json` relative to the working directory.

If the file does not exist, the service falls back to environment variables and built-in defaults. Command-line flags write the matching environment variable, so a flag beats the environment, and the environment beats the file default. Run `prompt-service --help` for all flags.

| Variable | Default | Meaning |
|---|---|---|
| `PROMPT_SERVICE_HOST` / `_PORT` | `0.0.0.0` / `8000` | Bind address and port |
| `PROMPT_SERVICE_WORKERS` | `2` | Uvicorn workers |
| `PROMPT_SERVICE_MAX_INFLIGHT` | `16` | Concurrent `/enhance` requests per worker; the rest wait |
| `PROMPT_SERVICE_LLM_MODEL` | empty | Model, `<provider>/<model>`. Empty means rule pipeline only |
| `PROMPT_SERVICE_LLM_PROVIDER` | `openai` | A provider known to [LiteLLM](https://docs.litellm.ai/docs/providers) |
| `PROMPT_SERVICE_LLM_BASE_URL` | empty | OpenAI-compatible endpoint; empty uses the provider default |
| `PROMPT_SERVICE_LLM_API_KEY` | empty | API key for that provider |
| `PROMPT_SERVICE_LLM_SESSION_ID` | empty | Sent as the `x-opencode-session` header when set |
| `PROMPT_SERVICE_LLM_TEMPERATURE` / `_TOP_P` | `0.1` / `1.0` | Sampling; omitted while a reasoning effort is active |
| `PROMPT_SERVICE_LLM_TOP_K` | `20` | Kept for config compatibility, never sent to the provider |
| `PROMPT_SERVICE_LLM_REASONING_EFFORT` | empty | `none`, `minimal`, `low`, `medium`, `high`, `xhigh` or `max`; empty omits it |
| `PROMPT_SERVICE_LLM_RESPONSE_FORMAT` | `json_object` | `json_object` requests valid JSON; `off` omits the parameter for gateways that reject it |
| `PROMPT_SERVICE_LLM_TIMEOUT` | `45` | Seconds per LLM call (whole seconds) |
| `PROMPT_SERVICE_LLM_MAX_CONCURRENCY` | `8` | Concurrent LLM calls per worker |
| `PROMPT_SERVICE_LITELLM_LOG_LEVEL` | `WARNING` | Log level of the LiteLLM SDK |
| `PROMPT_SERVICE_URL` (web) | `http://localhost:8000` | Where the web UI finds the API |
| `WEB_SERVICE_HOST` / `_PORT` (web) | `0.0.0.0` / `8501` | Bind address and port of the web UI |
| `WEB_SERVICE_REQUEST_TIMEOUT` (web) | `300` | Seconds the web UI waits for one enhance call |

With a model configured, every request makes one LLM call, which can take tens of seconds (23 to 28 s measured with the default model). A reasoning effort of `low` or `minimal` needs a timeout of at least 60 s, and `medium` or higher at least 120 s; the service logs a warning when the timeout is lower. If the call fails, the response still comes back from the rules, carries the warning "Semantic inference unavailable", and `GET /api/v1/health` reports `"inference": "failed"` (or `circuit_open` after repeated failures, `disabled` without a model).

### Docker Compose

`docker/docker-compose.yml` runs both services on ports 8000 and 8501 with `./config` mounted read-only. Put your settings in `docker/.env`; start from the template:

```bash
cp docker/.env.example docker/.env      # then set PROMPT_SERVICE_LLM_API_KEY, or export OPENCODE_API_KEY
make docker-up
```

The key falls back to `OPENCODE_API_KEY` from the host environment. Without a key the stack still starts and answers from the rule pipeline: every LLM call fails and the service falls back to the rules. The compose files pass through the `PROMPT_SERVICE_LLM_*`, `PROMPT_SERVICE_WORKERS`, `PROMPT_SERVICE_MAX_INFLIGHT` and `PROMPT_SERVICE_LITELLM_LOG_LEVEL` variables; `PROMPT_SERVICE_PORT` and `WEB_SERVICE_PORT` set the host ports.

Compose treats an empty value as unset, so `PROMPT_SERVICE_LLM_MODEL=` in `docker/.env` still selects the default model. To run without an LLM under Compose, change the `PROMPT_SERVICE_LLM_MODEL` line in the compose file to `PROMPT_SERVICE_LLM_MODEL: ""`, or use the `docker run` commands above without the `PROMPT_SERVICE_LLM_*` variables.

### systemd service

`systemd/` holds a unit that starts the compose stack at boot, with a production compose file on ports 8010 (API) and 8510 (web UI). It runs next to the dev stack without conflicts. The full guide, including troubleshooting, is in [`systemd/README.md`](systemd/README.md). In short:

```bash
# 0. Images must exist locally: make docker-build, or the Docker Hub retag above.
sudo install -d /etc/prompt-aneal/config
sudo install -m 644 systemd/docker-compose.yml /etc/prompt-aneal/
sudo install -m 644 config/configure.json /etc/prompt-aneal/config/

# Secrets and project name, readable by the docker group:
sudo install -o root -g docker -m 640 /dev/null /etc/prompt-aneal/.env
sudo $EDITOR /etc/prompt-aneal/.env
#   OPENCODE_API_KEY=sk-...
#   COMPOSE_PROJECT_NAME=prompt-aneal-systemd

sudo install -m 644 systemd/prompt-aneal.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now prompt-aneal.service
```

The unit runs as `User=graemer`; change that line to a user in the `docker` group on your host. The variables the compose file passes through (see Docker Compose above) can go into `/etc/prompt-aneal/.env`; `PROMPT_SERVICE_PORT` and `WEB_SERVICE_PORT` set the host ports, which default to 8010 and 8510 here. Day to day:

```bash
systemctl status prompt-aneal
journalctl -u prompt-aneal -n 50
sudo systemctl reload prompt-aneal      # recreate containers after editing the compose or .env file
curl -s http://localhost:8010/api/v1/health
```

After building or pulling new images, `sudo systemctl reload prompt-aneal` switches the stack to them.

## Usage

### Web UI

Open <http://localhost:8501> (<http://localhost:8510> under systemd).

1. Paste the raw prompt into **Raw prompt**. This is the only required field.
2. Optionally set the **Task type**, **Prompt type** and **Shot type**, or leave them on auto-detect. For one-shot and few-shot prompts, enter exactly 1 or 2 examples under **Examples**.
3. Two check boxes add sections that some LLMs, for example from Anthropic, can take for a violation of their terms of service, after which they stop working. Both start unchecked; leave them unchecked when the enhanced prompt goes to such a model.
   - **Include a Validation and Rollout section**: unchecked, the service adds no validation and rollout step or section. Validation or a rollout that your raw prompt itself asks for ("Create a rollout plan …") stays in the plan. The *Warnings* tab lists anything that was taken out.
   - **Include an Observation section**: unchecked, the whole ReAct loop (`Thought:` / `Action:` / `# Observation`) is left out, and reasoning mode `react` falls back to `direct`.
4. Use the expanders for more control: **Context** (audience, tone, word limit, variables, history), **Safety** (risk level, whether the input data is untrusted) and **Advanced** (system/user split, role, output format, reasoning mode, name and owner). Fields carry help tooltips that explain what they change and which advices they trigger.
5. Click **Enhance prompt**. The result appears in seven tabs: *Enhanced prompt* (with a Markdown download), *System / user template*, *Applied rules* (advice id, stage, action and detail of every rule that fired), *Author inputs*, *Metadata*, *Tests* and *Warnings*.

With a model configured, the text under `# Additional Context` is reworded by the LLM instead of being copied from the raw prompt. The service checks the new wording: if it loses or adds a number, path, `@reference`, URL, identifier or placeholder, or drops more than half of the text, the original wording stays and the *Warnings* tab says why.

Placeholders of the form `[AUTHOR: ...]` in the result mark information the service could not infer. The *Author inputs* tab lists them; fill them in before using the prompt.

### REST API

```bash
curl -s -X POST http://localhost:8000/api/v1/enhance \
  -H 'content-type: application/json' \
  -d '{"raw_prompt": "Summarize the error log below.\n\nERROR db timeout at 02:14", "assign_role": true}' \
  | jq -r .enhanced_prompt
```

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/enhance` | Enhance a prompt |
| `GET /api/v1/meta` | Allowed values of the enum parameters |
| `GET /api/v1/rules` | The 99 advices with source file and section |
| `GET /api/v1/health` | Liveness and inference status |
| `GET /docs`, `GET /openapi.json` | Interactive documentation and the OpenAPI schema |

Only `raw_prompt` (1 to 20000 characters) is required. The most useful optional fields:

| Field | Values and default |
|---|---|
| `task_type` | `summarization`, `classification`, `structured_extraction`, `format_conversion`, `domain_labeling`, `question_answering`, `decision_analysis`, `planning`, `open_generation`; auto-detected when omitted |
| `prompt_type` | `query_only`, `context_only`, `query_context`; auto-detected when omitted |
| `shot_type` / `examples` | `zero_shot` (default), `one_shot` (1 example), `few_shot` (2 examples) |
| `assign_role` / `role` | `false` by default; a role is derived from the task unless `role` is given |
| `input_untrusted` | `true` by default: input blocks are fenced, labelled as data and guarded against injection |
| `include_validation_rollout` | `true` by default (the web form sends `false` unless its box is checked); `false` keeps the closing validation and rollout out of the steps, sections and chain templates, but not a validation or rollout the request itself asks for; a warning lists what was taken out |
| `include_observation` | `true` by default (the web form sends `false` unless its box is checked); `false` leaves out the ReAct loop with its `# Observation` section, and `reasoning_mode` `react` falls back to `direct` |
| `risk_level` | `low`, `medium`, `high`; drives approval and hardening |
| `reasoning_mode` | `auto` (default), `direct`, `cot`, `react` |
| `split_mode` | `auto` (default), `monolith`, `system_user` |
| `variables`, `history`, `audience`, `tone`, `max_words`, `dimensions`, `allowed_values`, `output_format`, `aliases`, `name`, `owner` | optional context; see `/docs` for the schema |

The response contains `enhanced_prompt`, `system_prompt` and `user_template` (for the system/user split), `metadata`, `applied_rules`, `author_inputs`, `tests`, `warnings`, `changelog_stub`, `chain_templates` and `variants`. A request that violates the schema (unknown field, wrong example count, duplicate variable names) returns HTTP 422.

## Development

```bash
make help             # list all targets
make test             # unit and integration tests
make check-all        # ruff, mypy --strict, vulture, deptry
make test-mutations   # mutation testing with a survivor ratchet (verify/mutmut-baseline.json)
make eval-quality OUT=eval/runs/<name>.json   # pairwise LLM-judged quality gate; needs LLM credentials
```

`make eval-quality` judges the service against a pinned baseline template on 30 requests (`eval/raw_requests.jsonl`). Always pass `OUT`: the default overwrites the tracked reference run `eval/runs/after.json`. Unset the `PROMPT_SERVICE_LLM_*` variables before running the tests, otherwise they make live LLM calls.

## Documentation

- [`INSTALL.md`](INSTALL.md): agent-oriented install runbook (Docker Hub images, optional systemd service).
- [`docker/hub/`](docker/hub/): the Docker Hub overview texts of the two images.
- [`docs/advices.md`](docs/advices.md): the 99 advices and their source sections in the four guides under `docs/`.
- [`docs/design-plan.md`](docs/design-plan.md): architecture, rule pipeline stages and deployment design.
- [`docs/service-review-2026-12-09.md`](docs/service-review-2026-12-09.md): review of the service with measurements of the prompt-quality gate.
- [`systemd/README.md`](systemd/README.md): the systemd deployment in full.
