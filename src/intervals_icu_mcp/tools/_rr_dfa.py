"""Automatic DFA a1 streams for activities with RR intervals (INTERVALS_ICU_AUTO_DFA)."""

import asyncio
from dataclasses import dataclass, field
from statistics import fmean
from typing import Any

from ..auth import ICUConfig
from ..client import ICUAPIError, ICUClient
from ..models import ActivityStream

A1_STREAM = "RRDFAa1"
SD_STREAM = "RRDFAa1SD"
ARTIFACT_STREAM = "RRartifacts"

# Models often open one activity with several parallel calls; only the first should compute
_lock = asyncio.Lock()


@dataclass
class RrDfa:
    """What happened to the activity's DFA a1 streams, for the tool response."""

    info: dict[str, Any] | None = None
    unsaved: list[ActivityStream] = field(default_factory=list[ActivityStream])

    def unsaved_for(self, names: list[str] | None) -> list[ActivityStream]:
        """Computed streams that could not be uploaded, limited to the requested names."""
        return [s for s in self.unsaved if not names or s.type in names]


async def ensure_rr_dfa(client: ICUClient, config: ICUConfig, activity_id: str) -> RrDfa:
    """Compute and upload missing DFA a1 streams of the athlete's own activity.

    Does nothing unless enabled. Never raises: a failure is reported in the result, so
    that the calling tool still answers.
    """
    if not config.intervals_icu_auto_dfa:
        return RrDfa()
    try:
        async with _lock:
            return await _ensure(client, config, activity_id)
    except Exception as e:
        reason = e.message if isinstance(e, ICUAPIError) else str(e)
        return RrDfa({"status": "failed", "reason": reason})


async def _ensure(client: ICUClient, config: ICUConfig, activity_id: str) -> RrDfa:
    activity = await client.get_activity(activity_id=activity_id)
    stream_types = activity.stream_types or []
    present = [s for s in (A1_STREAM, SD_STREAM, ARTIFACT_STREAM) if s in stream_types]
    if present:
        return RrDfa({"status": "available", "streams": present})
    # Custom streams exist only in the configured athlete's account
    if "hrv" not in stream_types or activity.icu_athlete_id != config.intervals_icu_athlete_id:
        return RrDfa()

    raw = {s.type: s.data for s in await client.get_activity_streams(activity_id, ["time", "hrv"])}
    if not raw.get("time") or not raw.get("hrv"):
        return RrDfa()

    # Imported here so that numpy is only loaded when the feature is used
    from ..dfa import compute_dfa_streams

    result = await asyncio.to_thread(compute_dfa_streams, raw["time"], raw["hrv"])
    computed = {A1_STREAM: result.a1, SD_STREAM: result.sd, ARTIFACT_STREAM: result.artifacts_pct}
    values = {name: [v for v in data if v is not None] for name, data in computed.items()}
    streams = [ActivityStream(type=name, data=computed[name]) for name in computed if values[name]]
    if not streams:
        return RrDfa()

    info: dict[str, Any] = {
        "status": "uploaded",
        "streams": [s.type for s in streams],
        "avg_artifacts_pct": round(fmean(values[ARTIFACT_STREAM]), 1),
        "a1_coverage_pct": round(100 * len(values[A1_STREAM]) / len(result.a1)),
    }
    if values[A1_STREAM]:
        info["avg_a1"] = round(fmean(values[A1_STREAM]), 2)
    try:
        await client.update_activity_streams(
            activity_id, [{"type": s.type, "data": s.data} for s in streams]
        )
    except ICUAPIError as e:
        info["status"] = "computed_not_uploaded"
        info["reason"] = e.message
        info["hint"] = "The account needs a custom activity stream with each of these codes."
        return RrDfa(info, streams)
    return RrDfa(info)
