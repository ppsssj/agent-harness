"""Workflow states and the only transitions the controller may record. Standard library only."""

PENDING = "PENDING"
PLANNING = "PLANNING"
IMPLEMENTING = "IMPLEMENTING"
REVIEWING = "REVIEWING"
VERIFYING = "VERIFYING"
APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
COMPLETED = "COMPLETED"
FAILED = "FAILED"
INTERRUPTED = "INTERRUPTED"
BLOCKED = "BLOCKED"

STATES = (PENDING, PLANNING, IMPLEMENTING, REVIEWING, VERIFYING, APPROVAL_REQUIRED, COMPLETED, FAILED, INTERRUPTED, BLOCKED)
TERMINAL = (COMPLETED, FAILED)
WORK_STATES = (PLANNING, IMPLEMENTING, REVIEWING, VERIFYING)

# Pause states remember the work state to return to (resumeState in the ledger).
_PAUSES = (APPROVAL_REQUIRED, INTERRUPTED, BLOCKED)

TRANSITIONS = {
    PENDING: {PLANNING, IMPLEMENTING, BLOCKED, FAILED},
    PLANNING: {IMPLEMENTING, APPROVAL_REQUIRED, INTERRUPTED, BLOCKED, FAILED},
    IMPLEMENTING: {REVIEWING, APPROVAL_REQUIRED, INTERRUPTED, BLOCKED, FAILED},
    # REVIEWING may skip straight to VERIFYING (conditional review) or go back for a budgeted retry.
    REVIEWING: {VERIFYING, IMPLEMENTING, APPROVAL_REQUIRED, INTERRUPTED, BLOCKED, FAILED},
    # VERIFYING is the only door to COMPLETED; it may also go back for a budgeted retry.
    VERIFYING: {COMPLETED, IMPLEMENTING, APPROVAL_REQUIRED, INTERRUPTED, BLOCKED, FAILED},
    # Pause states return to the recorded work state or end in FAILED. They never lead to COMPLETED.
    APPROVAL_REQUIRED: {PLANNING, IMPLEMENTING, REVIEWING, VERIFYING, INTERRUPTED, FAILED},
    INTERRUPTED: {PLANNING, IMPLEMENTING, REVIEWING, VERIFYING, APPROVAL_REQUIRED, FAILED, BLOCKED},
    BLOCKED: {PENDING, PLANNING, IMPLEMENTING, REVIEWING, VERIFYING, FAILED},
    COMPLETED: set(),
    FAILED: set(),
}


class IllegalTransition(Exception):
    pass


def check_transition(src, dst):
    if src not in TRANSITIONS or dst not in STATES:
        raise IllegalTransition("unknown state in %s -> %s" % (src, dst))
    if dst not in TRANSITIONS[src]:
        raise IllegalTransition("%s -> %s is not allowed" % (src, dst))


def is_pause(state):
    return state in _PAUSES
