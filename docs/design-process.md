# Design process — prompt-service and web-service

Record of the two-phase design (Phase A draft, Phase B inversion and finalisation) behind `docs/design-plan.md`. Every MCP call made during the design is listed with its input, its output and its influence.

## 1. Ordered steps

| # | Phase | Step | Reasoning |
|---|---|---|---|
| 1 | A | Inventory of the repo: `docs/advices.md` (644 lines, global contract + 99 advices A1.1–A4.24) and four source guides; repo is docs-only (greenfield). | The design must be grounded in the docs before any pattern is chosen. |
| 2 | A | Read `docs/advices.md` completely; four parallel read-only scouts read each guide completely (`08 Part 1 Foundations.md` 297 lines, `09 Part 2 Prompt Design.md` 3239, `10 Part 3 Advanced Prompting.md` 1469, `11 Part 4 Practice.md` 1210) and returned per advice: source section + lines, verbatim rule/detect/enhance, extra implementable detail, and a mechanical / mixed / semantic tag. | Advices are summaries; the transformation logic needs the source wording (section order, literal constraint sentences, thresholds). |
| 3 | A | Architecture-pattern MCP: catalog reads (`list_architecture_patterns`, `get_architecture_pattern`) and two `analyze_architecture` runs. | Select system and service architecture with tool evidence (calls 1–12). |
| 4 | A | Design-pattern MCP: catalog reads (`list_design_patterns`, `get_design_pattern`) and `analyze_design`. | Select implementation patterns with tool evidence (calls 13–28). |
| 5 | A | context7: resolve FastAPI, Streamlit, click; query bodies, concurrency, forms, entry points, env-var options (calls 29–32). | Interface and layout decisions must rest on current API facts. |
| 6 | A | Draft: REST contract (`/api/v1/enhance`, `/meta`, `/rules`, `/health`), enums derived from the docs, nine-stage rule pipeline, Streamlit form, Docker/compose/Makefile. | Derived from steps 1–5. |
| 7 | A | Two user decisions (asked early because they change everything downstream): engine = **hybrid** (deterministic rules + optional LLM inference), execution scope = **documents + implementation**. | Semantic advices need content a rule engine cannot invent; the scope decides whether the plan must be an implementation spec. |
| 8 | B | Inversion: list assumptions, missing information, risks, open questions (section 3). | Surfaces what the draft takes for granted. |
| 9 | B | Critique the draft against the constraints, revise, resolve or explicitly keep open each item (section 4). | Final plan: `docs/design-plan.md`. |

## 2. MCP tool calls

### architecture-pattern (`architecture-pattern-mcp`)

| # | Tool | Input | Output | Influence on the design |
|---|---|---|---|---|
| 1 | `list_architecture_patterns` | `{category: "structural"}` | 22 names: client-server, microservices, hexagonal, layered-monolith, modular-monolith, monolithic, microkernel-plugin, … | Candidate set for the system style. |
| 2 | `list_architecture_patterns` | `{category: "dataflow"}` | 17 names incl. pipe-and-filter | Shortlisted pipe-and-filter for the enhancement pipeline. |
| 3 | `list_architecture_patterns` | `{category: "ai_cognitive"}` | 5 names incl. rule-based-system, blackboard, reflection-architecture | Shortlisted rule-based-system for the advice rules. |
| 4 | `get_architecture_pattern` | `{name: "client-server"}` | Principles "Stateless Server", "Fail Fast on Invalid Input", "Version APIs from Day One"; benefits centralized logic, replicated servers; tradeoff latency per round trip; quality scalability 7, simplicity 8 | `/api/v1` prefix, stateless services, 422 validation, gateway timeout/error surface. |
| 5 | `get_architecture_pattern` | `{name: "microservices"}` | Benefits independent scaling/deployment, "API Contracts"; tradeoffs network latency, partial failures; anti-patterns "Shared libraries with domain logic", "Timeout ignorance", "Fallback fallacy" | Two images; shared kernel restricted to DTOs; explicit timeouts; circuit breaker for the LLM dependency. |
| 6 | `get_architecture_pattern` | `{name: "pipe-and-filter"}` | "Sequential data transformation workflows … decomposed into independent, reusable filters"; principles Statelessness, Well-defined Interfaces, Idempotency; anti-pattern stateful filters; maintainability 9 | `PromptDocument` as pipe payload, stateless passes, one module per stage. |
| 7 | `get_architecture_pattern` | `{name: "rule-based-system"}` | "explicit, auditable decision logic … explainability is mandatory"; components RuleBase / WorkingMemory / InferenceEngine / ExplanationModule; principle "Audit Trail Mandatory" | One rule (Detect = condition, Enhance = action) per advice; `applied_rules` firing log. |
| 8 | `get_architecture_pattern` | `{name: "hexagonal"}` | Isolated testability; tradeoffs "Initial complexity", "Over-engineering risk … for simple CRUD applications" | Only the port/adapter idea kept (LLM inference port); not selected. |
| 9 | `get_architecture_pattern` | `{name: "container-pattern"}` | "One artifact runs identically … identical in every environment"; keep the image minimal; anti-patterns `latest` tags, no limits | Two-stage images on a pinned base, non-root, compose with health gating. |
| 10 | `get_architecture_pattern` | `{name: "layered-monolith"}` | Presentation → Application → Domain → Infrastructure; simplicity 9 | Package layering `api/` → `core/` → `llm/`; not a headline pattern. |
| 11 | `analyze_architecture` | `{requirements: "Two Python services. A FastAPI prompt-service … ordered pipeline of stateless rule-based transformation passes … Docker compose … many simultaneous users", domain: "data-processing"}` | 15.9 s; `recommended_style: batch-processing`; selected batch-processing, pipe-and-filter (recommendation "Filter Granularity …"), compactor; strengths high scalability/maintainability | Confirmed pipe-and-filter; style rejected as a data-flow artefact of the domain slug → second run. |
| 12 | `analyze_architecture` | `{requirements: "Interactive request-response web system with two independently deployable Python services … Streamlit … synchronous HTTP … no messaging, no batch jobs", domain: "web-services"}` | 29.3 s; `recommended_style: static-content-hosting`; selected static-content-hosting (80.99), valet-key (74.64), client-server (69.57), responsive-design, model-view-controller; strengths scalability 7.8, performance 8.0 | client-server corroborated as a top-ranked candidate; hosting styles rejected (server-rendered UI); catalog selections kept. |

### design-pattern (`design-pattern-mcp`)

| # | Tool | Input | Output | Influence on the design |
|---|---|---|---|---|
| 13 | `list_design_patterns` | `{category: "behavior-selection", language: "python"}` | 44 names incl. strategy, rule-engine, template-method, dispatch-table | Shortlist. |
| 14 | `list_design_patterns` | `{category: "construction-composition", language: "python"}` | 67 names incl. pipeline, builder, functional-core-imperative-shell, registry | Shortlist. |
| 15 | `list_design_patterns` | `{category: "interaction-boundary", language: "python"}` | 58 names incl. data-transfer-object, gateway, shared-kernel, published-language | Shortlist. |
| 16 | `list_design_patterns` | `{category: "concurrency-resilience", language: "python"}` | 58 names incl. thread-pool, circuit-breaker, health-check-endpoint, timeout | Shortlist. |
| 17 | `get_design_pattern` | `{name: "pipeline"}` | "ordered sequence of named stages"; per-stage test/instrumentation seam; testability 8 | `STAGES` + `RULES` order, one test file per stage. |
| 18 | `get_design_pattern` | `{name: "strategy"}` | Tradeoffs "the conditional reappears in a factory", stateless sharing | Not selected: shot-type and split behaviour live inside rules. |
| 19 | `get_design_pattern` | `{name: "rule-engine"}` | "a run can report which rules matched"; tradeoff "No compile-time checking" | Rules as typed frozen dataclasses; firing log. |
| 20 | `get_design_pattern` | `{name: "data-transfer-object"}` | Explicit wire contract, separate request/response DTOs, prevents over-posting | `prompt_contracts` models with `extra="forbid"`. |
| 21 | `get_design_pattern` | `{name: "gateway"}` | Timeouts/mapping applied once; test double replaces the remote call | `PromptServiceGateway`, fake gateway in AppTests. |
| 22 | `get_design_pattern` | `{name: "circuit-breaker"}` | Counts failures, opens, fails fast instead of waiting for timeouts | `CircuitBreaker(3, 30 s)` around the LLM call. |
| 23 | `get_design_pattern` | `{name: "thread-pool"}` | Fixed reusable workers, bounded resources | `run_in_threadpool`, uvicorn workers. |
| 24 | `get_design_pattern` | `{name: "builder"}` | Tradeoff duplicates the product's field list | Not selected: the renderer is a pure function. |
| 25 | `get_design_pattern` | `{name: "functional-core-imperative-shell"}` | Pure core tested "without I/O or test doubles" | `core/` and `passes/` framework-free. |
| 26 | `get_design_pattern` | `{name: "shared-kernel"}` | "shared concepts have exactly one definition" | `prompt_contracts` shared by both services. |
| 27 | `get_design_pattern` | `{name: "health-check-endpoint"}` | Bounded functional checks returning a status code for probers | `/api/v1/health`, `/_stcore/health`, compose `service_healthy`. |
| 28 | `analyze_design` | `{description: "Python prompt-enhancement system. FastAPI prompt-service … ordered pipeline of rule-based passes (classify, structure, linguistic, pattern, type split, contextual, reliability, security, management); each advice … one rule … Streamlit web-service … Docker containers … click", architecture_style: "microservices", language: "python", paradigm: "oo"}` | First call returned nothing within 60 s (client abort); retry completed in 101 s: 4 decision parts (enhancement-pipeline-ordering, enhancement-rule-representation, prompt-enhancement-api, web-service-consumption), `is_fallback: false`, primary `dry-principle` for every part, alternatives rule-engine (fit 61.4), characterization-test, combinator-library, rule-of-three | "Express each knowledge once": shared implementations credited to both advice ids (A1.5/A2.9, A2.12/A4.3); structural patterns taken from the catalog reads. |

### context7 (`context7-mcp`)

| # | Tool | Input | Output | Influence on the design |
|---|---|---|---|---|
| 29 | `resolve-library-id` ×3 | `FastAPI`, `Streamlit`, `click` with the design question | `/websites/fastapi_tiangolo` (78.41), `/streamlit/docs` (72.96), `/websites/click_palletsprojects_en_stable` (80.31) | Library IDs for the queries. |
| 30 | `query-docs` | FastAPI: body/enum/response_model/422; concurrency (async vs def, workers, max_concurrency) | `response_model` on the decorator validates, filters and documents output; `RequestValidationError` → 422 `detail`; plain `def` endpoints run in the threadpool; `uvicorn --workers 4`; `Depends(..., max_concurrency=N)`: "a sixth call waits … Waiting doesn't use a worker thread … Each event loop and worker process also has its own limit" | DTO response models, 422 handling, threadpool offload, worker processes, in-flight cap without 503s. |
| 31 | `query-docs` | Streamlit: forms/layout/session state; threads; Docker; `App.run` | `st.form` batches widgets until `form_submit_button`; only the submit button may have a callback; `st.button`/`st.download_button` cannot be in a form; `st.tabs`, `st.expander`, `st.spinner`; "Script threads run page code for user sessions"; Docker `ENTRYPOINT ["streamlit","run",…,"--server.port=8501","--server.address=0.0.0.0"]`; `server.headless/address/port`; `st.App` (1.53.0) with `App.run(config={"server.port": …, "server.address": …})` | Two-column form layout with expanders, downloads outside the form, per-session concurrency argument, programmatic start from the click CLI. |
| 32 | `query-docs` | click: options, env vars, groups, entry points | `click.option(default, show_default, help)`, `envvar` reads the default from an environment variable, `click.group`, `[project.scripts] name = "pkg.mod:cli"`, "keep a plain function and wrap it with a thin command" | CLI of both services: plain `run()` + thin command, `envvar=` options, scripts in `pyproject.toml`. |

## 3. Phase B — inversion of the Phase A draft

**Assumptions**

| Id | Assumption | Resolution |
|---|---|---|
| A1 | "each other file holds full detail for one advice" (request wording) — actually four guides hold many advices each | Resolved: every enhancement maps to its guide file plus section and line range. |
| A2 | "prompt-type enumeration derived from ./docs" means the three user-prompt types of A2.34 | Resolved: `PromptType` = query-only, context-only, query + context (the only enumerated list in the docs). |
| A3 | A task-type taxonomy exists in the docs | Resolved as derived: `TaskType` from A3.6 (eligible/ineligible few-shot tasks), A3.1 (well-understood tasks), A1.3 (assessment tasks). |
| A4 | Risk levels are defined somewhere | Open (see O1): only `high, medium, low` of the A3.24 example exist; mapped to A4.20 approval patterns. |
| A5 | One-shot is a docs term | Resolved: not found; `one_shot` = 1 example, `few_shot` = 2 (A3.5 budget). |
| A6 | The services need persistence or authentication | Rejected: the docs' output is a `changelog_stub`; concurrent use needs statelessness, not storage. Stateless, no auth. |
| A7 | An LLM is required to enhance prompts | User decision: hybrid — deterministic rules always, optional OpenAI-compatible inference for semantic fields. |

**Missing information in ./docs**

| Id | Gap | Handling |
|---|---|---|
| M1 | No output-format content per task type (only examples) | Task-type templates with `[AUTHOR: …]` slots, request `output_format`, inference. |
| M2 | No risk-level definitions or thresholds | Default `medium`; mapping to approval/security triggers recorded as open. |
| M3 | No placement rule for conversation history (Part 3 has no `history` input) | Untrusted `# Conversation History` block last, plus the A4.6 warning to omit history unless required. |
| M4 | "Measured failure" (A3.1/A3.2) has no metric | Shot type is a request parameter; escalation stays a human decision. |
| M5 | Literal templates in `advices.md` (A2.2 "Target <level>…", A2.15 "Decide whether…", A2.20 bracket sentence) are not in the sources | Used as the advices' operationalization; source wording cited where it exists (e.g. A4.3 L366). |
| M6 | No default input-block heading | `# Target Input`, attested in Part 3 (L115). |
| M7 | No guidance which enum value an unclassifiable prompt gets | `question_answering` (A3.1 L66 "general knowledge questions"); open (O2). |

**Risks**

| Id | Risk | Mitigation in the plan |
|---|---|---|
| R1 | 99 rules are hard to keep consistent | One rule per advice in stage modules, registry test for exactly 99 ids, per-stage tests, golden cases. |
| R2 | LLM inference is non-deterministic and may paraphrase the partition | Verbatim-partition validation; unknown enum values drop to `None`; breaker; source tags (`llm`) in the response. |
| R3 | The raw prompt is untrusted input to the inference meta-prompt (injection) | The meta-prompt treats prompt and examples as data; inference output is only used as field values that pass validation. |
| R4 | Cross-user leakage through Streamlit caches | No `st.cache_*` on anything derived from user input; per-session state only. |
| R5 | Streamlit is one process | Session threads for concurrency; scale-out documented as replicas behind a sticky load balancer. |
| R6 | Semantic rules cannot fire without inference | They degrade to `advisory`/`warning`/`[AUTHOR: …]`; nothing is silently skipped. |

**Open questions**

| Id | Question | State |
|---|---|---|
| O1 | Confirm the risk-level → approval/security mapping or supply definitions | Open (default chosen). |
| O2 | Default task type for unclassifiable prompts, or make `task_type` mandatory | Open (default chosen). |
| O3 | Should A2.23 (identical repetition) apply automatically? | Resolved: advisory only; auto-applying doubles every high-risk prompt. |

## 4. Critique against the constraints and revision

| Constraint | Finding in the draft | Revision |
|---|---|---|
| Plan covers prompt-service, web-service and the REST contract | Draft had the service designs; the contract was implicit | Endpoints, request and response tables added to the plan. |
| Every enhancement type maps to its source file | Draft cited advice ids only | 99-row Enhancement Mapping with guide file and line ranges. |
| Each selected pattern has a one-sentence tool-based justification | Draft justified patterns from memory | Justifications rewritten from the `get_*` outputs; non-selected patterns documented here. |
| Only Python, FastAPI, Streamlit, click | Draft launched Streamlit via `streamlit run` | `st.App(...).run(config=…)` started from a click command (context7 31/32). |
| Interface definitions, component breakdown, file layout, no full implementation code | Draft mixed in code snippets | Design plan keeps signatures and literal templates; code lives in the execution plan. |
| Concurrency mechanism per service | Draft said "async" | prompt-service: workers × threadpool × `max_concurrency` cap; web-service: session threads × shared pooled client. |
| Docker images and Makefile with `docker-build`, `docker-up`, `docker-down` | Present | Kept; health-gated compose, self-documenting Makefile. |

Residual gaps kept open: O1 and O2 (section 3) and the risks R1–R6, which are mitigated, not eliminated.
