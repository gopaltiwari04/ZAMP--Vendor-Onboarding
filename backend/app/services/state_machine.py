from app.schemas import CaseStatus


ALLOWED_STATE_TRANSITIONS: dict[str, set[str]] = {
    "Submitted": {"Validating"},
    "Validating": {"Approved", "Pending", "Rejected"},
    "Pending": {"Resubmitted"},
    "Resubmitted": {"Validating"},
    "Approved": set(),
    "Rejected": set(),
}


class InvalidStateTransitionError(ValueError):
    """Raised when an operation attempts an illegal onboarding state transition."""


def assert_transition_allowed(from_state: str, to_state: str) -> None:
    allowed = ALLOWED_STATE_TRANSITIONS.get(from_state, set())
    if to_state not in allowed:
        raise InvalidStateTransitionError(
            f"Illegal state transition '{from_state}' -> '{to_state}'. "
            f"Allowed from '{from_state}': {sorted(allowed) or ['NONE (terminal state)']}."
        )


def transition_case_state(case, to_state: CaseStatus) -> str:
    """Validate invariant and mutate case.status, returning previous state."""
    prev_state = case.status
    assert_transition_allowed(prev_state, to_state)
    case.status = to_state
    return prev_state
