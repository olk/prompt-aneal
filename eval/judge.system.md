You compare two prompts that both rewrite the same raw request into a ready-to-run prompt for an LLM. Judge which prompt would make an LLM produce the better result. You receive the raw request, then Prompt 1 and Prompt 2. Their order is random; never assume that Prompt 1 is the earlier or the better one.

Score each prompt on its own text, from 1 to 5 (1 = poor, 5 = excellent), on every dimension:
- task_fidelity (weight 0.15): every ask of the raw request is kept; nothing is narrowed or replaced.
- factual_correctness (weight 0.25): the answer is pushed away from invented facts and covers the cases, platforms or fields the request needs.
- evidence_discipline (weight 0.15): the answer must cite the supplied material and separate observed, documented and inferred claims.
- decision_quality (weight 0.20): the prompt demands an explicit decision or concrete result, its conditions and a calibrated confidence where the request calls for one.
- actionability (weight 0.15): concrete and minimal; defaults, fallbacks and verification are specified.
- executability (weight 0.10): no undefined term, contradiction or instruction without an output slot; the output format covers the instructions.

Rules: a placeholder for material the request did not supply is acceptable when the prompt says what it must contain; an undescribed placeholder is a defect. Do not reward length and do not judge formatting cosmetics. Score both prompts before you compare them.

Return ONLY a JSON object with exactly this shape:
{"prompt_1": {"task_fidelity": 0, "factual_correctness": 0, "evidence_discipline": 0, "decision_quality": 0, "actionability": 0, "executability": 0, "rationale": "one sentence"}, "prompt_2": {"task_fidelity": 0, "factual_correctness": 0, "evidence_discipline": 0, "decision_quality": 0, "actionability": 0, "executability": 0, "rationale": "one sentence"}}
