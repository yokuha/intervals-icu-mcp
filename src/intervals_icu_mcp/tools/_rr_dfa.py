"""Automatic DFA a1 streams for activities with RR intervals."""

import asyncio
from dataclasses import dataclass, field
from statistics import fmean
from typing import Any

from ..client import ICUAPIError, ICUClient
from ..models import Activity, ActivityStream

A1_STREAM = "RRDFAa1"
SD_STREAM = "RRDFAa1SD"
ARTIFACT_STREAM = "RRartifacts"
STREAMS = (A1_STREAM, SD_STREAM, ARTIFACT_STREAM)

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


async def ensure_rr_dfa(
    client: ICUClient, activity_id: str, activity: Activity | None = None
) -> RrDfa:
    """Compute and upload an activity's DFA a1 streams if it has RR intervals but lacks them.

    Only for activities of an athlete who has created the three custom streams. Never
    raises: a failure is reported in the result, so that the calling tool still answers.
    """
    if activity is None:
        try:
            activity = await client.get_activity(activity_id=activity_id)
        except ICUAPIError:
            return RrDfa()  # The calling tool reports its own error
    if done := _available(activity):
        return done
    if "hrv" not in (activity.stream_types or []):
        return RrDfa()
    try:
        if not await _has_custom_streams(client, activity.icu_athlete_id):
            return RrDfa()
        async with _lock:
            # A parallel call may have uploaded the streams in the meantime
            activity = await client.get_activity(activity_id=activity_id)
            return _available(activity) or await _compute_and_upload(client, activity_id)
    except Exception as e:
        reason = e.message if isinstance(e, ICUAPIError) else str(e)
        return RrDfa({"status": "failed", "reason": reason})


def _available(activity: Activity) -> RrDfa | None:
    present = [s for s in STREAMS if s in (activity.stream_types or [])]
    return RrDfa({"status": "available", "streams": present}) if present else None


async def _has_custom_streams(client: ICUClient, owner_id: str | None) -> bool:
    """Whether the activity's owner is the configured athlete and has created all streams.

    Compares with the owner of the custom streams instead of the configured athlete ID,
    since that may be an alias such as "0".
    """
    codes: set[str | None] = set()
    for item in await client.get_custom_items():
        if item.get("type") == "ACTIVITY_STREAM" and item.get("athlete_id") == owner_id:
            content: dict[str, Any] = item.get("content") or {}
            codes.add(content.get("code"))
    return codes.issuperset(STREAMS)


async def _compute_and_upload(client: ICUClient, activity_id: str) -> RrDfa:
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
        info["hint"] = "Uploading streams requires an Intervals.icu supporter subscription."
        return RrDfa(info, streams)
    return RrDfa(info)
