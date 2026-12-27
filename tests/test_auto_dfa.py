"""Tests for the automatic DFA a1 upload."""

import asyncio
import json
import random
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import Response

from intervals_icu_mcp.tools.activities import get_activity_details
from intervals_icu_mcp.tools.activity_analysis import (
    get_activity_intervals,
    get_activity_streams,
    get_activity_window_stats,
)

CODES = ["RRDFAa1", "RRDFAa1SD", "RRartifacts"]
SECONDS = 400


def _ctx(config):
    ctx = MagicMock()
    ctx.get_state = AsyncMock(return_value=config)
    return ctx


class FakeActivity:
    """An activity whose streams can be read and uploaded."""

    def __init__(
        self,
        router,
        *,
        owner="i123456",
        hrv=True,
        upload_status=200,
        codes=CODES,
        athlete="i123456",
    ):
        rng = random.Random(1)
        self.streams: dict[str, list] = {"time": list(range(SECONDS))}
        if hrv:
            self.streams["hrv"] = [
                [500 + rng.gauss(0, 10), 500 + rng.gauss(0, 10)] for _ in range(SECONDS)
            ]
        self.owner = owner
        self.upload_status = upload_status
        router.get("/activity/a1").mock(side_effect=self._activity)
        router.get("/activity/a1/streams.json").mock(side_effect=self._read)
        router.get("/activity/a1/intervals").mock(
            return_value=Response(200, json={"icu_intervals": [{"id": 1, "type": "WORK"}]})
        )
        router.get("/activity/a1/interval-stats").mock(return_value=Response(200, json={}))
        router.get("/activity/a1/power-vs-hr.json").mock(return_value=Response(404))
        items = [
            {"type": "ACTIVITY_STREAM", "athlete_id": "i123456", "content": {"code": c}}
            for c in codes
        ]
        self.items = router.get(f"/athlete/{athlete}/custom-item").mock(
            return_value=Response(200, json=items)
        )
        self.upload = router.put("/activity/a1/streams").mock(side_effect=self._write)

    def _activity(self, request):
        return Response(
            200,
            json={
                "id": "a1",
                "name": "Ride",
                "start_date_local": "2026-12-26T10:00:00",
                "icu_athlete_id": self.owner,
                "stream_types": list(self.streams),
            },
        )

    def _read(self, request):
        types = request.url.params.get("types")
        names = types.split(",") if types else list(self.streams)
        return Response(
            200, json=[{"type": n, "data": self.streams[n]} for n in names if n in self.streams]
        )

    def _write(self, request):
        if self.upload_status != 200:
            return Response(self.upload_status, json={"error": "Unknown stream"})
        sent = {s["type"]: s["data"] for s in json.loads(request.content)}
        self.streams.update(sent)
        return Response(200, json={"updated": list(sent), "deleted": []})


@pytest.mark.parametrize("codes", [[], CODES[:2]])
async def test_nothing_happens_without_the_custom_streams(codes, mock_config, respx_mock):
    activity = FakeActivity(respx_mock, codes=codes)
    data = json.loads(await get_activity_details("a1", ctx=_ctx(mock_config)))["data"]
    assert "rr_dfa" not in data
    assert activity.items.called
    assert not activity.upload.called


async def test_works_with_the_athlete_id_alias_0(mock_config, respx_mock):
    activity = FakeActivity(respx_mock, athlete="0")
    config = mock_config.model_copy(update={"intervals_icu_athlete_id": "0"})
    data = json.loads(await get_activity_details("a1", ctx=_ctx(config)))["data"]
    assert data["rr_dfa"]["status"] == "uploaded"
    assert activity.upload.call_count == 1


@pytest.mark.parametrize(
    "tool", [get_activity_details, get_activity_streams, get_activity_intervals]
)
async def test_opening_an_activity_uploads_once(tool, mock_config, respx_mock):
    activity = FakeActivity(respx_mock)
    first = json.loads(await tool("a1", ctx=_ctx(mock_config)))["data"]["rr_dfa"]
    assert first["status"] == "uploaded"
    assert first["streams"] == CODES
    assert 0.4 < first["avg_a1"] < 0.8
    assert all(len(activity.streams[c]) == SECONDS for c in CODES)

    second = json.loads(await tool("a1", ctx=_ctx(mock_config)))["data"]["rr_dfa"]
    assert second == {"status": "available", "streams": CODES}
    assert activity.upload.call_count == 1


async def test_fresh_streams_are_used_in_the_same_answer(mock_config, respx_mock):
    FakeActivity(respx_mock)
    streams = json.loads(
        await get_activity_streams("a1", streams=["RRDFAa1"], ctx=_ctx(mock_config))
    )["data"]["streams"]
    assert len(streams["RRDFAa1"]) == SECONDS


async def test_parallel_calls_compute_once(mock_config, respx_mock):
    activity = FakeActivity(respx_mock)
    await asyncio.gather(
        get_activity_details("a1", ctx=_ctx(mock_config)),
        get_activity_streams("a1", ctx=_ctx(mock_config)),
        get_activity_intervals("a1", ctx=_ctx(mock_config)),
    )
    assert activity.upload.call_count == 1


async def test_failed_upload_still_returns_the_values(mock_config, respx_mock):
    FakeActivity(respx_mock, upload_status=422)
    data = json.loads(await get_activity_streams("a1", streams=["RRDFAa1"], ctx=_ctx(mock_config)))[
        "data"
    ]
    assert data["rr_dfa"]["status"] == "computed_not_uploaded"
    assert data["rr_dfa"]["reason"]
    assert list(data["streams"]) == ["RRDFAa1"]

    stats = json.loads(
        await get_activity_window_stats("a1", parts=1, streams=["RRDFAa1"], ctx=_ctx(mock_config))
    )["data"]
    assert stats["rr_dfa"]["status"] == "computed_not_uploaded"
    assert "missing_streams" not in stats


@pytest.mark.parametrize("kwargs", [{"owner": "i999"}, {"hrv": False}])
async def test_other_athletes_and_activities_without_rr_are_left_alone(
    kwargs, mock_config, respx_mock
):
    activity = FakeActivity(respx_mock, **kwargs)
    data = json.loads(await get_activity_details("a1", ctx=_ctx(mock_config)))["data"]
    assert "rr_dfa" not in data
    assert not activity.upload.called


async def test_unexpected_failure_does_not_break_the_tool(mock_config, respx_mock, monkeypatch):
    FakeActivity(respx_mock)

    def explode(*_args):
        raise ValueError("boom")

    monkeypatch.setattr("intervals_icu_mcp.dfa.compute_dfa_streams", explode)
    data = json.loads(await get_activity_details("a1", ctx=_ctx(mock_config)))["data"]
    assert data["name"] == "Ride"
    assert data["rr_dfa"] == {"status": "failed", "reason": "boom"}
