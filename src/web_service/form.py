"""Enhance form mirroring every API parameter."""

from typing import Any

import streamlit as st

from prompt_contracts.catalog import EnumInfo
from prompt_contracts.responses import MetaResponse

_A35_ERROR = "A3.5: one-shot takes exactly 1 example, few-shot exactly 2 (docs/10 Part 3 Advanced Prompting.md L82)"


def _label(info: EnumInfo) -> str:
    return f"{info.label} ({info.value})"


def _auto_select(label: str, infos: list[EnumInfo], key: str, help: str) -> str | None:
    options = ["Auto-detect", *[_label(i) for i in infos]]
    choice = st.selectbox(label, options, key=key, help=help)
    if choice == "Auto-detect":
        return None
    return infos[options.index(choice) - 1].value


def render_form(meta: MetaResponse) -> tuple[dict[str, Any] | None, bool]:
    with st.form("enhance_form"):
        raw_prompt = st.text_area(
            "Raw prompt",
            height=180,
            max_chars=20000,
            key="raw_prompt",
            help="Your draft prompt (1–20000 chars, required). The pipeline classifies it, splits task from data, and rebuilds it with Instructions, Output Format and only the justified Context/Constraints/Inputs sections (A1.1, A2.1). With an LLM configured, the Additional Context text is reworded too (A2.6).",
        )
        type_col, prompt_col = st.columns(2)
        with type_col:
            task_type = _auto_select(
                "Task type",
                meta.task_types,
                "task_type",
                help="What the prompt asks for. Selects the output-format template (A1.5), the review dimensions for summaries/assessments (A1.3), the paraphrase map for classification (A1.10) and few-shot eligibility (A3.6). Auto-detect uses heuristics or LLM inference.",
            )
        with prompt_col:
            prompt_type = _auto_select(
                "Prompt type",
                meta.prompt_types,
                "prompt_type",
                help="Shape of the user message: query only (Type 1), context only (Type 2), or query + context (Type 3). Controls how the user template is shaped and which blocks get fenced (A2.34). Auto-detect infers it from variables and history.",
            )
        shot_type = st.radio(
            "Shot type",
            [i.value for i in meta.shot_types],
            horizontal=True,
            key="shot_type",
            help="Zero-shot = no examples, the default baseline (A3.1). One-/few-shot injects a # Reference Examples section with the pattern instruction (A3.2); the 1-or-2 example budget is enforced (A3.5) and few-shot is downgraded to zero-shot for open-ended generation (A3.6).",
        )
        assign_role = st.checkbox(
            "Assign a role (A2.20)",
            value=False,
            key="assign_role",
            help="Prepends a # Role Assignment section built from the role profession and domain fields under Advanced (A2.20).",
        )
        # Opt-in here, unlike the API defaults: some models refuse prompts with these parts.
        include_validation_rollout = st.checkbox(
            "Include a Validation and Rollout section",
            value=False,
            key="include_validation_rollout",
            help="Lets a plan end with a validation and rollout step and its ## Validation and Rollout section (A2.3, A1.5). Some LLMs (Anthropic's, for example) can take this part for a violation of their terms of service and stop working: leave it unchecked when the prompt goes to such a model. Unchecked, the enhancer adds no such step or section; validation or a rollout that your raw prompt itself asks for stays in the plan.",
        )
        include_observation = st.checkbox(
            "Include an Observation section (A3.25)",
            value=False,
            key="include_observation",
            help="Lets the prompt use the ReAct loop (Thought / Action / # Observation) when the reasoning mode is react or auto-detection picks it (A3.25). Some LLMs (Anthropic's, for example) can take this part for a violation of their terms of service, an attempt to extract their reasoning, and stop working: leave it unchecked when the prompt goes to such a model. Unchecked, the whole loop is left out and react falls back to direct.",
        )
        with st.expander("Examples (one-shot: 1, few-shot: 2 — A3.5 budget)"):
            ex1_in = st.text_area(
                "Example 1 input",
                height=90,
                key="ex1_in",
                help="First demonstration input. Rendered as ## Example 1 with the pattern instruction (A3.2). Required for one-shot and few-shot (A3.5).",
            )
            ex1_out = st.text_area(
                "Example 1 output",
                height=90,
                key="ex1_out",
                help="First demonstration output. Checked against the Output Format labels (A3.7) and for structural consistency with example 2 (A3.8).",
            )
            ex2_in = st.text_area(
                "Example 2 input",
                height=90,
                key="ex2_in",
                help="Second demonstration input (few-shot only). Reserve it for the nearest boundary case (A3.10); same-easy-case pairs trigger a diversity warning (A3.9). Enables the order-swapped robustness variant (A3.12).",
            )
            ex2_out = st.text_area(
                "Example 2 output",
                height=90,
                key="ex2_out",
                help="Second demonstration output (few-shot only). Same schema and consistency checks as example 1 (A3.7, A3.8).",
            )
        with st.expander("Context"):
            audience = st.text_input(
                "Audience",
                key="audience",
                help="Who the output is written for. Appends 'Write for <audience>.' to the instructions (A2.2).",
            )
            dimensions_raw = st.text_area(
                "Dimensions (one per line)",
                key="dimensions",
                help="2–4 review dimensions, one per line. Inserted as an ordered 'Cover in order:' list for summary/assessment tasks (A1.3, A2.3); a casual prompt without dimensions flags them as author input (A1.2).",
            )
            tone = st.text_input(
                "Tone",
                key="tone",
                help="Desired voice (e.g. formal, friendly). Adds 'Use <tone> tone.' (A2.18); stakeholder outputs without a tone get an advisory.",
            )
            max_words = st.number_input(
                "Max words (0 = unset)",
                min_value=0,
                max_value=20000,
                value=0,
                key="max_words",
                help="Word cap for the output. Becomes a measurable constraint bullet (A1.7, A2.4); contradictory caps are resolved and more than five constraints trigger a warning (A2.5). 0 leaves it unset.",
            )
            allowed_raw = st.text_area(
                "Allowed values (one per line)",
                key="allowed_values",
                help="Permitted labels or values, one per line. Becomes a measurable criterion (A1.7), locks single-label output for voting (A3.17) and narrows enumerated formats (A4.7); labels missing from the examples need a separate test (A3.11).",
            )
            variables_raw = st.text_area(
                "Variables (name | example value | source | allowed fields, comma-separated; one per line)",
                key="variables",
                help="Template parameters, one per line as 'name | example value | source | allowed fields'. Each becomes a {{snake_case}} placeholder (A2.7, A2.8) with its own headed fenced section (A2.21) and a contract entry in metadata (A4.16). Allowed fields are recorded so secrets can be stripped (A4.6).",
            )
            history_raw = st.text_area(
                "History (user: … / assistant: …; one per line)",
                key="history",
                help="Prior turns, one per line as 'user: …' or 'assistant: …'. Inlined as an untrusted Conversation History block (A1.8); unneeded history is flagged for removal (A4.6).",
            )
            aliases_raw = st.text_area(
                "Aliases (canonical | description; description; one per line)",
                key="aliases",
                help="Paraphrase map, one per line as 'canonical | description; description'. Adds a canonical-name → user-phrasings map for classification tasks (A1.10) and feeds the lifecycle promotion rule (A4.18).",
            )
        with st.expander("Safety"):
            risk_level = _auto_select(
                "Risk level",
                meta.risk_levels,
                "risk_level",
                help="Consequence of a wrong answer. Routes approval (minimal/standard/structured, A4.20) and ceiling flags (A4.14), and triggers the non-disclosure constraint (A4.11), the self-reflection follow-up (A2.24) and the risk→plan chain templates (A2.30). Auto behaves as medium.",
            )
            input_untrusted = st.checkbox(
                "Input data is untrusted (end-user or external)",
                value=True,
                key="input_untrusted",
                help="Trust label of every input block (A4.1). Untrusted blocks are fenced last with a trust-framing sentence (A4.3), [LABEL START]/[LABEL END] markers (A4.2) and a guard directive (A2.12). Uncheck only for your own material.",
            )
        with st.expander("Advanced"):
            split_mode = st.selectbox(
                "Split mode",
                [i.value for i in meta.split_modes],
                key="split_mode",
                help="Auto = system/user split for recurring templates, single prompt for one-offs (A2.35). Split places role/instructions/constraints/format in the system prompt and data in the user template (A2.31), keeps variables out of the system prompt (A2.32) and strips repeated instructions (A2.36).",
            )
            input_label = st.text_input(
                "Input label",
                key="input_label",
                help="Heading for the main input block (A1.4). Defaults to 'Target Input'; also used in the trust markers and the grounding sentence.",
            )
            role_profession = st.text_input(
                "Role profession",
                key="role_profession",
                help="Profession for the # Role Assignment line, e.g. 'senior analyst'. Used only when 'Assign a role' is checked (A2.20).",
            )
            role_domain = st.text_input(
                "Role domain",
                key="role_domain",
                help="Domain for the # Role Assignment line, e.g. 'clinical trials'. Used only when 'Assign a role' is checked (A2.20).",
            )
            output_format = st.text_area(
                "Output format",
                height=90,
                key="output_format",
                help="Explicit output shape, used verbatim as the # Output Format section (A1.5, A2.9). Without it a task-type schema is generated (A2.22); example outputs are checked against its labels (A3.7).",
            )
            reasoning_mode = st.selectbox(
                "Reasoning mode",
                [i.value for i in meta.reasoning_modes],
                key="reasoning_mode",
                help="Auto routes by information availability (A3.26). CoT adds step-by-step instructions (A3.21, A3.23), Direct strips them (A3.22), ReAct emits the Thought/Action loop with an # Observation slot (A3.25); check 'Include an Observation section' as well, otherwise react falls back to direct.",
            )
            reasoning_model = st.checkbox(
                "Reasoning model",
                value=False,
                key="reasoning_model",
                help="The target is a reasoning model (o1/R1-style). Removes step-by-step phrasing the model does not need (A3.22).",
            )
            sampling_choice = st.selectbox(
                "Sampling",
                ["auto", "on", "off"],
                key="sampling",
                help="Auto justifies sampling by consequence, on forces it, off skips it (A3.20). Sampling pins temperature 0.7 with independent generations (A3.14), sets n (A3.15) and the aggregation route: mean, mode, self-consistency or best-of-N (A3.13–A3.19).",
            )
            name = st.text_input(
                "Name",
                key="name",
                help="Prompt slug [a-z0-9-] for the canonical record (A4.15); also names the downloaded .md/.j2/.json files.",
            )
            owner = st.text_input(
                "Owner",
                key="owner",
                help="Owner recorded in the canonical record (A4.15) and the changelog stub (A4.21).",
            )
        submitted = st.form_submit_button("Enhance prompt", type="primary")
    if not submitted:
        return None, False
    examples = []
    for ex_in, ex_out in ((ex1_in, ex1_out), (ex2_in, ex2_out)):
        if ex_in.strip():
            examples.append({"input": ex_in, "output": ex_out})
    if shot_type == "one_shot" and len(examples) != 1:
        st.error(_A35_ERROR)
        return None, False
    if shot_type == "few_shot" and len(examples) != 2:
        st.error(_A35_ERROR)
        return None, False
    if shot_type == "zero_shot" and examples:
        st.info("Examples ignored for zero-shot (A3.1)")
        examples = []
    payload: dict[str, Any] = {
        "raw_prompt": raw_prompt,
        "assign_role": assign_role,
        "shot_type": shot_type,
        "input_untrusted": input_untrusted,
        "include_validation_rollout": include_validation_rollout,
        "include_observation": include_observation,
        "split_mode": split_mode,
        "reasoning_mode": reasoning_mode,
        "reasoning_model": reasoning_model,
    }
    if task_type is not None:
        payload["task_type"] = task_type
    if prompt_type is not None:
        payload["prompt_type"] = prompt_type
    if examples:
        payload["examples"] = examples
    if audience.strip():
        payload["audience"] = audience.strip()
    dimensions = [line.strip() for line in dimensions_raw.splitlines() if line.strip()]
    if dimensions:
        payload["dimensions"] = dimensions
    if tone.strip():
        payload["tone"] = tone.strip()
    if max_words:
        payload["max_words"] = int(max_words)
    allowed_values = [line.strip() for line in allowed_raw.splitlines() if line.strip()]
    if allowed_values:
        payload["allowed_values"] = allowed_values
    variables = _parse_variables(variables_raw)
    if variables:
        payload["variables"] = variables
    history = _parse_history(history_raw)
    if history:
        payload["history"] = history
    aliases = _parse_aliases(aliases_raw)
    if aliases:
        payload["aliases"] = aliases
    if risk_level is not None:
        payload["risk_level"] = risk_level
    if input_label.strip():
        payload["input_label"] = input_label.strip()
    role = {
        key: value.strip()
        for key, value in (
            ("profession", role_profession),
            ("domain", role_domain),
        )
        if value.strip()
    }
    if role:
        payload["role"] = role
    if output_format.strip():
        payload["output_format"] = output_format.strip()
    if sampling_choice == "on":
        payload["sampling"] = True
    elif sampling_choice == "off":
        payload["sampling"] = False
    if name.strip():
        payload["name"] = name.strip()
    if owner.strip():
        payload["owner"] = owner.strip()
    return payload, True


def _parse_variables(raw: str) -> list[dict[str, Any]]:
    variables = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split("|")]
        entry: dict[str, Any] = {"name": parts[0]}
        if len(parts) > 1 and parts[1]:
            entry["example_value"] = parts[1]
        if len(parts) > 2 and parts[2]:
            entry["source"] = parts[2]
        if len(parts) > 3 and parts[3]:
            entry["allowed_fields"] = [
                f.strip() for f in parts[3].split(",") if f.strip()
            ]
        variables.append(entry)
    return variables


def _parse_history(raw: str) -> list[dict[str, Any]]:
    messages = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        role, _, content = line.partition(":")
        role = role.strip()
        if role not in ("user", "assistant", "system"):
            continue
        messages.append({"role": role, "content": content.strip()})
    return messages


def _parse_aliases(raw: str) -> list[dict[str, Any]]:
    aliases = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or "|" not in line:
            continue
        canonical, _, descriptions = line.partition("|")
        aliases.append(
            {
                "canonical": canonical.strip(),
                "descriptions": [
                    d.strip() for d in descriptions.split(";") if d.strip()
                ],
            }
        )
    return aliases
