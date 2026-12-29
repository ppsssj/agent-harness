"""Execution modes: how much AI and how much independent review a task gets. Modes only ever add assurance to a floor; none removes the floor.

deterministic_only  no model call: the profile's fixers and checks run on a tree and the Evidence Verifier decides (`workflow checks`).
lightweight         one implementer call, deterministic checks, and an independent review only when a risk trigger fires (the `risk` review mode).
standard            implementer, deterministic checks, review `always` or `risk`.
high_assurance      review `always`, independent checks required, unknown usage blocks; for security, authentication, authorization,
                    concurrency, data isolation, sandboxing and resource reclamation work. Cost is never a reason to leave this mode.

`suggest_mode` is advice computed from facts about a change; it never lowers a mode someone chose.
"""
import fnmatch

from ..jsonutil import InputError

MODES = ("deterministic_only", "lightweight", "standard", "high_assurance")
ORDER = {m: i for i, m in enumerate(MODES)}


def validate_mode(mode, review_mode, has_checks, retries, on_unknown_usage):
    """Raise InputError when the spec is weaker than the floor of the mode it names."""
    if mode not in MODES:
        raise InputError("routing.mode must be one of %s" % ", ".join(MODES))
    if mode == "deterministic_only":
        raise InputError("routing.mode deterministic_only runs no model: use `ah workflow checks`, not a workflow spec")
    if not has_checks:
        raise InputError("routing.mode %s needs the independent verification runner (a `checks` section)" % mode)
    if mode == "high_assurance":
        if review_mode != "always":
            raise InputError("routing.mode high_assurance requires steps.review.mode always")
        if on_unknown_usage != "block":
            raise InputError("routing.mode high_assurance requires budget.onUnknownUsage block")
    elif mode == "standard":
        if review_mode not in ("always", "risk"):
            raise InputError("routing.mode standard requires steps.review.mode always or risk")
    elif mode == "lightweight":
        if review_mode not in ("risk", "always"):
            raise InputError("routing.mode lightweight requires steps.review.mode risk (with triggers) or always")
        if retries > 1:
            raise InputError("routing.mode lightweight allows at most one retry")


def suggest_mode(changed_paths, sensitive_globs=(), test_globs=(), doc_globs=(), changed_lines=None, large_change_lines=150):
    """(mode, reasons) for a change, from facts only. Sensitive paths always give high_assurance; unknown size is never treated as small."""
    sensitive = [p for p in changed_paths if any(fnmatch.fnmatchcase(p, g) for g in sensitive_globs)]
    if sensitive:
        return "high_assurance", ["SENSITIVE_PATH:" + p for p in sensitive[:5]]
    if not changed_paths:
        return "deterministic_only", ["NOTHING_CHANGED"]
    only_docs = all(any(fnmatch.fnmatchcase(p, g) for g in doc_globs) for p in changed_paths)
    if only_docs and doc_globs:
        return "lightweight", ["ONLY_DOCUMENTATION"]
    tests_touched = [p for p in changed_paths if any(fnmatch.fnmatchcase(p, g) for g in test_globs)]
    if changed_lines is None:
        return "standard", ["CHANGE_SIZE_UNKNOWN"]
    if changed_lines >= large_change_lines or tests_touched:
        return "standard", (["LARGE_CHANGE"] if changed_lines >= large_change_lines else []) + (["TEST_FILES_CHANGED"] if tests_touched else [])
    return "lightweight", ["SMALL_NON_SENSITIVE_CHANGE"]
