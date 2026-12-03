import pytest

from app.services.state_machine import InvalidStateTransitionError, assert_transition_allowed


def test_valid_transitions():
    assert_transition_allowed("Submitted", "Validating")
    assert_transition_allowed("Validating", "Approved")
    assert_transition_allowed("Validating", "Pending")
    assert_transition_allowed("Validating", "Rejected")
    assert_transition_allowed("Pending", "Resubmitted")
    assert_transition_allowed("Resubmitted", "Validating")


def test_illegal_transitions_raise():
    with pytest.raises(InvalidStateTransitionError):
        assert_transition_allowed("Submitted", "Approved")

    with pytest.raises(InvalidStateTransitionError):
        assert_transition_allowed("Pending", "Approved")

    with pytest.raises(InvalidStateTransitionError):
        assert_transition_allowed("Rejected", "Resubmitted")

    with pytest.raises(InvalidStateTransitionError):
        assert_transition_allowed("Approved", "Resubmitted")
