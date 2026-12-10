"""Runtime compatibility patches for the pinned mutmut toolchain.

TCB discipline: each patch asserts the exact guarded upstream source string
and fails loudly when it changes, so a mutmut/pytest version bump must update
this shim in the same change. Applied by `make test-mutations` before mutmut
starts (mutmut runs pytest in-process, so the patch is visible to it).
"""

import mutmut.__main__ as _mutmut_main

_GUARD_NODEID_LINE = 'strip_prefix(item._nodeid, prefix="mutants/")'


def _patch_pytest_nodeid() -> None:
    import _pytest.python

    if hasattr(_pytest.python.Function, "_nodeid"):
        return  # pytest provides _nodeid natively; nothing to patch
    source_path = _mutmut_main.__file__
    assert source_path is not None
    with open(source_path, encoding="utf-8") as handle:
        source = handle.read()
    assert _GUARD_NODEID_LINE in source, (
        "mutmut source changed: guarded item._nodeid usage not found; "
        "re-verify pytest compatibility and update this shim"
    )
    _pytest.python.Function._nodeid = property(lambda self: self.nodeid)  # type: ignore[attr-defined]


def apply() -> None:
    _patch_pytest_nodeid()
