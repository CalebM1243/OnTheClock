"""An alert sentence ends with one full stop, also after a name such as "Jr."."""

from ontheclock.alerts_push.words import stop


def test_a_sentence_gets_its_full_stop() -> None:
    assert stop("Add Sean Tucker, drop Ameer Abdullah") == "Add Sean Tucker, drop Ameer Abdullah."


def test_a_name_ending_in_a_full_stop_is_left_alone() -> None:
    assert stop("Add Cam Ward, drop Brian Robinson Jr.") == "Add Cam Ward, drop Brian Robinson Jr."
