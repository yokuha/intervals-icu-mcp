"""Tests for the DFA a1 computation, on synthetic RR series with known scaling."""

import math
import random
from statistics import fmean, pstdev

from intervals_icu_mcp.dfa import compute_dfa_streams


def _noise(n: int, seed: int = 1) -> list[float]:
    rng = random.Random(seed)
    return [600 + rng.gauss(0, 10) for _ in range(n)]


def _walk(n: int, seed: int = 1) -> list[float]:
    """Random walk pulled weakly back to 600 ms, so that it stays physiological."""
    rng = random.Random(seed)
    out, x = [], 0.0
    for _ in range(n):
        x = 0.99 * x + rng.gauss(0, 4)
        out.append(600 + x)
    return out


def _grid(rr: list[float]) -> tuple[list[float], list[list[float] | None]]:
    """Beats on a 1 Hz grid, as Intervals.icu returns the hrv stream."""
    seconds: list[list[float]] = [[] for _ in range(int(sum(rr) / 1000) + 1)]
    t = 0.0
    for value in rr:
        t += value / 1000
        seconds[min(int(t), len(seconds) - 1)].append(value)
    return [float(i) for i in range(len(seconds))], [s or None for s in seconds]


def _values(stream: list[float | None]) -> list[float]:
    return [v for v in stream if v is not None]


def test_uncorrelated_and_strongly_correlated_series():
    noise = compute_dfa_streams(*_grid(_noise(4000)))
    walk = compute_dfa_streams(*_grid(_walk(4000)))
    # Short boxes read slightly above the asymptotic 0.5 for white noise
    assert 0.5 < fmean(_values(noise.a1)) < 0.65
    assert 1.35 < fmean(_values(walk.a1)) < 1.6


def test_streams_are_aligned_and_empty_only_at_the_edges():
    time, hrv = _grid(_noise(1000))
    result = compute_dfa_streams(time, hrv)
    assert len(result.a1) == len(result.sd) == len(result.artifacts_pct) == len(time)
    filled = [i for i, v in enumerate(result.a1) if v is not None]
    assert filled == list(range(filled[0], filled[-1] + 1))
    assert filled[0] <= 31
    assert filled[-1] >= len(time) - 32


def test_value_is_centered_on_its_window():
    rr = _noise(1000) + _walk(1000)
    result = compute_dfa_streams(*_grid(rr))
    change = int(sum(rr[:1000]) / 1000)
    before, after = result.a1[change - 60], result.a1[change + 60]
    assert before is not None and before < 0.8
    assert after is not None and after > 1.2


def test_sd_matches_the_spread_between_independent_windows():
    result = compute_dfa_streams(*_grid(_noise(40000)))
    spread = pstdev(_values(result.a1[60::120]))
    assert math.isclose(fmean(_values(result.sd)), spread, rel_tol=0.2)


def test_few_artifacts_are_counted_and_do_not_shift_a1():
    rr = _walk(4000)
    clean = compute_dfa_streams(*_grid(rr))
    corrupted: list[float] = []
    for i, value in enumerate(rr):
        corrupted += [value * 0.4, value * 0.6] if i % 100 == 50 else [value]
    result = compute_dfa_streams(*_grid(corrupted))
    assert abs(fmean(_values(result.a1)) - fmean(_values(clean.a1))) < 0.03
    assert 0.5 < fmean(_values(result.artifacts_pct)) < 2.5
    assert max(_values(clean.artifacts_pct)) == 0


def test_many_artifacts_leave_a1_and_sd_empty():
    rr = [v * 1.5 if i % 10 == 0 else v for i, v in enumerate(_noise(1000))]
    result = compute_dfa_streams(*_grid(rr))
    assert min(_values(result.artifacts_pct)) > 5
    assert not _values(result.a1)
    assert not _values(result.sd)


def test_dropout_counts_as_lost_beats():
    time, hrv = _grid(_noise(1000))
    hrv[300:320] = [None] * 20
    result = compute_dfa_streams(time, hrv)
    assert result.a1[310] is None
    assert result.artifacts_pct[310] is not None and result.artifacts_pct[310] > 10
    assert result.a1[200] is not None


def test_pause_is_not_counted_as_lost_beats():
    time, hrv = _grid(_noise(2000))
    paused = [t if t < 600 else t + 1000 for t in time]
    result = compute_dfa_streams(paused, hrv)
    assert max(_values(result.artifacts_pct)) < 3
    assert result.a1[500] is not None and result.a1[700] is not None


def test_rr_in_seconds_and_single_values():
    time, hrv = _grid(_noise(1000))
    in_seconds = [[v / 1000 for v in h] if h else None for h in hrv]
    expected = compute_dfa_streams(time, hrv).a1
    actual = compute_dfa_streams(time, in_seconds).a1
    for a, b in zip(expected, actual, strict=True):
        assert a == b or (a is not None and b is not None and math.isclose(a, b, abs_tol=0.002))

    scalar = compute_dfa_streams([float(i) for i in range(600)], [1000 + i % 7 for i in range(600)])
    assert _values(scalar.a1)


def test_no_usable_rr():
    assert compute_dfa_streams([], []).a1 == []
    result = compute_dfa_streams([0.0, 1.0], [None, None])
    assert result.a1 == result.sd == result.artifacts_pct == [None, None]
    # A flat series has no fluctuation to scale
    assert not _values(compute_dfa_streams(*_grid([600.0] * 1000)).a1)
