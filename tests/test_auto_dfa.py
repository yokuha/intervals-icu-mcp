"""Tests for the automatic DFA a1 upload (INTERVALS_ICU_AUTO_DFA)."""

import asyncio
import json
import random
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import Response

from intervals_icu_mcp.auth import ICUConfig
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


@pytest.fixture
def auto_config(mock_config):
    return mock_config.model_copy(update={"intervals_icu_auto_dfa": True})


class FakeActivity:
    """An activity whose streams can be read and uploaded."""

    def __init__(self, router, *, owner="i123456", hrv=True, upload_status=200):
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
        router.get("/athlete/i123456/custom-item").mock(return_value=Response(200, json=[]))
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


def test_setting_is_off_by_default(monkeypatch):
    assert ICUConfig().intervals_icu_auto_dfa is False
    monkeypatch.setenv("INTERVALS_ICU_AUTO_DFA", "true")
    assert ICUConfig().intervals_icu_auto_dfa is True


async def test_nothing_happens_when_off(mock_config, respx_mock):
    activity = FakeActivity(respx_mock)
    data = json.loads(await get_activity_details("a1", ctx=_ctx(mock_config)))["data"]
    assert "rr_dfa" not in data
    assert not activity.upload.called


@pytest.mark.parametrize(
    "tool", [get_activity_details, get_activity_streams, get_activity_intervals]
)
async def test_opening_an_activity_uploads_once(tool, auto_config, respx_mock):
    activity = FakeActivity(respx_mock)
    first = json.loads(await tool("a1", ctx=_ctx(auto_config)))["data"]["rr_dfa"]
    assert first["status"] == "uploaded"
    assert first["streams"] == CODES
    assert 0.4 < first["avg_a1"] < 0.8
    assert all(len(activity.streams[c]) == SECONDS for c in CODES)

    second = json.loads(await tool("a1", ctx=_ctx(auto_config)))["data"]["rr_dfa"]
    assert second == {"status": "available", "streams": CODES}
    assert activity.upload.call_count == 1


async def test_fresh_streams_are_used_in_the_same_answer(auto_config, respx_mock):
    FakeActivity(respx_mock)
    streams = json.loads(
        await get_activity_streams("a1", streams=["RRDFAa1"], ctx=_ctx(auto_config))
    )["data"]["streams"]
    assert len(streams["RRDFAa1"]) == SECONDS


async def test_parallel_calls_compute_once(auto_config, respx_mock):
    activity = FakeActivity(respx_mock)
    await asyncio.gather(
        get_activity_details("a1", ctx=_ctx(auto_config)),
        get_activity_streams("a1", ctx=_ctx(auto_config)),
        get_activity_intervals("a1", ctx=_ctx(auto_config)),
    )
    assert activity.upload.call_count == 1


async def test_failed_upload_still_returns_the_values(auto_config, respx_mock):
    FakeActivity(respx_mock, upload_status=422)
    data = json.loads(await get_activity_streams("a1", streams=["RRDFAa1"], ctx=_ctx(auto_config)))[
        "data"
    ]
    assert data["rr_dfa"]["status"] == "computed_not_uploaded"
    assert data["rr_dfa"]["reason"]
    assert list(data["streams"]) == ["RRDFAa1"]

    stats = json.loads(
        await get_activity_window_stats("a1", parts=1, streams=["RRDFAa1"], ctx=_ctx(auto_config))
    )["data"]
    assert stats["rr_dfa"]["status"] == "computed_not_uploaded"
    assert "missing_streams" not in stats


@pytest.mark.parametrize("kwargs", [{"owner": "i999"}, {"hrv": False}])
async def test_other_athletes_and_activities_without_rr_are_left_alone(
    kwargs, auto_config, respx_mock
):
    activity = FakeActivity(respx_mock, **kwargs)
    data = json.loads(await get_activity_details("a1", ctx=_ctx(auto_config)))["data"]
    assert "rr_dfa" not in data
    assert not activity.upload.called


async def test_unexpected_failure_does_not_break_the_tool(auto_config, respx_mock, monkeypatch):
    FakeActivity(respx_mock)

    def explode(*_args):
        raise ValueError("boom")

    monkeypatch.setattr("intervals_icu_mcp.dfa.compute_dfa_streams", explode)
    data = json.loads(await get_activity_details("a1", ctx=_ctx(auto_config)))["data"]
    assert data["name"] == "Ride"
    assert data["rr_dfa"] == {"status": "failed", "reason": "boom"}
