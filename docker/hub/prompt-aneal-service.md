# prompt-aneal-service

A REST API that turns a raw, casually written prompt into an engineered, production-ready prompt. It applies the **99 advices** of four prompt-engineering guides (A1.1 to A4.24) as a deterministic, nine-stage rule pipeline, optionally pre-filled by one LLM call. It returns the enhanced prompt, the system/user split, metadata, the list of rules that fired, injection tests and the placeholders an author still has to fill in.

## What is this?

This Docker image contains the complete **prompt-service** of the [prompt-aneal](https://github.com/olk/prompt-aneal) project: FastAPI and uvicorn, the rule engine and an optional LiteLLM client. Given a raw prompt and optional hints (task type, risk level, examples, variables, history, tone, ...), it:

- Classifies the prompt (task type, prompt type, risk level), from the text or with LLM help
- Restructures it into Role, Context, Instructions, Constraints, Output Format, Examples and labelled Input sections
- Applies the wording, pattern, reliability and prompt-injection-hardening advices, each traced to its source section in the guides
- Returns the artifact bundle: `enhanced_prompt`, `system_prompt` and `user_template`, `metadata`, `applied_rules`, `author_inputs`, `tests`, `warnings`, `changelog_stub`

## Key Features

- **99 Advices from 4 Guides**: every rule carries its source file and section (`GET /api/v1/rules`)
- **Deterministic Pipeline**: nine ordered stages (classify, structure, linguistic, pattern, type_split, contextual, reliability, security, management); the response lists every rule that fired with its action and detail
- **Hybrid Inference**: one optional LLM call through LiteLLM (any OpenAI-compatible endpoint or LiteLLM provider) pre-fills task type, steps, output sections and input materials; without a model, or when the call fails, the rules run alone and the response carries a warning
- **Injection Hardening by Default**: input is treated as untrusted data: fenced, labelled, framed, guarded by a scope rule and a verbatim fallback, with adversarial test cases generated for the defenses that were applied
- **Reasoning Modes**: `auto`, `direct`, `cot` and `react` (ReAct adds a Thought/Action/Observation loop template)
- **System/User Split** for recurring prompts, with a Jinja-style user template
- **Structured LLM Output**: `response_format` JSON mode on the inference call (default `json_object`, switchable off for gateways that reject it)
- **Stateless and Small**: nothing is stored; runs as a non-root user; about 175 MB compressed, `linux/amd64`
- **OpenAPI**: interactive documentation at `/docs`

```
┌──────────────────────────────────────────────────────────────┐
│  curl / your application / olkowa/prompt-web-service (UI)    │
│        ───────── HTTP ─────────►  :8000/api/v1/enhance       │
│                                                              │
│        ┌─────────────────────────────┐   optional, one call  │
│        │   prompt-aneal-service      │ ────────────────────► │
│        │   FastAPI + rule pipeline   │   LLM endpoint        │
│        │   container port 8000       │   (LiteLLM)           │
│        └─────────────────────────────┘                       │
└──────────────────────────────────────────────────────────────┘
```

This image is the **API only**. The Streamlit web UI is a separate image: [olkowa/prompt-web-service](https://hub.docker.com/r/olkowa/prompt-web-service).

| | |
|---|---|
| Tags | `0.2.0`, `latest` (pin the version for reproducible installs) |
| Platform | `linux/amd64` only; on arm64 build from the repository (`make docker-build`) |
| Base | `python:3.12-slim-bookworm`, runs as the non-root user `app` |
| Port | `8000` (HTTP) |
| Health check | `GET /api/v1/health` every 30 s, 10 s start period |
| Default command | `prompt-service --host 0.0.0.0 --port 8000 --workers 2` |
| Config | none baked in: environment variables, or an optional mounted JSON file |

## API at a Glance

| Endpoint | Description |
|----------|-------------|
| `POST /api/v1/enhance` | Enhance a prompt. Only `raw_prompt` is required |
| `GET /api/v1/meta` | Allowed values of the enum parameters |
| `GET /api/v1/rules` | The 99 advices with source file and section |
| `GET /api/v1/health` | Liveness and inference status: `ok`, `failed`, `circuit_open` or `disabled` |
| `GET /docs`, `GET /openapi.json` | Interactive documentation and the OpenAPI schema |

**Example call:**

```bash
curl -s -X POST http://localhost:8000/api/v1/enhance \
  -H 'content-type: application/json' \
  -d '{"raw_prompt": "Summarize the error log below.\n\nERROR db timeout at 02:14", "assign_role": true}' \
  | jq -r .enhanced_prompt
```

The most useful optional request fields:

| Field | Values and default |
|---|---|
| `task_type` | `summarization`, `classification`, `structured_extraction`, `format_conversion`, `domain_labeling`, `question_answering`, `decision_analysis`, `open_generation`; auto-detected when omitted |
| `prompt_type` | `query_only`, `context_only`, `query_context`; auto-detected when omitted |
| `shot_type` / `examples` | `zero_shot` (default), `one_shot` (1 example), `few_shot` (2 examples) |
| `assign_role` / `role` | `false` by default; a role is derived from the task unless `role` is given |
| `input_untrusted` | `true` by default: input blocks are fenced, labelled as data and guarded against injection |
| `risk_level` | `low`, `medium`, `high`; drives approval and hardening |
| `reasoning_mode` | `auto` (default), `direct`, `cot`, `react` |
| `split_mode` | `auto` (default), `monolith`, `system_user` |
| `variables`, `history`, `audience`, `tone`, `max_words`, `dimensions`, `allowed_values`, `output_format`, `aliases`, `name`, `owner` | optional context; see `/docs` for the schema |

A request that violates the schema (unknown field, wrong example count, duplicate variable names) returns HTTP 422. `[AUTHOR: ...]` placeholders in the result mark information the service could not infer; `author_inputs` lists them.

## Prerequisites

- **Docker**, on a `linux/amd64` host
- **Optional: an LLM API key.** Without a model the service runs the rule pipeline only (`"inference":"disabled"` in `/health`)
- No GPU, no sidecar services, no volumes

## Latency and Timeouts

- **Rule pipeline only**: about 1 ms of rule time per request.
- **With an LLM**: one model call per request. 19 to 28 seconds measured with the default model (Muse Spark 1.3 Contributor via the OpenCode Go gateway); the call times out after 45 s (`PROMPT_SERVICE_LLM_TIMEOUT`). Set client timeouts to at least 120 s.
- **Concurrency**: 16 `/enhance` requests per worker run at once and the rest wait; at most 8 LLM calls per worker run at once; 2 workers by default.

## Quick Start

**Rule pipeline only** (no key needed):

```bash
docker run -d --name prompt-aneal-service -p 8000:8000 olkowa/prompt-aneal-service:0.2.0
curl -s http://localhost:8000/api/v1/health      # {"status":"ok","inference":"disabled"}
```

**With an LLM** (the key is copied from your shell environment; it never appears on the command line):

```bash
export PROMPT_SERVICE_LLM_API_KEY=sk-...
docker run -d --name prompt-aneal-service -p 8000:8000 \
  -e PROMPT_SERVICE_LLM_MODEL=openai/muse-spark-1.3-contributor \
  -e PROMPT_SERVICE_LLM_BASE_URL=https://opencode.ai/zen/go/v1 \
  -e PROMPT_SERVICE_LLM_SESSION_ID=prompt-service \
  -e PROMPT_SERVICE_LLM_API_KEY \
  olkowa/prompt-aneal-service:0.2.0
curl -s http://localhost:8000/api/v1/health      # {"status":"ok","inference":"ok"}
```

**API and web UI with Docker Compose** (put the `PROMPT_SERVICE_LLM_*` values in a `.env` file next to it, or leave them out for rule-only mode):

```yaml
services:
  prompt-service:
    image: olkowa/prompt-aneal-service:0.2.0
    restart: unless-stopped
    environment:
      PROMPT_SERVICE_LLM_PROVIDER: ${PROMPT_SERVICE_LLM_PROVIDER:-openai}
      PROMPT_SERVICE_LLM_MODEL: ${PROMPT_SERVICE_LLM_MODEL:-}
      PROMPT_SERVICE_LLM_BASE_URL: ${PROMPT_SERVICE_LLM_BASE_URL:-}
      PROMPT_SERVICE_LLM_API_KEY: ${PROMPT_SERVICE_LLM_API_KEY:-}
      PROMPT_SERVICE_LLM_SESSION_ID: ${PROMPT_SERVICE_LLM_SESSION_ID:-}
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
docker compose up -d --wait        # API on :8000, web UI on :8501
```

An agent-executable runbook that also installs the stack as a systemd service is [INSTALL.md](https://github.com/olk/prompt-aneal/blob/main/INSTALL.md).

## Configuration

The service reads environment variables, or an optional JSON file (`config/configure.json` relative to `/app`, or the path in `CONFIG_PATH`) whose values are `{env:VAR:-default}` expressions. The image contains no config file. Command-line flags (`prompt-service --help`) write the matching variable, so a flag beats the environment and the environment beats the file default. To use a file, mount it:

```bash
docker run -d -p 8000:8000 -v "$PWD/configure.json:/app/config/configure.json:ro" olkowa/prompt-aneal-service:0.2.0
```

The template is [`config/configure.json`](https://github.com/olk/prompt-aneal/blob/main/config/configure.json) in the repository.

| Variable | Default | Description |
|---|---|---|
| `PROMPT_SERVICE_LLM_MODEL` | empty | Model, `<provider>/<model>`. Empty runs the rule pipeline only |
| `PROMPT_SERVICE_LLM_PROVIDER` | `openai` | A provider known to [LiteLLM](https://docs.litellm.ai/docs/providers) |
| `PROMPT_SERVICE_LLM_BASE_URL` | empty | OpenAI-compatible endpoint; empty uses the provider default. Passed to LiteLLM as `base_url` |
| `PROMPT_SERVICE_LLM_API_KEY` | empty | API key for that provider. Passed to LiteLLM as `api_key` |
| `PROMPT_SERVICE_LLM_SESSION_ID` | empty | Sent as the `x-opencode-session` header when set; the OpenCode gateway requires it |
| `PROMPT_SERVICE_LLM_TEMPERATURE` / `_TOP_P` | `0.1` / `1.0` | Sampling; omitted while a reasoning effort is active |
| `PROMPT_SERVICE_LLM_TOP_K` | `20` | Kept for config compatibility; never sent to the provider |
| `PROMPT_SERVICE_LLM_REASONING_EFFORT` | empty | `none`, `minimal`, `low`, `medium`, `high`, `xhigh` or `max`; empty omits it |
| `PROMPT_SERVICE_LLM_RESPONSE_FORMAT` | `json_object` | `json_object` requests valid JSON; `off` omits the parameter for gateways that reject it |
| `PROMPT_SERVICE_LLM_TIMEOUT` | `45` | Seconds per LLM call (whole seconds) |
| `PROMPT_SERVICE_LLM_MAX_CONCURRENCY` | `8` | Concurrent LLM calls per worker |
| `PROMPT_SERVICE_WORKERS` | `2` | Uvicorn workers |
| `PROMPT_SERVICE_MAX_INFLIGHT` | `16` | Concurrent `/enhance` requests per worker; the rest wait |
| `PROMPT_SERVICE_HOST` / `_PORT` | `0.0.0.0` / `8000` | Bind address and port inside the container |
| `PROMPT_SERVICE_LITELLM_LOG_LEVEL` | `WARNING` | Log level of the LiteLLM SDK |

A reasoning effort of `low` or `minimal` needs a timeout of at least 60 s, and `medium` or higher at least 120 s; the service logs a warning at startup when the timeout is lower.

## Bring Your Own LLM

The LLM is accessed through the [LiteLLM](https://docs.litellm.ai/docs/providers) SDK, which uses `<provider>/<model>` model names. The service builds the model string from `PROMPT_SERVICE_LLM_PROVIDER` and `PROMPT_SERVICE_LLM_MODEL`: everything before the first `/` in the model name is treated as a provider prefix and replaced by the provider, so the prefix is never doubled.

| `PROVIDER` | `MODEL` | LiteLLM model string |
|---|---|---|
| `openai` | `gpt-4o-mini` | `openai/gpt-4o-mini` |
| `openai` | `openai/muse-spark-1.3-contributor` | `openai/muse-spark-1.3-contributor` |
| `anthropic` | `claude-sonnet-4-5` | `anthropic/claude-sonnet-4-5` |
| `openrouter` | `openrouter/minimax/minimax-m2` | `openrouter/minimax/minimax-m2` |
| `openrouter` | `minimax/minimax-m2` | `openrouter/minimax-m2` (the first segment is replaced; repeat the provider in the model name) |

The OpenCode Go gateway with Muse Spark 1.3 Contributor is the verified setup (provider `openai`, base URL `https://opencode.ai/zen/go/v1`, a session id). Any other OpenAI-compatible endpoint (a proxy, vLLM, Ollama's `/v1`) is configured with `PROMPT_SERVICE_LLM_BASE_URL`, and other LiteLLM providers with provider, model and key; these are not tested here. If a gateway rejects the JSON-mode parameter, set `PROMPT_SERVICE_LLM_RESPONSE_FORMAT=off`.

## Operations

```bash
docker logs --tail 100 prompt-aneal-service        # service log
docker restart prompt-aneal-service
docker stop prompt-aneal-service && docker rm prompt-aneal-service
```

Every LLM call logs its duration and token counts, for example `LLM call completed in 19008 ms (prompt_tokens=2032, completion_tokens=2921, cached_tokens=0)`. A failed call logs `LLM inference failed, falling back to rules: <error type>: <message>`, after which the response carries the warning "Semantic inference unavailable" and `/health` reports `failed`. After three consecutive failures `/health` reports `circuit_open` for 30 s.

Upgrade: `docker pull olkowa/prompt-aneal-service:<tag>`, then remove and start the container again (or `docker compose pull && docker compose up -d`). The service is stateless, so there is nothing to back up.

- **No authentication or rate limiting.** Bind the port to localhost (`-p 127.0.0.1:8000:8000`) or put the service behind a reverse proxy.
- **With a model configured, every raw prompt is sent to that LLM provider.** Do not submit secrets, or run without a model.
- Pass the API key with `-e PROMPT_SERVICE_LLM_API_KEY` (no value) or `--env-file`, not as a literal on the command line.

## Links

- **GitHub** (source, docs, issue tracker): [olk/prompt-aneal](https://github.com/olk/prompt-aneal)
- **Install runbook** (agent-executed, Docker Hub images, optional systemd service): [INSTALL.md](https://github.com/olk/prompt-aneal/blob/main/INSTALL.md)
- **systemd deployment guide**: [systemd/README.md](https://github.com/olk/prompt-aneal/blob/main/systemd/README.md)
- **Web UI image**: [olkowa/prompt-web-service](https://hub.docker.com/r/olkowa/prompt-web-service)
- **The 99 advices**: [docs/advices.md](https://github.com/olk/prompt-aneal/blob/main/docs/advices.md)
- **License**: [GPL-3.0](https://github.com/olk/prompt-aneal/blob/main/LICENSE)

