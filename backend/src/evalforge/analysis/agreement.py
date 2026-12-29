"""How often an automated judge and people say the same about an answer.

A high rate alone can mislead: if 90% of the answers are good, a judge that always says "good" agrees 90% of
the time. Cohen's kappa takes away the agreement that chance alone would give, so that judge gets 0.
"""

from collections import Counter

import numpy as np
from pydantic import BaseModel

MIN_RATED = 20  # with fewer, kappa can be anything by luck
RESAMPLES = 10_000


class Agreement(BaseModel):
    n: int  # answers that both the judge and the people decided
    agree: int
    rate: float | None
    rate_low: float | None
    rate_high: float | None
    kappa: float | None
    kappa_low: float | None
    kappa_high: float | None
    both_pass: int
    both_fail: int
    only_judge_passes: int
    only_person_passes: int
    note: str = ""


def _kappa(tables: np.ndarray, n: int) -> np.ndarray:
    """One kappa for each row of (both pass, both fail, only judge passes, only person passes).
    It is not a number where everybody gave one and the same verdict."""
    both_pass, both_fail, only_judge, only_person = tables.T / n
    judge, person = both_pass + only_judge, both_pass + only_person
    chance = judge * person + (1 - judge) * (1 - person)
    room = 1 - chance
    out = np.full(len(tables), np.nan)
    np.divide(both_pass + both_fail - chance, room, out=out, where=room > 1e-12)
    return out


def _interval(values: np.ndarray) -> tuple[float | None, float | None]:
    """95%. An interval without any width would claim a certainty that a sample cannot give."""
    low, high = (float(x) for x in np.nanpercentile(values, [2.5, 97.5]))
    return (low, high) if high - low > 1e-12 else (None, None)


def agreement(pairs: list[tuple[bool, bool]], seed: int = 0) -> Agreement:
    """`pairs` holds (the judge passes it, the person passes it) for each answer."""
    seen, n = Counter(pairs), len(pairs)
    table = [seen[True, True], seen[False, False], seen[True, False], seen[False, True]]
    result = Agreement(
        n=n,
        agree=table[0] + table[1],
        rate=None,
        rate_low=None,
        rate_high=None,
        kappa=None,
        kappa_low=None,
        kappa_high=None,
        both_pass=table[0],
        both_fail=table[1],
        only_judge_passes=table[2],
        only_person_passes=table[3],
    )
    if n == 0:
        return result
    # Drawing the four counts is the same as drawing n answers again and again, and much faster.
    drawn = np.random.default_rng(seed).multinomial(n, np.array(table) / n, RESAMPLES)
    result.rate = result.agree / n
    result.rate_low, result.rate_high = _interval((drawn[:, 0] + drawn[:, 1]) / n)
    if n < MIN_RATED:
        result.note = "Too few rated answers"
    elif len({person for _, person in seen}) == 1:
        result.note = "All human ratings are the same"
    else:
        result.kappa = float(_kappa(np.array([table]), n)[0])
        result.kappa_low, result.kappa_high = _interval(_kappa(drawn, n))
        if result.agree == n:
            result.note = "No interval, because the judge and the people agree on every answer"
    return result
