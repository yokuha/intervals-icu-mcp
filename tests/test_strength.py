"""Tests for strength exercises and sets on activities (the `strength` field)."""

import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import Response
from pydantic import ValidationError

from intervals_icu_mcp.tools._strength import StrengthInput, strength_block
from intervals_icu_mcp.tools.activities import (
    bulk_create_manual_activities,
    get_activity_details,
    update_activity,
)

_STRENGTH = {
    "exercises": [
        {
            "name": "Beinpresse einbeinig (links)",
            "measure": "weight_reps",
            "category": "legs",
            "muscles": ["quads", "glutes"],
            "superset": "2",
            "note": "Scheiben 40 kg",
            "sets": [
                {"type": "warmup", "kg": 51.6, "reps": 10, "rpe": 6},
                {"kg": 65.8, "reps": 6, "rpe": 7},
            ],
        },
        {
            "name": "Blackroll Beine",
            "measure": "time",
            "category": "legs",
            "sets": [{"seconds": 150}],
        },
    ]
}


def _make_ctx(mock_config):
    ctx = MagicMock()
    ctx.get_state = AsyncMock(return_value=mock_config)
    return ctx


class TestStrengthInput:
    def test_rejects_unknown_muscle(self):
        bad = json.loads(json.dumps(_STRENGTH))
        bad["exercises"][0]["muscles"] = ["quadriceps"]
        with pytest.raises(ValidationError):
            StrengthInput.model_validate(bad)

    def test_rejects_exercise_without_sets(self):
        with pytest.raises(ValidationError):
            StrengthInput.model_validate({"exercises": [{"name": "Klimmzüge", "sets": []}]})


class TestStrengthBlock:
    def test_none_without_exercises(self):
        assert strength_block(None) is None
        assert strength_block({"exercises": []}) is None

    def test_drops_nulls_and_keeps_source(self):
        block = strength_block(
            {
                "source": "HEVY",
                "exercises": [
                    {
                        "id": "x1",
                        "name": "Klimmzüge",
                        "measure": "reps",
                        "muscles": [],
                        "rest": None,
                        "sets": [{"type": "normal", "reps": 4, "kg": None, "start_at": 12}],
                    }
                ],
            }
        )
        assert block == {
            "exercises": [
                {"name": "Klimmzüge", "measure": "reps", "sets": [{"type": "normal", "reps": 4}]}
            ],
            "source": "HEVY",
        }


class TestUpdateActivityStrength:
    async def test_strength_sent_and_summarized(self, mock_config, respx_mock):
        route = respx_mock.put("/activity/a1").mock(
            return_value=Response(
                200,
                json={
                    "id": "a1",
                    "name": "Kraft",
                    "type": "WeightTraining",
                    "start_date_local": "2026-12-10T19:32:51",
                    "strength": _STRENGTH,
                    "kg_lifted": 911.2,
                },
            )
        )

        result = await update_activity(
            activity_id="a1",
            strength=StrengthInput.model_validate(_STRENGTH),
            ctx=_make_ctx(mock_config),
        )

        sent = json.loads(route.calls[0].request.content)
        assert set(sent) == {"strength"}
        first = sent["strength"]["exercises"][0]
        assert first["sets"][1] == {"type": "normal", "kg": 65.8, "reps": 6, "rpe": 7.0}
        assert "per_side" not in first  # unset fields are not sent
        data = json.loads(result)["data"]
        assert data["strength"] == {"exercises": 2, "sets": 3}
        assert data["kg_lifted"] == 911.2


class TestGetActivityDetailsStrength:
    async def test_strength_and_kg_lifted_in_details(self, mock_config, respx_mock):
        respx_mock.get("/activity/a1").mock(
            return_value=Response(
                200,
                json={
                    "id": "a1",
                    "name": "Kraft",
                    "type": "WeightTraining",
                    "start_date_local": "2026-12-10T19:32:51",
                    "strength": _STRENGTH,
                    "kg_lifted": 911.2,
                },
            )
        )

        result = await get_activity_details(activity_id="a1", ctx=_make_ctx(mock_config))

        data = json.loads(result)["data"]
        assert data["kg_lifted"] == 911.2
        exercises = data["strength"]["exercises"]
        assert [e["name"] for e in exercises] == ["Beinpresse einbeinig (links)", "Blackroll Beine"]
        assert exercises[1]["sets"] == [{"seconds": 150}]

    async def test_no_strength_block_for_ride(self, mock_config, respx_mock):
        respx_mock.get("/activity/a2").mock(
            return_value=Response(
                200, json={"id": "a2", "type": "Ride", "start_date_local": "2026-12-10T08:00:00"}
            )
        )

        result = await get_activity_details(activity_id="a2", ctx=_make_ctx(mock_config))

        data = json.loads(result)["data"]
        assert "strength" not in data
        assert "kg_lifted" not in data


class TestBulkCreateStrength:
    async def test_valid_strength_passed_through(self, mock_config, respx_mock):
        route = respx_mock.post("/athlete/i123456/activities/manual/bulk").mock(
            return_value=Response(
                200,
                json=[{"id": "a9", "name": "Kraft", "start_date_local": "2026-12-10T19:30:00"}],
            )
        )
        activity = {
            "start_date_local": "2026-12-10T19:30:00",
            "type": "WeightTraining",
            "name": "Kraft",
            "strength": _STRENGTH,
        }

        result = await bulk_create_manual_activities(
            activities_json=json.dumps([activity]), ctx=_make_ctx(mock_config)
        )

        assert json.loads(result)["data"]["count"] == 1
        sent = json.loads(route.calls[0].request.content)
        assert sent[0]["strength"]["exercises"][1]["sets"] == [{"type": "normal", "seconds": 150}]

    async def test_invalid_strength_rejected_before_api_call(self, mock_config, respx_mock):
        route = respx_mock.post("/athlete/i123456/activities/manual/bulk").mock(
            return_value=Response(200, json=[])
        )
        activity = {
            "start_date_local": "2026-12-10T19:30:00",
            "type": "WeightTraining",
            "strength": {"exercises": [{"name": "X", "category": "mobility", "sets": [{}]}]},
        }

        result = await bulk_create_manual_activities(
            activities_json=json.dumps([activity]), ctx=_make_ctx(mock_config)
        )

        error = json.loads(result)["error"]
        assert error["type"] == "validation_error"
        assert "Activity 0" in error["message"]
        assert not route.called
