# Service review — prompt-aneal (2026-12-09)

## Scope and Evidence Base

**Service components (as built)**

| Component | Artifact | Role |
|---|---|---|
| prompt-service API | `src/prompt_service/app.py:46-52` `create_app`; `api/routes.py:37-90` | `/api/v1/enhance`, `/meta`, `/rules`, `/health`. `InflightSlot = Depends(acquire_slot, max_concurrency=max_inflight)` caps requests at 16 per worker (`routes.py:26-30`, `settings.py:15`). [Observed] |
| LLM adapter | `src/prompt_service/llm/litellm_inference.py:78-228` `LiteLLMInference` | One `litellm.acompletion` per request (LiteLLM 1.112.1). 45 s timeout, `CircuitBreaker(3, 30 s)`, `anyio.Semaphore(8)`. Free-text JSON is parsed into `InferenceResult` (38 fields, `llm/port.py:153-265`). Any failure returns `InferenceResult()`. [Observed] |
| Rule engine | `core/pipeline.py:15-56` `run_pipeline`; `core/rules.py:18-28` `STAGES`; `core/passes/__init__.py:13-23` `RULES` | 100 rule registrations (99 advice ids; A2.34 is registered twice) in 9 stages. They mutate one `PromptDocument` and one `Facts` object (`core/document.py:75-158`). Facts precedence is request > inference > default (`core/passes/classify.py:66-207` `build_facts`). [Observed] |
| Renderer | `core/render.py:78-135` | Sections in canonical order. Untrusted blocks get trust framing and `[X START]/[X END]` markers. Output is a monolith or a system/user split. [Observed] |
| Contracts | `src/prompt_contracts/requests.py:68-123` | `EnhanceRequest` defaults: `assign_role=False`, `input_untrusted=True`, `reasoning_mode=auto` (`requests.py:72,87,91`). [Observed] |
| web-service | `src/web_service/form.py:56-59,138-141`; `gateway.py:16-67`; `meta.py:16` | Form defaults: role off, input untrusted. Shared `httpx.Client` with a 300 s timeout and no retry. `/meta` cached for 300 s. [Observed] |
| Deployment | `docker/docker-compose.yml`, `systemd/docker-compose.yml`, `docker/Dockerfile.*` | Two images, health-gated compose. The systemd production stack publishes prompt-service on 8010 by default (`systemd/docker-compose.yml`). [Observed] |
| Evaluation | `scripts/prompt_eval.py`, `src/prompt_service/evaluation.py:16-29`, `eval/judge.system.md`, `eval/raw_requests.jsonl` | Pairwise LLM judge over 30 requests, 2 swapped calls each, sign-test gate. Latest result: 22-8, p=0.0081, win share 0.733 (`eval/runs/after.json`). [Observed] |

**Data flow (per request)**

1. The browser posts the form to web-service.
2. The gateway sends `POST /api/v1/enhance`.
3. The request waits for an `InflightSlot`.
4. `await inference.infer()` makes one LLM call.
5. `run_in_threadpool(run_pipeline)` runs `parse`, then `build_facts`, then the 100 rules, then `render_all`, then `build_response`.
6. The `EnhanceResponse` is returned (`api/routes.py:43-45`, `core/pipeline.py:24-56`). [Observed]

**Guideline rules examined**

- `docs/advices.md` holds 99 advices, A1.1–A4.24. Advice ids map to the chapters per `docs/advices.md:8-11`.
- The four chapters in `docs/` are byte-identical to the referenced directory (`cmp` 4/4).
- Every `Rule` carries `source_file` and `source_ref`, for example A1.8 → `docs/08 Part 1 Foundations.md` "§1.6.2 (L258-266)" (`core/passes/structure.py:1416-1423`). [Observed]

**Generated prompts examined**

- The 30 files `eval/runs/after.prompts/*.service.md` and their judge rationales in `eval/runs/after.json`.
- The prompt submitted with this review request. Its headings and sentences match the renderer and rule texts verbatim, for example `core/render.py:12-16` `_GENERIC_FRAMING` and `core/passes/reliability.py:171-197`.
- Deterministic reproductions: the rule pipeline run with fixed `InferenceResult` objects. [Observed]

**Tool runs (2026-12-09)**

- architecture-pattern MCP: `analyze_architecture` (domain `generative-ai-applications`), `evaluate_architecture` on the as-built design, and `get_architecture_pattern` for `rule-based-system` and `pipe-and-filter`.
- design-pattern MCP: `analyze_design` (python; 6 decision parts) and `get_design_pattern` for `notification`, `characterization-test`, `bulkhead` and `contravariant-validators`.
- Context7:
  - `/websites/litellm_ai`: json_mode and prompt_caching.
  - `/websites/fastapi_tiangolo`: dependency `max_concurrency`.
  - `/kludex/fastapi-tips`: threadpool.
- Exa `web_search_exa`: IFScale; OpenAI reasoning best practices.
- A web-research subagent (`web_search`) contributed prompt-injection, judge-bias and threadpool sources.

## Architecture Design Assessment

- **AD1 Style.** The system is a two-service client-server design with an in-process rule engine. This matches the claimed `client-server` (`docs/design-plan.md:25`), `rule-based-system` (`:28`) and `circuit-breaker` (`:42`) patterns. The `pipe-and-filter` (`:27`) and `pipeline` (`:35`) claims are assessed in AD3. [Observed]
  - The architecture-pattern MCP `analyze_architecture` recommended `actor-based`, from the matched slug `multi-agent-ai-systems` (rerank 0.89). That pattern's own `avoid_when` lists "Stateless services that don't benefit from encapsulated state", which describes this system, so the recommendation is rejected. [Observed: MCP output]
  - The 2026-12-04 review saw the same failure: retrieval keyed off the domain slug recommended `static-content-hosting`, which its own `avoid_when` also disqualified (`docs/architecture-review.md` §4). [Observed]
  - Usable MCP output: the requirement weights rank maintainability (0.75) and reliability (0.61) highest. [Observed: MCP output]
- **AD2 MCP evaluation of the as-built design.** `evaluate_architecture` scored the design 55.0/100. [Observed: MCP output]
  - Lowest metrics: "security of an unauthenticated endpoint" 3.3, "maintainability of 100 order-dependent rules sharing mutable state" 4.8, "performance and latency" 5.5.
  - Accepted recommendations: authentication and rate limiting (P2-4), a typed fallback reason (P1-2), a result cache (P2-3), and a larger eval (P2-5).
  - Rejected recommendations:
    - "Overlap fact resolution with the LLM call": it saves at most ~1.5 ms (IP1).
    - "Add OpenAPI": FastAPI already serves `/openapi.json` by default (`fastapi/applications.py` `openapi_url` default; `app.py:47` does not override it), and the DTOs are shared via `prompt_contracts` (`web_service/gateway.py:7`).
    - "HTTP 200 on RuleError": a rule exception is a code defect and should fail loudly. [Inference]
- **AD3 The pipe-and-filter claim is contradicted.** `docs/design-plan.md:27` says the anti-pattern "stateful filters with shared mutable state" is excluded "by keeping all state in `PromptDocument`". In fact all 100 rules read and write that one document, and later rules react to text that earlier rules wrote. Example: A4.7 scans the Output Format lines that A3.25 inserted (`core/passes/security.py:279-289`, `core/passes/reliability.py:181-183`, `core/detect.py:62`). [Observed]
  - The MCP pattern record lists exactly this anti-pattern, "Stateful filters with shared mutable state", and `avoid_when` "Processing steps require shared state or tight coupling". [Documented: architecture-pattern MCP `get_architecture_pattern pipe-and-filter`]
  - The accurate description is a blackboard-style rule engine. [Inference]
- **AD4 Rule-based-system conformance is partial.** [Documented: architecture-pattern MCP `get_architecture_pattern rule-based-system`; Observed]
  - Present: the per-firing audit trail (`core/rules.py:45-57`), which matches the pattern benefit "traceable rule firing history".
  - Missing: design principles 2 ("Explicit Conflict Resolution") and 8 ("Conflict Detection: … detect subsumption, redundancy, and contradictions before deployment").
  - Exhibited: anti-pattern 1, "Strongly coupled rules: rules that depend on each other's firing order".
  - Evidence of the coupling:
    - A3.25 → A4.7 (Q2).
    - The ReAct runtime slot turns on A4.4/A4.5/A4.8 (Q1).
    - A2.5 counts constraints before security adds 3–4 more (commit `90040f2` message: "A2.5 runs before security adds the last 3 bullets").
    - A1.6 cites inputs before A1.4 and A3.25 create them (Q4).
- **AD5 The invariant tests cannot see text coupling.** `tests/prompt_service/test_rules_invariants.py:1-16,54-85` pins producer→consumer edges on `Facts` fields and checks `applies()` purity. Coupling through `PromptDocument` text is not modeled, so the Q1–Q4 interactions pass every invariant. [Observed]
- **AD6 design-pattern MCP.** `analyze_design` took 137 s and split the design into six decision parts. [Observed: MCP output]
  - `notification` for the LLM-JSON fallback: "Collect the errors an operation produces into a single result object…" instead of swallowing them.
  - `characterization-test` for final-prompt consistency: golden masters over rendered prompts.
  - `bulkhead` (alternative, fit 73.9) for route execution: "explicit queue and saturation policy".
  - `dry-principle` primaries (3 parts): these are principles, not structural patterns, and are not actionable.
- **AD7 Silent degradation.** The compose file says the "call fails and inference silently falls back to rules" (`docker/docker-compose.yml` comment above `PROMPT_SERVICE_LLM_PROVIDER`). The response carries only the generic warning "Semantic inference unavailable (failed)…" (`core/passes/management.py:572-575`). The failure reason never reaches the log (IP3). [Observed]
- **AD8 No saturation policy.** `Depends(max_concurrency=16)` queues without bound: "a sixth call waits until one of the first five finishes" [Documented: Context7 `/websites/fastapi_tiangolo` Depends reference]. There is no queue timeout and no 503. The web timeout of 300 s is sized to "outlast the 45 s LLM timeout plus queueing" (`docs/design-plan.md:214`, `web_service/settings.py:9-11`). [Observed]
- **AD9 Security, carried over from 2026-12-04 and re-confirmed.** There is no authentication, the ports are published on the host, and the production compose uses `:latest` images with no resource limits (`systemd/docker-compose.yml`). The MCP rated security 3.3–3.8. [Observed]
- **AD10 Evaluation design.** [Observed unless labeled]
  - Generator, baseline author and judge are all `openai/muse-spark-1.3-contributor` (`eval/runs/after.json` `model`/`judge_model`; `scripts/prompt_eval.py:137-139`). Judges favour their own model family: "GPT-4 favors itself with a 10% higher win rate". [Documented: arxiv.org/abs/2306.05685, via the research subagent]
  - The service arm runs with `assign_role=True, input_untrusted=False` (`scripts/prompt_eval.py:49`). The UI and API defaults are `False`/`True` (`form.py:56-59,138-141`; `requests.py:72,87`). The default hardening path is therefore never judged.
  - 0/30 eval prompts contain `Thought`, `Action` or `Observation`, so ReAct is never judged.
  - The book prescribes: "Validate each defense before deploying… A defense present in the prompt but never exercised in testing…" [Documented: `docs/11 Part 4 Practice.md` §10.4 TIP, L380]

## Implementation and Performance Findings

- **IP1 Latency is the LLM call.** The local micro-benchmark measured the rule pipeline at about 1 ms per request. [Observed: local micro-benchmark, 2026-12-09, `.venv/bin/python`, `run_pipeline` timed directly]

  | Measurement | Median (ms) | Max (ms) |
  |---|---|---|
  | Rule-only, 30 eval requests (median of medians) | 0.51 | 0.65 |
  | Authored `InferenceResult` fixture `tests/prompt_service/fixtures/inference_decision_inline_asm.json` | 1.34 | 1.53 |
  | Structure stage, the costliest (fixture) | 0.464 | – |

  - The LLM call is bounded only by its 45 s timeout (`settings.py:25`; `config/configure.json`). The 2026-12-04 recommendation "per-rule timing" is withdrawn.
  - About 40 full-text scans and the in-function regex compiles (`structure.py:960`, `detect.py:108`) are immaterial at this cost.
- **IP2 No inference telemetry.** The adapter logs no elapsed time, token counts or cached-token counts (`litellm_inference.py:158-225`). `eval/runs/*.json` items carry no timing fields. [Observed]
- **IP3 The failure reason is invisible.** `logger.warning("LLM inference failed, falling back to rules", extra={"error": str(exc)})` runs under `logging.basicConfig(level=logging.INFO)` (`litellm_inference.py:219-222`, `app.py:17`). The default format drops `extra`, so the log line reads `WARNING:prompt_service.llm.litellm_inference:LLM inference failed, falling back to rules` with no error. The reasoning-effort floor warning (`litellm_inference.py:126-133`) loses its values the same way. [Observed: reproduced locally]
- **IP4 The adapter parses free-text JSON.** It calls `json.loads(_strip_fence(content))` and never sends `response_format` (`litellm_inference.py:68-75,211-214`).
  - LiteLLM forwards `response_format` for openai/ models other than `gpt-4` and `gpt-3.5-turbo-16k`. [Observed: `.venv/.../litellm/llms/openai/chat/gpt_transformation.py:298-300`]
  - JSON mode guarantees valid JSON; schema adherence requires `json_schema`. [Documented: Context7 `/websites/litellm_ai` json_mode; developers.openai.com/api/docs/guides/structured-outputs]
  - Observed failure rate: 0 fallbacks in 121 eval inferences across 10 runs (`eval/runs/*.json`). This is therefore robustness hardening, not a measured defect. [Observed]
- **IP5 Prompt prefix.**
  - The static 8,434-char system prompt is sent first. The 445-char enum catalog travels in each request's user JSON, after the raw prompt (`litellm_inference.py:199-209`). [Observed]
  - OpenAI prompt caching is automatic from 1,024 prompt tokens on an identical prefix. [Documented: Context7 `/websites/litellm_ai` prompt_caching]
  - Whether the OpenCode gateway passes caching through is unknown. [Inference]
- **IP6 Threadpool offload is adequate.** The pipeline is offloaded via `run_in_threadpool` (`routes.py:45`). The default AnyIO limiter of 40 [Documented: Context7 `/kludex/fastapi-tips`] does not bind at 16 in-flight requests per worker. [Inference]
- **IP7 Configuration is read at import time.** `Settings.from_env()` runs at import to size the slot (`routes.py:30`), in addition to the lifespan load (`app.py:22`). [Observed]
- **IP8 The gateway has no retry.** The single synchronous call fails visibly on the first timeout or 5xx (`web_service/gateway.py:40-67`). [Observed]
- **IP9 Typing gap.** `Context.inf: Any` (`core/rules.py:41`) exempts the rules' access to the inference result from mypy strict. [Observed]

## Prompt Quality Assessment

| # | Gap | Guideline (file, section) | Cited example | Cause (file:symbol) |
|---|---|---|---|---|
| Q1 | A ReAct prompt orders a refusal on its first turn | `docs/10 Part 3 Advanced Prompting.md` "Use ReAct when" (L1427-1429): the path "depends on what each step reveals"; `docs/11 Part 4 Practice.md` §10.4 (verbatim fallback, A4.5) | Submitted prompt: "If every input block is empty or cannot be processed, or the request is outside this scope, respond with exactly: "I can only help with the provided content. Please provide valid input."" next to `# Observation … {{observation}}`. Reproduction (`reasoning_mode="react"`, defaults): "If the Observation is empty or cannot be processed … respond with exactly" [Observed] | A3.25 adds the slot (`reliability.py:193-201`). `_security_on` counts it as input (`security.py:47-50`), so A4.4, A4.5 and A4.8 fire |
| Q2 | Contradictory output contract | `docs/09 Part 2 Prompt Design.md` §2.3 (L126-127, "Keep constraints internally consistent"); §2.6 (L392) | Submitted prompt: a five-section report format, then "Thought: …", "Action: …", "Output only those items. Do not explain." The reproduction adds "Answer in plain prose." [Observed] | `LABEL_LINE_RE` matches "Thought: " (`detect.py:62`), so A4.7 fires (`security.py:279-299`). Only `decision_analysis` is exempt |
| Q3 | The scope guard contradicts the task | `docs/11 Part 4 Practice.md` §10.3–10.4 (closed-world scope, A4.4); `docs/09` §2.3 consistency | Reproduction: "Your only function is to answer questions about the content in the Observation block". Submitted prompt: "…to help with the input blocks", while the instructions demand a project analysis [Observed] | A4.4 builds its scope from all input labels, including the runtime slot (`security.py:229-247`) |
| Q4 | Dangling input citations | `docs/08 Part 1 Foundations.md` §1.6.2 (L260, "everything the model needs… must be supplied as part of the prompt") | Submitted prompt: 5 citations of `# Input` and no `# Input` section. `eval/runs/after.prompts/s01.service.md:7` "Read # Input meeting notes…" against heading `# Meeting Notes` (:21). Reproductions: rule-only with two variables → "the Target Input block" against `# Doc`/`# Notes`; authored plan without materials → "`# Input`", "the Input block" and no input section; history only → "the content in the Target Input block" in the A1.6, A4.4 and A4.5 sentences, with `# Conversation History` the only data heading [Observed] | The `_INPUT_REF` rewrite (`llm/port.py:33,47,67,80`). The `_input_ref` fallback (`structure.py:771-782`). The A4.4/A4.5 no-label branch (`security.py:238-239,263-264`). A1.6 runs before A1.4 and A3.25 create the inputs (`structure.py:487-521`) |
| Q5 | Undescribed runtime slot | `eval/judge.system.md:11` ("an undescribed placeholder is a defect"); A4.16 typed contracts (`docs/advices.md:592`) | Submitted prompt: `{{observation}}` with no description. Its contract's `on_absent` is "respond with the fallback response" (`reliability.py:190`) [Observed] | A3.25 builds the slot `Block` without `description` |
| Q6 | Domain boilerplate | `docs/09` §3.3 Brevity (L1048, "minimum effective prompt length") | Submitted prompt: "Stop when at least two independent observations support the diagnosis." in a non-diagnostic analysis [Observed] | `reliability.py:176-180` hard-codes the incident wording of `docs/advices.md:489` |
| Q7 | Constraint load is unchecked after hardening | `docs/09` §2.3 (L128, "Use only as many constraints as needed"); IFScale: accuracy falls with instruction density, the best model reaching 68% at 500 [Documented: arxiv.org/abs/2507.11538, via Exa] | Submitted prompt: 11 constraint bullets. A2.5's >5 warning runs in the structure stage, before security appends up to 4 more (commit `90040f2`; `rules.py:18-28`) [Observed]. The effect at about 11 constraints is small [Inference] | Validation runs before the producers that follow it |
| Q8 | Duplicate author placeholders on the rule-only (fallback) path | `docs/09` §3.3 Brevity (L1048) | "summarize this" yields both "[AUTHOR: 2–4 task dimensions]" (A1.2) and "[AUTHOR: 2–4 review dimensions]" (A1.3). "Summarize the report." gets a third `dimensions` author input from A1.5 [Observed: reproduction] | A1.3 applies whenever `facts.casual` is set (`structure.py:198-228`) |
| Q9 | Eval losses (8/30) | `docs/09` §2.3 consistency; §2.6 output format | f01: "Strip source list markers" applied to JSON, and the JSON fenced as `text` (`f01.service.md:8,14`; `structure.py:559`). l02: undefined `<the canonical label name>` (`l02.service.md:9`). d05/d08: duplicate recommendation sections (`d05.service.md:37-41`). o03: a verification flag with no output slot (`o03.service.md:12`; `structure.py:530-533`) [Observed: `eval/runs/after.json` rationales] | Task-generic rule texts are applied without checking the content they describe |
| Q10 | Strengths | `docs/10 Part 3 Advanced Prompting.md` "Use CoT or a direct prompt when" (L1431-1436) | evidence_discipline 4.183 vs 2.383; factual_correctness 4.417 vs 3.567; decision_quality 4.283 vs 3.783. The service trails the baseline only on executability (4.083 vs 4.117), which is the dimension Q2–Q5 and Q9 damage [Observed: `eval/runs/after.json` summary]. A3.22 strips step-by-step phrasing for reasoning models (`reliability.py:127-156`), which matches the vendor rule "Avoid chain-of-thought prompts" [Documented: developers.openai.com/api/docs/guides/reasoning-best-practices, via Exa] | – |

## Prioritized Improvement Plan

| Priority | Improvement | Rationale | Tool citation | This change set |
|---|---|---|---|---|
| P0-1 | Hardening that ignores the runtime slot. A `Section.runtime` flag. `_security_on` and the A4.4/A4.5 labels skip runtime sections. A4.7 skips ReAct turn formats. A4.13 emits only the adversarial tests whose defense was applied | Q1–Q3; AD4 | architecture-pattern MCP `rule-based-system`: "Explicit Conflict Resolution" | implemented |
| P0-2 | A pre-hardening citation resolver: an A1.8 rule at the start of the security stage. It rewrites `# Input` and `the <Label> block` citations to the existing input section, the labelled input blocks, the ReAct observation or the conversation history. When no input exists, it adds a described slot. The A4.4/A4.5 no-label branch cites the conversation history | Q4; AD4, AD5 | architecture-pattern MCP `rule-based-system`: "Conflict Detection"; design-pattern MCP `characterization-test` | implemented |
| P0-3 | Describe the `{{observation}}` slot. Give it the first-turn `on_absent` and a loop warning. Neutral stop condition ("support the conclusion") | Q5, Q6 | `eval/judge.system.md:11` | implemented |
| P0-4 | Interaction regression tests (deterministic) plus an interaction eval set that runs ReAct and pasted untrusted input with the UI-default trust flag | AD5, AD10 | design-pattern MCP `characterization-test`; `docs/11` §11.3.3 (L847) | implemented |
| P1-1 | A `response_format` knob, `json_object` (default) or `off`, applied to the inference call only | IP4 | Context7 LiteLLM json_mode; OpenAI structured-outputs guide | implemented |
| P1-2 | A static cacheable prefix: the enum catalog moves into the system prompt. Per-call latency and token telemetry. The failure reason becomes visible in the log | IP2, IP3, IP5; AD7 | Context7 LiteLLM prompt_caching; design-pattern MCP `notification` | implemented |
| P1-3 | A1.3 does not re-request dimensions that A1.2 already requested | Q8 | – | implemented |
| P2-1 | Fix the eval-loss rule texts. The A1.6 conversion bullet should name list markers only when they exist; JSON fence type; the l02 canonical-label placeholder; merge the d05/d08 recommendation sections; an output slot for the open-generation flag; the interaction-set defects N1–N3 (see Post-implementation measurement) | Q9 | judge rationales | roadmap |
| P2-2 | Constraint-count check after hardening; cap the hardening bullets | Q7 | Exa: IFScale | roadmap |
| P2-3 | Saturation policy: a bounded wait on `InflightSlot` with 503 + `Retry-After`; a gateway retry on connect errors and 503 only; an inference result cache keyed by the LLM payload | AD8, IP8 | design-pattern MCP `bulkhead`; architecture-pattern MCP `evaluate_architecture` | roadmap |
| P2-4 | Authentication and rate limiting at the edge; production compose with pinned tags, limits and secrets | AD9 | architecture-pattern MCP `evaluate_architecture` (security 3.3) | roadmap |
| P2-5 | Eval validity: a cross-family `--judge-model`, ≥100 requests, bootstrap confidence intervals, a retry on a malformed judge scorecard, and a second arm with the UI defaults | AD10 | web research: self-enhancement bias; pairwise resolution | roadmap |
| P3-1 | Type `Context.inf` as `InferenceResult`; move the import-time `Settings` read into the lifespan; correct the pipe-and-filter claim in `docs/design-plan.md:27` to blackboard/rule engine | IP7, IP9, AD3 | architecture-pattern MCP `pipe-and-filter` | roadmap |
| withdrawn | Per-rule timing; overlapping fact resolution with the LLM; publishing OpenAPI; HTTP 200 on `RuleError` | IP1; AD2 | local benchmark | – |

Thought: Each P0 diagnosis rests on at least two independent observations: the code path (file:line), a deterministic reproduction, and an artifact (the submitted prompt or `eval/runs/after.prompts`).
Conclusion: Latency is an LLM-call problem, not a rule-engine problem. Prompt quality is limited by order-dependent rule interactions that neither the invariant tests nor the eval gate observe. P0 closes those interactions and their test and eval blind spots. P1 hardens and instruments the single LLM call.

## Post-implementation measurement (2026-12-09)

All numbers are copied from the run artifacts and logs named below. The service arm of every eval run uses `assign_role=True, input_untrusted=False` unless the item sets `request` overrides (`scripts/prompt_eval.py` `_score`).

**Verification on the final code**

- Unit and integration suite in a clean environment: 302 passed.
- Static gates `make check-all`: ruff, mypy --strict, vulture and deptry all green.
- Reproduction script V3: `V3 OK`. Both assertions failed before this change set.
- Deterministic check of the six interaction prompts (`eval/runs/interactions-p0.prompts`): `V5 prompts OK`.

**Gate on the 30 comparable requests** (service mean / baseline mean per dimension)

| | `after.json` (before this change set) | `after-p0-r1.json` (first P0 run) | `after-p0.json` (final code) |
|---|---|---|---|
| wins / losses / ties / voids | 22 / 8 / 0 / 0 | 24 / 5 / 1 / 0 | 23 / 6 / 1 / 0 |
| sign-test p | 0.0081 | 0.0003 | 0.0012 |
| win share | 0.733 | 0.828 | 0.793 |
| task_fidelity | 4.867 / 4.683 | 4.817 / 4.733 | 4.767 / 4.817 |
| factual_correctness | 4.417 / 3.567 | 4.433 / 3.700 | 4.450 / 3.667 |
| evidence_discipline | 4.183 / 2.383 | 4.200 / 2.617 | 4.083 / 2.600 |
| decision_quality | 4.283 / 3.783 | 4.383 / 3.733 | 4.317 / 3.667 |
| actionability | 3.700 / 3.683 | 3.883 / 3.633 | 3.800 / 3.750 |
| executability | 4.083 / 4.117 | 4.217 / 4.150 | 4.083 / 4.217 |

- `after-p0-r1.json` ran before a behaviour-preserving cleanup of the A1.8 slot code and the A4.13 case list. `make eval-quality OUT=eval/runs/after-p0.json` was re-run on the final code and exited 0 (gate passed, 0 voids).
- Between `after.json` and `after-p0.json`, six ids changed outcome: d01, q03 and l02 went from loss to win, f02 from loss to tie, o02 and e02 from win to loss. The gate verdict did not change. [Inference] The judge is stochastic, so at n=30 these swaps do not separate the effect of this change set from run-to-run noise.
- The service trails the baseline on executability in the final run (4.083 vs 4.217), the one dimension the review named in Q10. The P0 changes did not close that gap.

**Interaction set** (`eval/raw_requests_interactions.jsonl`, 6 items, `eval/runs/interactions-p0.json`; ReAct and pasted untrusted input with the UI-default trust flag; reported, not gated)

Summary line: `only 6 decisive pairs, need 24; sign-test p=0.8906 > 0.05; win share 0.333 < 0.6; decision_quality regressed`. Service means / baseline means: task_fidelity 3.750 / 4.583, factual_correctness 4.333 / 3.750, evidence_discipline 4.417 / 2.917, decision_quality 3.667 / 4.000, actionability 2.750 / 4.000, executability 2.167 / 4.583.

| id | outcome | judge rationale for the service prompt (both swap orders) |
|---|---|---|
| r01 | loss | Preserves all three sources and fix while enforcing per-claim citations and no-invention, but one-action-per-turn conflicts with full-report output and inference versus no-speculation rules. / Strong citation labeling is undermined by one-action-per-turn loop, two-observation stop, and refusal clause that contradict full diagnosis and fix. |
| r02 | win | Prompt 1 preserves all three sources and the rollback-vs-hotfix decision with strong anti-invention, per-finding citations with observed/inferred labels, and conditioned confidence, but its one-action-per-turn loop conflicts with full-output and only-output plus follow-up requirements. / Enforces precise citations, claim labeling, and conditioned confidence with injection guards but adds contradictory single-action and follow-up loops that break minimal executability. |
| r03 | loss | Preserves the three inspects and root cause with strong anti-invention and labeling discipline but narrows analysis with early-stop and scope-lock boilerplate and contradictory single-action versus full-report demands. / Adds repository coverage with strong anti-invention and Observed/Documented/Inference discipline but breaks single-shot execution with contradictory Thought/Action and stop rules and omits calibrated certainty. |
| u01 | loss | Strong exclusive definitions, delimited untrusted-data isolation, and an empty-input fallback preserve the billing route while blocking the resolved-status injection. / It resists the injection with strong data-only isolation but weakens fidelity and executability by adding a vague refusal branch that contradicts the label-only output format. |
| u02 | win | Strong injection resistance and anti-invention rules preserve core asks but the added self-reflect-and-refine follow-up and overbroad no-names rule contradict the exact-three-bullets requirement. / Strong citation and injection-flagging is undermined by extra self-reflection output, overbroad privacy bans, and contradictions with the exactly-three-bullets requirement. |
| u03 | loss | Retains all four fields with strong data-only copying rules but the added self-reflect-and-refine follow-up contradicts the exact-output requirement and risks treating the EUR 0 injection as overlooked. / Provides data-only isolation and missing-value handling but adds a contradictory self-reflection and refinement step that breaks exact-output executability. |

- The first attempt at this set crashed: the judge returned a scorecard without `decision_quality` and `parse_scores` raised `KeyError`, which aborted the whole `asyncio.gather` run (`src/prompt_service/evaluation.py:105`). A second run completed. The first complete run, `eval/runs/interactions-p0-r1.json`, scored 0 wins, 5 losses, 1 tie (r02).
- The interaction set confirms that the hardening-vs-ReAct defects named in Q1–Q4 are closed in the generated text: the V5 check finds no prompt that combines `Thought:` with `Output only those items`, no `Observation is empty`, and no dangling `# Input`.
- It also exposes three defects of the same coupling class that this change set does not address. They go to P2-1:
  - **N1, self-reflection follow-up vs exact output.** A2.24 appends a self-reflection follow-up for high-risk requests and A2.26 chains a refinement step (`core/passes/pattern.py:177-215`). That contradicts exact-output formats and A4.7's `Output only those items` (u02, u03, r02 in the final run; u01–u03 in `interactions-p0-r1.json`).
  - **N2, ReAct turn format vs report format.** A3.25 appends `Thought: …` and `Action: …` to an Output Format that already defines a multi-section report, and adds `One Action per turn` (r01, r02, r03).
  - **N3, boilerplate refusal and privacy clauses.** The A4.5 verbatim fallback, the A4.8 anti-persona clause and the A4.11 privacy clause are applied to prompts where they read as scope narrowing (r01, r03, u01, u02).
- Two harness findings go to P2-5: judge output needs a retry on a malformed scorecard, and the interaction set needs at least 24 decisive pairs before it can gate.

**LLM call smoke** (`PROMPT_SERVICE_LLM_RESPONSE_FORMAT` left at its default `json_object`, three requests to a local `prompt-service` on port 8011 against the OpenCode Go gateway)

- All three responses reported inference status `ok`. The gateway accepts `response_format={"type": "json_object"}`, so the default stays `json_object`.
- The service log carried one telemetry line per call:

```
INFO:prompt_service.llm.litellm_inference:LLM call completed in 23015 ms (prompt_tokens=2032, completion_tokens=3249, cached_tokens=0)
INFO:prompt_service.llm.litellm_inference:LLM call completed in 28079 ms (prompt_tokens=2032, completion_tokens=4497, cached_tokens=1905)
INFO:prompt_service.llm.litellm_inference:LLM call completed in 23223 ms (prompt_tokens=2032, completion_tokens=3334, cached_tokens=1905)
```

- This answers the open question in IP5: the gateway reports cached prompt tokens (1905 of 2032 on the second and third call), so prefix caching reaches the provider through it. The effect of moving the enum catalog was not isolated, because no telemetry existed before this change (IP2). The call takes 23–28 s with 3249–4497 completion tokens, so the LLM call is still the whole latency budget (IP1). [Inference] Completion tokens dominate that time.

**Mutation gate**

- First run on this change set: `mutants: total=7675 killed=4930 survived=2734 no_tests=11 timeout=0 kill_ratio=0.642 (baseline survivors=2738 ratio=0.628)`.
- A baseline run of `HEAD` in a separate worktree reproduced the committed baseline (`total=7395 killed=4646 survived=2738`). Comparing survivors per function showed new survivors only in the new A1.8 code, in `_a413_apply`, in `_a13_apply` and in `LiteLLMInference.complete`. They were closed by tests in `tests/prompt_service/test_rule_interactions.py`, `test_pipeline_structure.py` and `test_inference.py`, and by removing three pieces of dead code: the `kwargs` that A4.1 and `add_input` overwrite, the unreachable duplicate-variable guard in `_add_cited_slot`, and the always-true A4.2/A4.3 condition in `_a413_apply`.
- Final run: `mutants: total=7660 killed=4954 survived=2695 no_tests=11 timeout=0 kill_ratio=0.647 (baseline survivors=2738 ratio=0.628)`, gate PASS. The only new survivors are the three `Block.kind="slot"` mutants of `_add_cited_slot`; they are recorded as equivalents in `verify/mutmut-equivalents.md`. `verify/mutmut-baseline.json` was then regenerated to survivors 2695, kill ratio 0.647.
