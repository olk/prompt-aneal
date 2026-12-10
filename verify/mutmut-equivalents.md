# Mutation equivalents and floor notes

Survivors acknowledged as behavior-preserving (verified by inspection; the
mutant cannot change any observable response field):

- `PromptDocument.raw_prompt` assignments (`core/document.py::parse`):
  `doc.raw_prompt` is write-only metadata — every rule reads
  `req.raw_prompt`, the renderer reads sections/blocks. Mutants that replace
  the stored value (e.g. with `None`) are unobservable.
- `parse` defensive fallbacks (`or "Input"`, `current_label = None`):
  `current_label` is always set on the `INPUT` path, so the `or` branch and
  `None`-vs-`""` distinctions never fire.
- `RuleError.cause` (`core/rules.py`): stored but never read. The `/enhance`
  500 handler uses `advice_id` and `str(exc)` (pinned by
  `test_rule_failure_is_a_500_with_the_failing_advice`) and the exception
  chain rides on `raise ... from`, so `self.cause = None` is unobservable
  (`x_ǁRuleErrorǁ__init____mutmut_2`).
- `Block.untrusted` at slot creation (`passes/structure.py::_add_materials`,
  and every other `Block(kind="slot", ..., untrusted=...)` site): A4.1
  unconditionally overwrites `block.untrusted` from `req.input_untrusted`
  for every input block before A4.2/A4.3/render read it, so `None` and
  default-valued mutants are unobservable (hand-verified: the H2 hardened
  markers render identically).
- `Block.label` backfill (`core/document.py::add_input`): `label=None` is
  replaced with the section label, so label-`None` mutants on added blocks
  are unobservable.
- `section.justification` on input sections (`_add_materials`): never read
  by the renderer or `build_response` (A2.13 records justifications for
  `doc.sections` only), so justification mutants are unobservable metadata.
- Single-char `XX`-padding on membership tests
  (`detect.py::indefinite_article` acronym set): `"C" in "XX...XX"` holds
  exactly when `"C" in "..."` for every one-character member except `X`,
  which is a member of both, so the padded-set mutant is unobservable.
- Empty-raw partitions (`passes/classify.py::_partition_valid`): the `or`
  vs `and` mutant differs only when `raw_prompt` is empty, which
  `EnhanceRequest` forbids (`min_length=1`), so it is unreachable.
- Overlap accumulator (`_partition_valid` `end = start - len(part)`):
  overlapping spans always fail the later coverage comparison (their
  joined length exceeds the raw text), and non-overlapping spans never
  consult `end` negatively, so the mutant reaches the same verdict on
  every input (hand-checked against the overlap/reject/accept tests).
- `Block.kind="slot"` on the A1.8 cited slot (`passes/security.py::_add_cited_slot`):
  no reader tests `kind == "slot"`; the passes ask `kind == "text"` or
  `kind != "text"` and `core/render.py::_render_block` special-cases only
  `"text"` and `"fenced"`, letting every other value fall through to its
  slot branch, so `None`, `"XXslotXX"` and `"SLOT"` render identically
  (`x__add_cited_slot__mutmut_23`, `_29`, `_30`).

Initial floor (verify/mutmut-baseline.json): the first scoped run left a
large survivor count concentrated in `core/passes/*` — mostly string-literal
mutants in rule detail/warning texts and unasserted defensive branches. These
are UNTRIAGED test gaps, not reviewed equivalents: the ratchet only promises
no regression from here. Triage new survivors first when the gate fails.
