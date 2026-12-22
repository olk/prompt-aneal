## System Overview

The system turns a raw, casually written prompt into an engineered, production-ready prompt: a FastAPI **prompt-service** exposes the enhancement as a versioned REST API and applies the 99 advices of `docs/advices.md` (A1.1–A4.24, sourced from the four guides in `./docs`) as a deterministic, ordered rule pipeline, optionally pre-filled by an LLM inference step (hybrid engine); a Streamlit **web-service** gives prompt authors a form that mirrors every API parameter, calls the API and renders the enhanced prompt together with its rule-firing log, metadata, tests and changelog stub. Intended users are engineers and prompt authors who want repeatable, reviewable prompts, and teams that run the two services as Docker containers for many simultaneous users: the prompt-service is stateless (any worker serves any request), the web-service isolates every browser session.

## Architecture and Patterns

**Components and interaction flow**

```mermaid
flowchart LR
  U[Browser sessions] -->|HTTP / WebSocket| W[web-service\nStreamlit, :8501]
  W -->|POST /api/v1/enhance\nGET /api/v1/meta, /rules| P[prompt-service\nFastAPI + uvicorn, :8000]
  P --> C[classify → structure → linguistic → pattern\ntype_split → contextual → reliability\n→ security → management]
  C --> R[render: monolith or system/user]
  P -.optional.-> L[LLM inference\nOpenAI-compatible endpoint]
  R --> E[enhanced_prompt, system_prompt,\nuser_template, metadata, tests,\nchangelog_stub, applied_rules]
```

One `enhance` call is one synchronous request/response round trip: the web-service collects the form (one batch per submit), the prompt-service runs the optional inference, the nine-stage rule pipeline in a worker thread and the renderer, and returns the artifact bundle. Both services are stateless; nothing is stored.

**Architecture patterns (architecture-pattern-mcp, `get_architecture_pattern`)**

| Pattern | Tool-based justification | Where |
|---|---|---|
| `client-server` | Design principles "Stateless Server: each request contains all information needed to process it" and "Version APIs from Day One" (quality: simplicity 8, scalability 7); its stated tradeoff "latency: every operation incurs at minimum one network round-trip" is answered by the gateway timeout and error surface | browser → web-service → prompt-service over HTTP, `/api/v1` prefix |
| `microservices` | Benefits "Independent scaling … without scaling entire applications" and "Deployment independence"; design principle "API Contracts: Stable interfaces between services"; anti-pattern "Shared libraries with domain logic" kept away by sharing DTOs only | two independently built images, one distribution with extras `api` and `web` |
| `pipe-and-filter` | Context "Sequential data transformation workflows … decomposed into independent, reusable filters"; design principles "Statelessness: filters should be stateless to enable parallel execution and reuse" and "Well-defined Interfaces" (maintainability 9); anti-pattern "stateful filters with shared mutable state" excluded by keeping all state in `PromptDocument` | the nine stage passes of the rule pipeline, `PromptDocument` as the pipe payload |
| `rule-based-system` | Context "explicit, auditable decision logic where expert knowledge is codifiable and explainability is mandatory"; components map directly — WorkingMemory ↔ `PromptDocument`/`Facts`, InferenceEngine ↔ `run_pipeline`, ExplanationModule ↔ `applied_rules`; principle "Audit Trail Mandatory: log every rule firing" | one `Rule` (condition = Detect, action = Enhance) per advice, firing log in every response |
| `container-pattern` | Benefits "One artifact runs identically on a laptop, in CI and in production"; design principle "Keep the application image minimal"; anti-patterns "latest tags in production" and "No resource limits at all" avoided by pinning `python:3.12-slim-bookworm` and versioned image tags | two multi-stage images, compose with health-gated start order |

**Design patterns (design-pattern-mcp, `get_design_pattern`)**

| Pattern | Tool-based justification | Where |
|---|---|---|
| `pipeline` | Intent "an ordered sequence of named stages that each consume the previous stage's output"; benefit "a failure or a latency spike can be attributed to a named stage" (testability 8) | `core/pipeline.py` with `STAGES` in the order fixed by `docs/advices.md` |
| `rule-engine` | Benefit "Evaluation is explainable: a run can report which rules matched with which facts"; tradeoff "No compile-time checking" removed by implementing rules as typed frozen dataclasses | `core/rules.py` registry, `applied_rules` in the response |
| `functional-core-imperative-shell` | Intent "a pure functional core that turns values into decisions and a thin imperative shell … so the business rules can be reasoned about and tested without I/O or test doubles" | `core/` and `passes/` are pure and framework-free; `api/routes.py`, `llm/` are the shell |
| `data-transfer-object` | Benefit "The wire shape becomes an explicit, named contract … a deliberate allow-list"; "Separate request and response DTOs allow independent evolution"; "DTOs prevent over-posting" | `prompt_contracts.requests` / `responses` (`extra="forbid"`) |
| `shared-kernel` | Intent "two bounded contexts co-own a small, explicitly shared piece of the domain model … so that shared concepts have exactly one definition" | the `prompt_contracts` package installed into both images |
| `gateway` | Benefit "Cross-cutting concerns (authentication, retries, timeouts, metrics, caching, mapping) are applied once"; "a test double replaces the remote call" | `web_service/gateway.py` (`PromptServiceGateway`, `GatewayError`) |
| `thread-pool` | Intent "a fixed number of reusable worker threads … bounding memory and CPU consumption" | Starlette threadpool via `run_in_threadpool` for the CPU-bound pipeline; uvicorn `--workers` |
| `circuit-breaker` | Intent "counts classified failures, trips to an open state once a threshold is reached, fails fast instead of waiting for timeouts" | `llm/litellm_inference.py`: three failures open the breaker for 30 s; the pipeline continues with request values |
| `health-check-endpoint` | Intent "run bounded internal functional checks and return a status code, so external probers … can decide whether to restart, drain or alert" | `GET /api/v1/health`, Streamlit `/_stcore/health`, compose `service_healthy` |

## Prompt-Service Design

**Endpoints** (prefix `/api/v1`; OpenAPI UI at `/docs`)

| Method | Path | Parameters | Response |
|---|---|---|---|
| POST | `/enhance` | JSON body `EnhanceRequest` (table below) | 200 `EnhanceResponse`; 422 validation error (Pydantic `detail`); 500 `{"detail": {"code": "rule_failed", "advice_id", "message"}}` |
| GET | `/meta` | – | 200 `MetaResponse`: `prompt_types`, `task_types`, `shot_types`, `risk_levels`, `split_modes`, `reasoning_modes`, each `{value, label, description, advice_ids, source_file, few_shot}` — the web-service builds its selects from this |
| GET | `/rules` | – | 200 list of 99 `RuleInfo` `{advice_id, title, stage, source_file, source_ref, detect_kind, summary}` |
| GET | `/health` | – | 200 `{"status": "ok", "inference": "ok" or "failed" or "circuit_open" or "disabled"}` |

**Request parameters** (`EnhanceRequest`, unknown fields → 422)

| Field | Type / enum | Default | Docs basis |
|---|---|---|---|
| `raw_prompt` | string 1–20000 | required | global contract `raw_prompt` |
| `assign_role` | boolean | `false` | A2.20 |
| `prompt_type` | `PromptType`: `query_only` (Type 1), `context_only` (Type 2), `query_context` (Type 3) | `null` = auto | A2.34 |
| `shot_type` | `ShotType`: `zero_shot`, `one_shot`, `few_shot` | `zero_shot` | A3.1, A3.5 |
| `examples` | list of `{input, output}`; `one_shot` ⇔ exactly 1, `few_shot` ⇔ exactly 2 | `[]` | A3.2, A3.5 |
| `task_type` | `TaskType`: `summarization`, `classification`, `structured_extraction`, `format_conversion`, `domain_labeling`, `question_answering`, `decision_analysis`, `planning`, `open_generation` | `null` = auto | contract `task_type?`; A3.6, A3.1, A1.3 |
| `audience` | string | `null` | contract `audience?`; A1.2, A2.2 |
| `variables` | list of `{name (snake_case), example_value, type, source, on_absent, allowed_fields, max_length}` | `[]` | contract `variables?`; A2.7, A4.6, A4.16 |
| `history` | list of `{role, content}` | `[]` | contract `history?`; A1.8 |
| `risk_level` | `RiskLevel`: `low`, `medium`, `high` | `null` = auto (`medium`) | contract `risk_level?`; A4.14, A4.20 |
| `dimensions` | list of ≤4 strings | `null` | A1.3, A2.3 |
| `allowed_values` | list of strings | `null` | A1.7, A3.11 |
| `tone`, `max_words`, `output_format`, `input_label`, `aliases` | strings / int / list of `{canonical, descriptions}` | `null` (`input_label` → `Target Input`) | A2.18, A2.14, A1.5, A1.4, A1.10 |
| `input_untrusted` | boolean | `true` | A4.1 (trust label of every input block) |
| `include_validation_rollout` | boolean; `false` removes the closing validation and rollout from the authored steps and sections and from the A2.30 plan template. It stands down when `raw_prompt`, `dimensions` or `output_format` names either, and never removes a rollout or a validation alone; removed parts are listed in a warning | `true` | A2.13 (optional sections); A2.3, A1.5, A2.30 |
| `include_observation` | boolean; `false` leaves out the ReAct loop with its `# Observation` section | `true` | A2.13 (optional sections); A3.25, A3.26 |
| `split_mode` | `SplitMode`: `auto`, `monolith`, `system_user` | `auto` | A2.35 |
| `role` | `{profession, domain}` | `null` | A2.20 |
| `reasoning_mode`, `reasoning_model` | `ReasoningMode`: `auto`, `direct`, `cot`, `react`; boolean | `auto`, `false` | A3.21–A3.26 |
| `sampling` | boolean or `null` (auto gate) | `null` | A3.20 |
| `name`, `owner` | strings | `null` | A4.15 |

**Response** (`EnhanceResponse`): `enhanced_prompt` (always; monolith text, or system + user template joined when split), `system_prompt` / `user_template` (split mode only), `metadata` (`PromptMetadata`: record fields A4.15, `classification`, `variables` A4.16, `parameters` A4.17, `sampling` A3.13–A3.20, `reasoning`, `lifecycle` A4.18, `approval` A4.20, ceiling flags A4.14, `security`, `health` A4.22, `retire_policy` A4.23, `guards` A4.24, `inference`), `tests` (A4.13, A4.19), `changelog_stub` (A4.21), `applied_rules` (firing log: `advice_id, stage, action, detail`), `author_inputs` (`[AUTHOR: …]` placeholders the author must fill), `warnings`, `chain_templates` (A2.30), `variants` (A3.12).

**Enhancement engine**: `EnhanceRequest` → optional LLM inference (`InferenceResult`, verbatim partition and context rewrite validated) → `build_facts` (stage 1 classification: request → llm → heuristic/default) → nine passes in the order of `docs/advices.md` → renderer. Canonical section order: `# Role Assignment`, `# Additional Context`, `# Instructions`, `# Constraints`, `# Output Format`, `# Reference Examples`, `# Follow-up`, input sections (untrusted data last, `A4.1`). Placeholder syntax is Jinja2 `{{snake_case}}` everywhere (A2.8); input blocks are ```` ```text ```` fenced with XML fallback (A2.10); untrusted blocks get `# <Label>`, a trust-framing sentence, `[<LABEL> START]` / `[<LABEL> END]` markers (A4.2, A4.3). Semantic content the rules cannot invent (dimensions, role slots, label definitions, scope, fallback, test inputs) comes from the request or the inference; whatever is still missing is emitted as `[AUTHOR: …]` and listed in `author_inputs` — the service never invents facts (A1.2 "preserve source facts").

**Modules and file layout** (`src/`): `prompt_contracts/` (`enums.py`, `catalog.py`, `requests.py`, `responses.py`); `prompt_service/` (`cli.py`, `settings.py`, `config.py`, `config_expansion.py`, `app.py`, `api/routes.py`, `core/{document,facts,rules,pipeline,detect,render}.py`, `core/passes/{classify,structure,linguistic,pattern,type_split,contextual,reliability,security,management}.py`, `llm/{port,litellm_inference}.py`, `llm/inference_prompt.md`); `web_service/` (`cli.py`, `app.py`, `settings.py`, `gateway.py`, `form.py`, `results.py`, `meta.py`); root `pyproject.toml` (one distribution, extras `api` and `web`, scripts `prompt-service` and `web-service`), `config/configure.json` (LLM/server settings with `{env:VAR:-default}` expansion), `docker/` (`docker-compose.yml`, `Dockerfile.prompt-server`, `Dockerfile.web-service`, `.env.example`), `Makefile`.

**Docker and click handling**: `prompt-service` is a click command; options `--host`, `--port`, `--workers`, `--max-inflight`, `--config`, `--llm-provider`, `--llm-base-url`, `--llm-api-key`, `--llm-model`, `--llm-session-id`, `--llm-temperature`, `--llm-top-p`, `--llm-timeout`, `--llm-max-concurrency` default to `None` and read from `PROMPT_SERVICE_*`/`CONFIG_PATH` environment variables (`envvar=`); only provided values are written back into the environment for the uvicorn worker processes, so `config/configure.json` literal defaults stay effective, and `host`/`port`/`workers` resolve via `Settings.from_env()` into `uvicorn.run("prompt_service.app:create_app", factory=True, …)`. Settings load from `config/configure.json` with `{env:VAR:-default}` expansion (missing file falls back to pure env). The image (`python:3.12-slim-bookworm`, two stages: `uv sync --frozen --extra api`, then a non-root runtime with the `.venv`) starts `prompt-service --host 0.0.0.0 --port 8000 --workers 2`; `HEALTHCHECK` calls `/api/v1/health`. Compose mounts `../config` at `/app/config:ro` and sets `CONFIG_PATH=/app/config/configure.json`.

**Concurrency**: `workers` uvicorn processes (default 2) each run one event loop; the synchronous rule pipeline runs in the Starlette threadpool (`run_in_threadpool`), so one CPU-bound enhancement never blocks other requests; in-flight enhance calls per worker are bounded with `Depends(max_concurrency=max_inflight)` (default 16, excess requests wait without holding a thread); LLM calls are bounded by a semaphore (default 8) with a per-call timeout and a circuit breaker. Rules are stateless and all request state lives in `PromptDocument`/`Facts`, so every worker and thread serves every user.

## Enhancement Mapping

Source files: `docs/08 Part 1 Foundations.md`, `docs/09 Part 2 Prompt Design.md`, `docs/10 Part 3 Advanced Prompting.md`, `docs/11 Part 4 Practice.md` (line numbers of the guides); every rule's trigger and action is specified in the execution plan's rule catalogue.

| enhancement | source file in ./docs | transformation logic summary |
|---|---|---|
| A1.1 Five-part engineered interface | docs/08 Part 1 Foundations.md §1.1 (L33-39) | Guarantees Instructions and Output Format, adds Context/Constraints/Inputs only when justified, splits task from data, reports present and omitted parts |
| A1.2 Casual prompt redesigned | docs/08 Part 1 Foundations.md §1.2 (L56-86) | Detects single-verb casual prompts; triggers dimensions, output format and grounding; flags missing dimensions as author input |
| A1.3 Review dimensions | docs/08 Part 1 Foundations.md §1.2, §1.6.1 (L86-98, L254) | Inserts `Cover in order:` with the 2–4 named dimensions for summary/assessment tasks |
| A1.4 Label and delimit input | docs/08 Part 1 Foundations.md §1.2 (L100-108) | Gives every variable a `# <Label>` fenced block; turns inferred materials into one described `# Input` section; parameterises pasted data only for recurring prompts |
| A1.5 Constrain output shape | docs/08 Part 1 Foundations.md §1.2 (L98, L112-129) | Adds `# Output Format` (explicit text or task-type template: sections, labels, lines) |
| A1.6 Ground evidence | docs/08 Part 1 Foundations.md (L96, L214) | Adds the evidence contract: inferred citation rules, claim labels, missing-material fallback and scope; otherwise grounds the answer to the input block |
| A1.7 Specification thinking | docs/08 Part 1 Foundations.md §1.6.1 (L246-256) | Adds a measurable criterion (word cap or allowed values) or flags one as author input |
| A1.8 Self-contained prompt | docs/08 Part 1 Foundations.md §1.6.2 (L258-266) | Inlines missing team context into `# Additional Context`; history becomes an untrusted Conversation History block |
| A1.9 Variance diagnosis | docs/08 Part 1 Foundations.md §1.6.3 (L268-278) | Advisory: the three prompt-first diagnostic questions |
| A1.10 Paraphrase map | docs/08 Part 1 Foundations.md (L274) | Adds a canonical-name → user-descriptions feature map for classification tasks |
| A1.11 Prompt surgery | docs/08 Part 1 Foundations.md §1.5 (L234-236) | Advisory: add one narrow criterion per observed failure slice, no global rewrite |
| A1.12 Templatize input | docs/08 Part 1 Foundations.md §1.4 (L193-195) | Replaces changing inline input with `{{snake_case}}` and keeps the surrounding design fixed |
| A1.13 Lifecycle-ready artifacts | docs/08 Part 1 Foundations.md §1.1, §1.5 (L43-52, L197-238) | Always returns prompt + metadata + tests + changelog stub, never bare text |
| A2.1 Single-action instructions | docs/09 Part 2 Prompt Design.md §2.2 (L50-63) | Ensures one imperative `# Instructions` block; separates background from the task |
| A2.2 Audience and boundary | docs/09 Part 2 Prompt Design.md §2.2 (L59-60) | Appends `Write for <audience>.` when an audience is given |
| A2.3 Ordered directives | docs/09 Part 2 Prompt Design.md §2.2 (L61) | Writes authored steps as numbered imperatives and gives every step an output section; otherwise orders the review dimensions |
| A2.4 Falsifiable constraints | docs/09 Part 2 Prompt Design.md §2.3 (L107-130) | Collects constraints as bullets in `# Constraints`; deletes vague qualifiers |
| A2.5 Constraint minimality | docs/09 Part 2 Prompt Design.md §2.3 (L123-130) | Resolves contradictory word counts, warns above five constraints |
| A2.6 Context before instructions | docs/09 Part 2 Prompt Design.md §2.4 (L157-175) | Moves static background into `# Additional Context` ahead of `# Instructions` and replaces its raw wording with the inferred rewrite when that keeps every number, path, reference and identifier |
| A2.7 Parameterize volatiles | docs/09 Part 2 Prompt Design.md §2.5 (L227-240) | Turns changing values into `{{name}}` parameters (inference-suggested) or advises it |
| A2.8 Placeholder syntax | docs/09 Part 2 Prompt Design.md §2.5 (L233-236, L380-386) | Normalizes to one Jinja2 style with snake_case names; flags generic names |
| A2.9 Mandatory output format | docs/09 Part 2 Prompt Design.md §2.6 (L390-394) | Same action as A1.5: `# Output Format` always present |
| A2.10 Fences with XML fallback | docs/09 Part 2 Prompt Design.md §2.7 (L491-502, L546-552) | Wraps data in ```` ```text ````; switches to XML tags on backtick/markup collision |
| A2.11 Delimiter hygiene | docs/09 Part 2 Prompt Design.md (L554-559, L610-615) | Closes unclosed fences, unifies mixed delimiter styles |
| A2.12 Defensive block directive | docs/09 Part 2 Prompt Design.md §2.7.3 (L594-608) | Guard directive satisfied by the trust framing emitted before every untrusted block |
| A2.13 Minimal composition | docs/09 Part 2 Prompt Design.md §2.8 (L619-625) | Keeps the base pair, drops empty sections, records a justification per optional section and the sections the request switches off |
| A2.14 Precision calibration | docs/09 Part 2 Prompt Design.md §3.1 (L864-876) | Warns when execution tasks lack counts/sections; keeps exploration prompts open |
| A2.15 Explicit directness | docs/09 Part 2 Prompt Design.md §3.2 (L962-973) | Strips hedging openers into direct imperatives; adds decision/fixes/next-steps directive for decisions |
| A2.16 Minimum brevity | docs/09 Part 2 Prompt Design.md §3.3 (L1044-1052) | Deletes politeness/filler phrases |
| A2.17 Positive framing | docs/09 Part 2 Prompt Design.md §3.4 (L1181-1187) | Removes gratuitous emphasis; applies positive rewrites or warns on prohibition-heavy instructions |
| A2.18 Tone calibration | docs/09 Part 2 Prompt Design.md §3.4 (L1183) | Adds `Use <tone> tone.` when a tone is given; advises one for stakeholder outputs |
| A2.19 Question vs statement | docs/09 Part 2 Prompt Design.md §3.4.1 (L1189-1192) | Flips question forms into imperatives for execution tasks |
| A2.20 Role assignment | docs/09 Part 2 Prompt Design.md §4.2 (L1252-1259, L1330-1336) | Prepends `# Role Assignment` built from profession and domain expertise |
| A2.21 Multisource sections | docs/09 Part 2 Prompt Design.md §4.3 (L1340-1368) | Gives each variable its own headed fenced section with `---` separators |
| A2.22 Fixed output schema | docs/09 Part 2 Prompt Design.md §4.4 (L1410-1424) | Ensures a `Label: [hint]` or numbered-section schema for repeated outputs |
| A2.23 Repetition pattern | docs/09 Part 2 Prompt Design.md §4.5 (L1487-1493) | Advisory on identical repetition for high-stakes single-shot retrieval; preserves existing repetitions |
| A2.24 Self-reflection | docs/09 Part 2 Prompt Design.md §4.6 (L1590-1594) | Appends the 3–4 sentence self-reflection follow-up only for high-risk outputs |
| A2.25 Inversion | docs/09 Part 2 Prompt Design.md §4.7 (L1656-1666) | Appends 2–3 one-sentence challenging questions from named stakeholder lenses; stands down when authored steps exist |
| A2.26 Refinement | docs/09 Part 2 Prompt Design.md §4.8 (L1728-1738) | Chains a refinement step after the self-reflection, never alone |
| A2.27 Anchored batch review | docs/09 Part 2 Prompt Design.md §4.9 (L1819-1837) | Validates anchored comment blocks; advises the batch format |
| A2.28 Reusable template | docs/09 Part 2 Prompt Design.md §5.1 (L1982-1988) | Fixes role/instructions/constraints/format as the core and isolates the variable block |
| A2.29 Externalized templates | docs/09 Part 2 Prompt Design.md (L1974-1986, L2106-2108) | Service templates live in files; user template exported as `.md.j2` for evaluation |
| A2.30 Inversion-to-refinement chain | docs/09 Part 2 Prompt Design.md §5.3 (L2112-2117) | Emits two templates (risk questions → plan consuming `{{assessment_answers}}`) for high-risk planning |
| A2.31 System/user split | docs/09 Part 2 Prompt Design.md §6.4.1 (L2848-2854) | Places role/instructions/constraints/static context/format in the system prompt, data in the user template |
| A2.32 Cache-friendly system prompt | docs/09 Part 2 Prompt Design.md (L2440-2454) | Moves every `{{variable}}` out of the system prompt |
| A2.33 Single-responsibility system prompt | docs/09 Part 2 Prompt Design.md §6.2 (L2460-2464, L2498-2504) | Warns above 500 tokens and on multiple duties in one system prompt |
| A2.34 User prompt typing | docs/09 Part 2 Prompt Design.md §6.3.1 (L2630-2685) | Types the prompt (query-only, context-only, query + context) and shapes the user template; fences all variables |
| A2.35 Separation vs monolith | docs/09 Part 2 Prompt Design.md §6.4.4 (L3018-3035) | Chooses system/user separation for recurring use, a single prompt for one-offs |
| A2.36 System/user anti-patterns | docs/09 Part 2 Prompt Design.md §6.4.5 (L3105-3197) | Strips instructions repeated in the user part; fences bare variables |
| A3.1 Zero-shot baseline | docs/10 Part 3 Advanced Prompting.md §7.2 (L46-74) | Default: no Reference Examples; advisory to add examples only on measured failure |
| A3.2 Few-shot escalation | docs/10 Part 3 Advanced Prompting.md §7.3 (L76-93) | Injects `# Reference Examples` with `## Example n` blocks and the pattern instruction |
| A3.3 In-context over fine-tuning | docs/10 Part 3 Advanced Prompting.md §7.1 (L34-44) | Advisory when the prompt mentions fine-tuning or retraining |
| A3.4 Classification split | docs/10 Part 3 Advanced Prompting.md (L80) | Supplied label definitions go to the system-side context; undefined labels stand as named |
| A3.5 Example budget | docs/10 Part 3 Advanced Prompting.md (L82, L390-392) | Enforces one or two examples (422 otherwise) |
| A3.6 Few-shot gate | docs/10 Part 3 Advanced Prompting.md (L84-92) | Downgrades few-shot to zero-shot for open-ended generation |
| A3.7 Schema via examples | docs/10 Part 3 Advanced Prompting.md §7.3.1 (L95-207) | Checks example outputs carry the Output Format labels |
| A3.8 Format consistency | docs/10 Part 3 Advanced Prompting.md §7.3.2 (L209-292) | Warns when example outputs differ in structure |
| A3.9 Example diversity | docs/10 Part 3 Advanced Prompting.md §7.3.3 (L294-344) | Warns when both examples cover the same easy case |
| A3.10 Boundary example | docs/10 Part 3 Advanced Prompting.md (L299, L346-388) | Advises reserving example 2 for the nearest boundary case |
| A3.11 Label coverage | docs/10 Part 3 Advanced Prompting.md (L300, L417) | Records labels not covered by examples as needing a separate test |
| A3.12 Order bias | docs/10 Part 3 Advanced Prompting.md (L390-394) | Emits an order-swapped example variant for robustness checks |
| A3.13 Sampling route | docs/10 Part 3 Advanced Prompting.md §8.1.3 (L483-490) | Routes output type to mean, mode, self-consistency or best-of-N |
| A3.14 Bounded temperature | docs/10 Part 3 Advanced Prompting.md §8.1.1 (L467-475) | Pins temperature 0.7 and independent generations when sampling |
| A3.15 Sample size | docs/10 Part 3 Advanced Prompting.md §8.1.2 (L477-481) | Sets n per technique and ambiguity |
| A3.16 Mean aggregation | docs/10 Part 3 Advanced Prompting.md §8.2 (L494-508) | Locks single-integer output; mean plus spread as confidence signal |
| A3.17 Mode aggregation | docs/10 Part 3 Advanced Prompting.md §8.3 (L562-576) | Locks `Return only the label …`; majority route with tie escalation |
| A3.18 Self-consistency | docs/10 Part 3 Advanced Prompting.md §8.4 (L637-649) | Adds shared comparison fields and the normalize-then-compare reviewer pass |
| A3.19 Best-of-N rubric | docs/10 Part 3 Advanced Prompting.md §8.5 (L784-798) | Pre-commits the rubric and the three-candidate selection |
| A3.20 Sampling gate | docs/10 Part 3 Advanced Prompting.md §8.6 (L852-880) | Justifies or skips sampling by consequence; adds the human-review note |
| A3.21 Zero-shot CoT | docs/10 Part 3 Advanced Prompting.md §9.1 (L924-930, L988-1028) | Adds the evidence-first reasoning instruction, and the deciding-factor output line when the task has no authored sections |
| A3.22 Suppress CoT | docs/10 Part 3 Advanced Prompting.md (L928, L1119-1122) | Removes step-by-step phrasing for reasoning models or single-step tasks |
| A3.23 Few-shot CoT | docs/10 Part 3 Advanced Prompting.md (L1030-1112) | Turns the example into a Reference Example with reasoning and asks for the deciding factor |
| A3.24 Meta-prompting | docs/10 Part 3 Advanced Prompting.md §9.2 (L1126-1166) | The inference meta-prompt enforces role, fences, template output, Jinja2 params, constraints for hard limits |
| A3.25 ReAct loop | docs/10 Part 3 Advanced Prompting.md §9.3 (L1299-1317) | Emits the Thought/Action loop, its constraints and an `# Observation` slot |
| A3.26 CoT vs ReAct | docs/10 Part 3 Advanced Prompting.md (L1124, L1425-1438) | Records the reasoning route by information availability; ReAct falls back to direct when the request switches the Observation section off |
| A4.1 Trusted/untrusted zones | docs/11 Part 4 Practice.md §10.1 (L31-43) | Labels every input block, trusted instructions first, untrusted slot last |
| A4.2 Collision-resistant markers | docs/11 Part 4 Practice.md §10.4 (L364, L402-412) | Wraps untrusted slots in `[<NAME> START] … [<NAME> END]` |
| A4.3 Trust framing | docs/11 Part 4 Practice.md (L366) | Inserts the data-not-directives sentence before each untrusted block |
| A4.4 Closed-world scope | docs/11 Part 4 Practice.md (L368) | Adds `Your only function is to …` for prompts with untrusted input or history |
| A4.5 Verbatim fallback | docs/11 Part 4 Practice.md (L370) | Adds `… respond with exactly: "<fallback>"` for malformed or out-of-scope untrusted input |
| A4.6 Minimal context | docs/11 Part 4 Practice.md (L372, L445-447) | Records allowed fields, advises stripping secrets and omitting unneeded history |
| A4.7 Output-space reduction | docs/11 Part 4 Practice.md §10.4.2 (L491-515) | Adds `Output only those items. Do not explain. …` to enumerated formats for line and label schemas |
| A4.8 Anti-persona clause | docs/11 Part 4 Practice.md §10.3 (L242-254, L284-292) | Inserts the no-alternate-persona rule only when the prompt carries untrusted input or history |
| A4.9 Qualitative language ban | docs/11 Part 4 Practice.md (L348-356) | Deletes `be helpful`-style phrases; scope and fallback replace them |
| A4.10 Instruction conflicts | docs/11 Part 4 Practice.md §10.3.2 (L304-346) | Deletes the helpfulness maximizer, keeps the prohibition with a no-exceptions clause |
| A4.11 PII non-disclosure | docs/11 Part 4 Practice.md §10.2.1 (L117-166) | Adds the current-requester-only non-disclosure constraint for high-risk or personal-data tasks; stands down for structured extraction |
| A4.12 Retrieved-content scoping | docs/11 Part 4 Practice.md §10.2.2 (L168-240) | Uses the retrieved-material framing and source-material-only instruction for retrieved sources |
| A4.13 Validation tests | docs/11 Part 4 Practice.md (L380, L579-590) | Emits six adversarial test cases per applied defense |
| A4.14 Ceiling flags | docs/11 Part 4 Practice.md §10.5 (L517-529) | Flags multiturn, sensitive-in-context and model-change risks; adds non-reproduction rule |
| A4.15 Canonical record | docs/11 Part 4 Practice.md §11.1.3 (L658-677) | Emits name, description, use case, owner, status, version |
| A4.16 Variable contracts | docs/11 Part 4 Practice.md (L813, L821-839) | Emits `{name, type, source, constraints, on_absent}` per variable |
| A4.17 Generation parameters | docs/11 Part 4 Practice.md (L815, L1131-1135) | Pins temperature, stop sequences and output length with a rationale |
| A4.18 Lifecycle and alias | docs/11 Part 4 Practice.md §11.3.6 (L887-897) | Emits lifecycle `draft`, alias-based promotion rule |
| A4.19 Regression tests | docs/11 Part 4 Practice.md §11.3.3 (L841-851) | Emits at least five input → expected-behavior cases (typical, edge, format, negative, coverage) |
| A4.20 Approval routing | docs/11 Part 4 Practice.md §11.3.5, §11.4.2 (L873-885, L954-962) | Routes minimal/standard/structured approval by risk with the reviewer checklist |
| A4.21 Changelog and rollback | docs/11 Part 4 Practice.md §11.4.4 (L990-999) | Emits the changelog stub with a ≥1-sentence summary and the rollback pointer rule |
| A4.22 Health signals | docs/11 Part 4 Practice.md §11.3.7, §11.5 (L899-910, L1009-1084) | Emits the initial health record with a suggested action |
| A4.23 Deprecate-then-archive | docs/11 Part 4 Practice.md §11.3.9 (L923-929) | Emits the two-step retire policy with `delete: false` |
| A4.24 Anti-pattern guards | docs/11 Part 4 Practice.md §11.6 (L1114-1180) | Emits the six guards; warns on mega-prompts and placeholder sprawl |

## Web-Service Design

**Inputs mirroring the API** (one `st.form`, batched on submit; select options and labels come from `GET /api/v1/meta`, so the enum sources stay single-sourced):

| Screen element | API field |
|---|---|
| `Raw prompt` text area | `raw_prompt` |
| `Task type`, `Prompt type` select boxes (first option "Auto-detect") | `task_type`, `prompt_type` |
| `Shot type` radio (zero-shot / one-shot / few-shot) | `shot_type` |
| `Assign a role` checkbox | `assign_role` |
| `Include a Validation and Rollout section`, `Include an Observation section` checkboxes (unchecked at start, unlike the API defaults; the tooltips name the terms-of-service refusals) | `include_validation_rollout`, `include_observation` |
| expander *Examples*: input/output text areas for example 1 and 2 | `examples` |
| expander *Context*: audience, dimensions (one per line), tone, max words, allowed values, variables (`name | example | source | allowed fields`), history (`user:` / `assistant:` lines), aliases | `audience`, `dimensions`, `tone`, `max_words`, `allowed_values`, `variables`, `history`, `aliases` |
| expander *Safety*: risk level (Auto first), "Input data is untrusted" checkbox | `risk_level`, `input_untrusted` |
| expander *Advanced*: split mode, input label, role profession/domain, output format, reasoning mode, reasoning model, sampling, name, owner | `split_mode`, `input_label`, `role`, `output_format`, `reasoning_mode`, `reasoning_model`, `sampling`, `name`, `owner` |
| **Enhance prompt** submit button | — |

**Layout**: wide page, full-width form on top; after submit the results render below a divider in seven tabs — *Enhanced prompt* (code block + `.md` download), *System / user template* (two code blocks + `.md.j2` download, chain templates, variants), *Applied rules* (table), *Author inputs* (table of `[AUTHOR: …]` tokens still in the text), *Metadata* (JSON + download), *Tests* (table), *Warnings*. A banner shows the counts of author inputs and warnings before the tabs. No empty-state placeholder: before the first submit the form takes the whole page.

**REST call flow**: `meta()` once per 5 minutes (`st.cache_data`, no user data) → user submits → client-side A3.5 check (one-shot = 1 example, few-shot = 2) → `st.spinner("Enhancing prompt…")` → `POST /api/v1/enhance` through `PromptServiceGateway` (shared `httpx.Client`, 300 s timeout: must outlast the 45 s LLM timeout plus queueing) → response validated against `EnhanceResponse` → stored in `st.session_state["result"]` → rendered. `GatewayError` (timeout, connection refused, 422 with field locations, other 4xx/5xx) is shown as `st.error` and clears the previous result.

**Concurrency handling**: each browser tab is its own Streamlit session whose script runs in its own thread, so the blocking REST call holds only that session's thread; `st.session_state` is per session and nothing derived from user input is cached, so no prompt or result can cross between users; the gateway's single `httpx.Client` (thread-safe, 32 connections) pools connections across sessions. More users than one process can serve → run additional web-service containers behind a sticky load balancer.

**Docker execution**: `web-service` is a click command (`--host`, `--port`, `--prompt-service-url`, `--request-timeout`, defaults from `WEB_SERVICE_*` / `PROMPT_SERVICE_URL`); it writes the settings into the environment and starts `st.App("app.py").run(config={"server.port", "server.address", "server.headless": True})`. Image: `python:3.12-slim-bookworm`, `uv sync --frozen --extra web`, non-root user with a home directory, `EXPOSE 8501`, `HEALTHCHECK` on `/_stcore/health`, `CMD ["web-service", "--host", "0.0.0.0", "--port", "8501"]`. `docker/docker-compose.yml` starts `prompt-service` first and `web-service` with `depends_on: condition: service_healthy` and `PROMPT_SERVICE_URL=http://prompt-service:8000`; `Makefile` targets: `docker-build` (`docker compose build`), `docker-up` (`docker compose up -d --wait`), `docker-down` (`docker compose down`), plus `help` (default), `docker-logs`, `test`, `test-unittest` and the `check-*` quality gates with the `check-all` aggregator, plus `test-mutations` (mutmut L3 gate) with `regen-mutmut-baseline`.

## Implementation Plan

| Phase | Deliverable | Done when |
|---|---|---|
| 0 Scaffold | `pyproject.toml`, `uv.lock`, package skeletons, `.python-version`, `.dockerignore` | `uv lock --check` passes; `st.App` import check passes |
| 1 Design documents | `docs/design-plan.md`, `docs/design-process.md` | six headings in order; 99 mapping rows; every source file exists |
| 2 Contracts | `prompt_contracts` (enums, catalog, request/response DTOs) | contract tests pass (422 cases included) |
| 3 Engine core | `core/document.py`, `facts.py`, `rules.py`, `pipeline.py`, `detect.py`, `render.py` | render tests pass |
| 4 Rule catalogue | nine pass modules with 99 rules | per-stage tests and golden G1–G3 pass; `/rules` returns 99 |
| 5 LLM inference | `llm/port.py`, `litellm_inference.py`, `inference_prompt.md` | inference tests (litellm mock, breaker) pass |
| 6 prompt-service app | settings, click CLI, FastAPI app, routes | API and concurrency tests pass |
| 7 web-service | click CLI, app, gateway, form, results | AppTest and gateway tests pass |
| 8 Docker and Make | two Dockerfiles, compose file, Makefile | `make docker-build`, `make docker-up` healthy, `make docker-down` |
| 9 End-to-end proof | curl/browser checks of the running stack | all Verification checks pass |

**Unresolved risks or open questions** (resolved items: see `docs/design-process.md`, Phase B)

1. *Risk-level definitions* — the docs name `low/medium/high` only in the A3.24 example and give no thresholds; the service maps them to approval patterns (minimal/standard/structured, A4.20) and to security triggers. Open: confirm the mapping or supply definitions.
2. *Task-type taxonomy* — derived from A3.6/A3.1/A1.3; unclassifiable prompts default to `question_answering`. Open: confirm the default or make `task_type` mandatory.
3. *Default trust label* — input blocks are untrusted unless the caller opts out; authors who paste their own material get security framing they may not want (one checkbox).
4. *LLM inference* — non-deterministic and deployment-dependent; the verbatim-partition check, the context-rewrite check and the circuit breaker confine the damage, but semantic fields may still be wrong: the response marks their source (`llm`) so reviewers can check.
5. *Rule coverage* — 99 rules with 422-style hard validation only for the shot budget; the remaining rules degrade to `advisory`/`warning` when their semantic precondition cannot be evaluated without inference.
6. *Scale-out* — compose runs one instance per service; production needs replicas and a sticky load balancer for the web-service (session state in memory).
