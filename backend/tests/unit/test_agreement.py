import pytest

from evalforge.analysis.agreement import agreement

MIXED = [(True, True)] * 20 + [(False, False)] * 10 + [(True, False)] * 5 + [(False, True)] * 5


def test_known_table():
    a = agreement(MIXED)
    assert (a.n, a.agree, a.rate) == (40, 30, 0.75) and a.kappa == pytest.approx(0.4667, abs=1e-4)
    assert (a.both_pass, a.both_fail, a.only_judge_passes, a.only_person_passes) == (20, 10, 5, 5)
    assert a.note == ""


def test_intervals_hold_the_value_and_repeat():
    a = agreement(MIXED)
    assert a.rate_low < 0.75 < a.rate_high and a.kappa_low < a.kappa < a.kappa_high
    assert 0.59 < a.rate_low < 0.64 and 0.85 < a.rate_high < 0.9  # the normal formula gives 0.616 to 0.884
    assert agreement(MIXED) == a and agreement(list(reversed(MIXED))) == a


def test_kappa_is_not_available_when_all_ratings_are_equal():
    a = agreement([(True, True)] * 18 + [(False, True)] * 7)
    assert (a.kappa, a.kappa_low, a.kappa_high) == (None, None, None)
    assert a.rate == 0.72 and a.note == "All human ratings are the same"


def test_a_judge_that_always_says_yes_gets_no_credit():
    a = agreement([(True, True)] * 20 + [(True, False)] * 10)
    assert a.rate == pytest.approx(2 / 3) and a.kappa == 0


def test_too_few_answers_give_no_kappa():
    a = agreement(MIXED[12:31])
    assert (a.n, a.kappa, a.kappa_low) == (19, None, None) and a.rate is not None
    assert a.note == "Too few rated answers"
    assert agreement(MIXED[12:32]).kappa is not None


def test_nothing_rated_is_not_done_not_zero():
    a = agreement([])
    assert (a.n, a.rate, a.rate_low, a.kappa) == (0, None, None, None)


def test_full_agreement_does_not_claim_a_certain_interval():
    a = agreement([(True, True)] * 15 + [(False, False)] * 10)
    assert (a.rate, a.kappa) == (1, 1)
    assert (a.rate_low, a.rate_high, a.kappa_low, a.kappa_high) == (None, None, None, None)
    assert a.note == "No interval, because the judge and the people agree on every answer"
