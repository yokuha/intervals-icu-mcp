"""DFA a1 from recorded RR intervals.

Computes three streams aligned with an activity's `time` stream: DFA a1, its standard
deviation, and the share of artifact beats. Every value describes the 120 s centered on
its sample (at least 90 s of them recorded, so the first and last 30 s stay empty).

Method: beats more than 15 % off the running median are artifacts. The RR series is
detrended with smoothness priors, then the short-term scaling exponent is fitted over
boxes of 4 to 16 beats with linear detrending per box. All overlapping boxes are used, and
no box contains an artifact or spans a recording gap. Window sums are differences of
cumulative sums, so the cost grows linearly with ride length.
"""

# numpy's own stubs are partially unknown to pyright's strict mode
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, cast

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from numpy.typing import NDArray

Floats = NDArray[np.float64]
Ints = NDArray[np.int64]
Bools = NDArray[np.bool_]

WINDOW_S = 120.0
MIN_COVERAGE = 0.75  # share of the window that must have been recorded
MAX_GAP_S = 5.0  # a longer silence splits the RR series
ARTIFACT_TOLERANCE = 0.15
MEDIAN_BEATS = 11
MAX_ARTIFACT_PCT = 5.0  # a1 and SD stay empty above this
SMOOTHNESS_LAMBDA = 500.0
BOX_SIZES = np.arange(4, 17)
MIN_BOXES = 20  # per box size
SD_BLOCKS = 8

_LOG_SIZES = np.log(BOX_SIZES) - np.log(BOX_SIZES).mean()
_SLOPE_WEIGHTS = _LOG_SIZES / (_LOG_SIZES @ _LOG_SIZES)


@dataclass
class DfaStreams:
    """Per-sample results; None where no reliable value exists."""

    a1: list[float | None]
    sd: list[float | None]
    artifacts_pct: list[float | None]


def _flatten(time: Sequence[float], hrv: Sequence[Any]) -> tuple[Floats, Floats]:
    """RR intervals in ms and the recording second of each beat."""
    rr: list[float] = []
    beat_time: list[float] = []
    for t, entry in zip(time, hrv, strict=True):
        if entry is None:
            continue
        values = cast(list[Any], entry) if isinstance(entry, list) else [entry]
        for value in values:
            if isinstance(value, int | float) and 0 < value < 60000:
                rr.append(value * 1000.0 if value < 10 else float(value))
                beat_time.append(t)
    return np.array(rr), np.array(beat_time)


def _cumulative(values: NDArray[Any]) -> NDArray[Any]:
    """Cumulative sums along the first axis with a leading zero: sum(a:b) = c[b] - c[a]."""
    return np.concatenate([np.zeros_like(values[:1]), np.cumsum(values, axis=0)])


def _find_artifacts(rr: Floats) -> Bools:
    padded = np.pad(rr, MEDIAN_BEATS // 2, mode="edge")
    median = np.median(sliding_window_view(padded, MEDIAN_BEATS), axis=1)
    return np.abs(rr - median) > ARTIFACT_TOLERANCE * median


def _smoothness_priors_trend(series: Floats) -> Floats:
    """Solve (I + lambda^2 D'D) trend = series, with D the second-difference operator.

    The matrix is pentadiagonal. numpy has no banded solver, so this is a plain LDL'
    factorization on Python floats, which is linear in the number of beats.
    """
    n = len(series)
    if n < 3:
        return series
    weight = SMOOTHNESS_LAMBDA**2
    diag, off1, off2 = np.ones(n), np.zeros(n), np.zeros(n)
    diag[:-2] += weight
    diag[1:-1] += 4 * weight
    diag[2:] += weight
    off1[:-2] -= 2 * weight
    off1[1:-1] -= 2 * weight
    off2[:-2] = weight

    # Suffix 1 and 2: values one and two rows back
    d1 = d2 = e1 = f1 = f2 = z1 = z2 = 0.0
    rows: list[tuple[float, float, float]] = []
    for a, b, c, y in zip(
        diag.tolist(), off1.tolist(), off2.tolist(), series.tolist(), strict=True
    ):
        d = a - d1 * e1 * e1 - d2 * f2 * f2
        z = y - e1 * z1 - f2 * z2
        e, f = (b - d1 * e1 * f1) / d, c / d
        rows.append((z / d, e, f))
        d2, d1, e1, f2, f1, z2, z1 = d1, d, e, f1, f, z1, z

    trend: list[float] = []
    x1 = x2 = 0.0
    for scaled, e, f in reversed(rows):
        x1, x2 = scaled - e * x1 - f * x2, x1
        trend.append(x1)
    return np.array(trend[::-1])


def _detrend(rr: Floats, bad: Bools, starts: Ints) -> Floats:
    """Remove the slow trend from each segment, interpolating over artifacts first."""
    out = np.zeros(len(rr))
    for a, b in zip(starts, [*starts[1:], len(rr)], strict=True):
        good = np.flatnonzero(~bad[a:b])
        if len(good):
            segment = np.interp(np.arange(b - a), good, rr[a:b][good])
            out[a:b] = segment - _smoothness_priors_trend(segment)
    return out


def _box_sums(x: Floats, bad: Bools, starts: Ints) -> tuple[Floats, Floats]:
    """Cumulative mean squared box residuals and box counts, per beat and box size.

    Boxes are attributed to their last beat; row b covers the boxes ending before beat b.
    """
    n = len(x)
    # The offset and mean RR of the integrated series add only a constant and a line to a
    # box, which the linear fit removes.
    profile = np.cumsum(x)
    bad_before = _cumulative(bad.astype(np.int64))
    is_start = np.zeros(n, dtype=np.int64)
    is_start[starts] = 1
    start_before = _cumulative(is_start)
    residual, count = np.zeros((n, len(BOX_SIZES))), np.zeros((n, len(BOX_SIZES)))
    for k, m in enumerate(BOX_SIZES.tolist()):
        if n < m:
            break
        # No artifact among the m beats, and no segment start after the first of them
        no_artifact = bad_before[m:] == bad_before[:-m]
        no_gap = start_before[m:] == start_before[1 : n - m + 2]
        valid = no_artifact & no_gap
        line, _ = np.linalg.qr(np.stack([np.ones(m), np.arange(m, dtype=np.float64)], axis=1))
        remove_line = np.eye(m) - line @ line.T
        fluctuation = ((sliding_window_view(profile, m) @ remove_line) ** 2).mean(axis=1)
        residual[m - 1 :, k] = np.where(valid, fluctuation, 0.0)
        count[m - 1 :, k] = valid
    return _cumulative(residual), _cumulative(count)


def _slope(total: Floats, boxes: Floats) -> Floats:
    """Scaling exponent over the last axis: slope of log F over log box size."""
    with np.errstate(divide="ignore", invalid="ignore"):
        mean_square = total / boxes
        usable = np.all(mean_square > 1e-12, axis=-1)
        slope = 0.5 * np.log(mean_square) @ _SLOPE_WEIGHTS
    return np.where(usable, slope, np.nan)


def _artifact_pct(rr: Floats, bad: Bools, lo: Ints, hi: Ints, recorded_s: Floats) -> Floats:
    """Share of artifact beats plus beats that were lost without a trace, in percent."""
    good_count = _cumulative((~bad).astype(np.float64))
    good_ms = _cumulative(np.where(bad, 0.0, rr))
    total_ms = _cumulative(rr)

    # A run of artifacts stands for as many beats as fit into it (a missed beat: two)
    edges = np.flatnonzero(np.diff(np.concatenate([[False], bad, [False]]).astype(np.int64)))
    first, end = edges[::2], edges[1::2]
    beats = np.zeros(len(rr))
    if len(first) and not bad.all():
        good = np.flatnonzero(~bad)
        typical = np.interp(first, good, rr[good])
        beats[first] = np.maximum(1, np.round((total_ms[end] - total_ms[first]) / typical))
    artifact_count = _cumulative(beats)

    good_n = good_count[hi] - good_count[lo]
    artifacts = artifact_count[hi] - artifact_count[lo]
    with np.errstate(divide="ignore", invalid="ignore"):
        mean_rr = (good_ms[hi] - good_ms[lo]) / good_n
        # 2 s tolerance: beats are only located to the second they were recorded in
        missing_ms = recorded_s * 1000 - (total_ms[hi] - total_ms[lo]) - 2000
        lost = np.maximum(0.0, missing_ms) / mean_rr
        pct = 100 * (artifacts + lost) / (good_n + artifacts + lost)
    return np.where(good_n > 0, pct, 100.0)


def _window_exponents(residual: Floats, count: Floats, lo: Ints, hi: Ints) -> tuple[Floats, Floats]:
    """a1 and its SD (delete-one-block jackknife) for the beat windows [lo, hi)."""
    sizes = np.arange(len(BOX_SIZES))
    # First row whose boxes start inside the window
    inside = np.minimum(lo[:, None] + BOX_SIZES - 1, hi[:, None])
    total = residual[hi] - residual[inside, sizes]
    boxes = count[hi] - count[inside, sizes]
    a1 = np.where(boxes.min(axis=1) >= MIN_BOXES, _slope(total, boxes), np.nan)

    slopes = np.empty((SD_BLOCKS, len(lo)))
    for g in range(SD_BLOCKS):
        block_lo = lo + g * (hi - lo) // SD_BLOCKS
        block_hi = (lo + (g + 1) * (hi - lo) // SD_BLOCKS)[:, None]
        start = np.minimum(np.maximum(block_lo[:, None], inside), block_hi)
        slopes[g] = _slope(
            total - (residual[block_hi, sizes] - residual[start, sizes]),
            boxes - (count[block_hi, sizes] - count[start, sizes]),
        )
    sd = np.sqrt(SD_BLOCKS - 1) * slopes.std(axis=0)
    return a1, np.where(np.isnan(a1), np.nan, sd)


def _to_stream(values: Floats, decimals: int) -> list[float | None]:
    return [None if v != v else v for v in np.round(values, decimals).tolist()]


def compute_dfa_streams(time: Sequence[float], hrv: Sequence[Any]) -> DfaStreams:
    """Compute DFA a1, its SD and the artifact share for every sample of an activity.

    Args:
        time: Elapsed seconds per sample
        hrv: RR intervals per sample: a list of values in ms (or s), one value, or None

    Returns:
        Streams of the same length as `time`
    """
    rr, beat_time = _flatten(time, hrv)
    if not len(rr):
        return DfaStreams([None] * len(time), [None] * len(time), [None] * len(time))

    t = np.array(time, dtype=np.float64)
    lo = np.searchsorted(beat_time, t - WINDOW_S / 2, side="right")
    hi = np.searchsorted(beat_time, t + WINDOW_S / 2, side="right")
    # Recorded seconds up to each sample; pauses do not count
    steps = np.diff(t)
    recorded = _cumulative(np.where(steps <= MAX_GAP_S, steps, 0.0)) if len(steps) else np.zeros(1)
    first = np.searchsorted(t, t - WINDOW_S / 2, side="right")
    last = np.searchsorted(t, t + WINDOW_S / 2, side="right") - 1
    recorded_s = recorded[last] - recorded[first]

    bad = _find_artifacts(rr)
    starts = np.concatenate([[0], np.flatnonzero(np.diff(beat_time) > MAX_GAP_S) + 1])
    residual, count = _box_sums(_detrend(rr, bad, starts), bad, starts)

    artifacts = _artifact_pct(rr, bad, lo, hi, recorded_s)
    artifacts[recorded_s < MIN_COVERAGE * WINDOW_S] = np.nan
    a1, sd = _window_exponents(residual, count, lo, hi)
    unreliable = ~(artifacts <= MAX_ARTIFACT_PCT)
    a1[unreliable] = np.nan
    sd[unreliable] = np.nan
    return DfaStreams(_to_stream(a1, 3), _to_stream(sd, 3), _to_stream(artifacts, 1))
