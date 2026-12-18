"""Strength-training sets for activity tools.

Intervals.icu stores a strength session's exercises and sets on the activity's
``strength`` field, the format Hevy syncs in. The web app shows them like a Hevy
session, with a muscle-group chart, and derives ``kg_lifted`` from them.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

Muscle = Literal[
    "abductors",
    "abs",
    "adductors",
    "biceps",
    "brachialis",
    "calves",
    "chest",
    "forearms",
    "glutes",
    "hamstrings",
    "hip-flexors",
    "lats",
    "lower-back",
    "neck",
    "obliques",
    "quads",
    "serratus",
    "shoulders",
    "soleus",
    "tibialis",
    "traps",
    "triceps",
]


class StrengthSetInput(BaseModel):
    """One set of an exercise."""

    type: Literal["normal", "warmup", "drop", "failure"] = "normal"
    reps: int | None = Field(default=None, ge=0)
    kg: float | None = Field(default=None, ge=0, description="Load in kg")
    seconds: int | None = Field(default=None, ge=0, description="For time-based exercises")
    meters: float | None = Field(default=None, ge=0)
    rpe: float | None = Field(default=None, ge=0, le=10)


class StrengthExerciseInput(BaseModel):
    """One exercise with its sets, in session order."""

    name: str
    measure: Literal[
        "weight_reps",
        "assisted_reps",
        "weighted_reps",
        "reps",
        "time",
        "weight_time",
        "distance_time",
        "weight_distance",
    ] = "weight_reps"
    category: (
        Literal[
            "abs",
            "arms",
            "back",
            "calves",
            "cardio",
            "chest",
            "endurance",
            "full-body",
            "legs",
            "shoulders",
        ]
        | None
    ) = None
    muscles: list[Muscle] | None = Field(default=None, description="Primary muscles")
    secondary: list[Muscle] | None = Field(default=None, description="Secondary muscles")
    per_side: bool | None = Field(default=None, description="Each set counts for both sides")
    superset: str | None = Field(
        default=None, description="Same value groups exercises into one superset"
    )
    rest: int | None = Field(default=None, ge=0, description="Rest between sets in seconds")
    note: str | None = None
    sets: list[StrengthSetInput] = Field(min_length=1)


class StrengthInput(BaseModel):
    """A strength session's exercises; replaces any exercises already on the activity."""

    exercises: list[StrengthExerciseInput]


def strength_payload(strength: StrengthInput) -> dict[str, Any]:
    """The ``strength`` value to send to the API, without unset fields."""
    return strength.model_dump(exclude_none=True)


_EXERCISE_FIELDS = (
    "name",
    "measure",
    "category",
    "muscles",
    "secondary",
    "per_side",
    "superset",
    "rest",
    "note",
)
_SET_FIELDS = ("type", "reps", "kg", "seconds", "meters", "rpe")


def strength_block(strength: dict[str, Any] | None) -> dict[str, Any] | None:
    """Compact view of an activity's ``strength`` field, or None when it holds no exercises."""
    exercises: list[dict[str, Any]] = (strength or {}).get("exercises") or []
    if not exercises:
        return None

    compact: list[dict[str, Any]] = []
    for exercise in exercises:
        item = {k: exercise[k] for k in _EXERCISE_FIELDS if exercise.get(k) not in (None, [])}
        sets: list[dict[str, Any]] = exercise.get("sets") or []
        item["sets"] = [{k: s[k] for k in _SET_FIELDS if s.get(k) is not None} for s in sets]
        compact.append(item)

    block: dict[str, Any] = {"exercises": compact}
    if strength and strength.get("source"):
        block["source"] = strength["source"]
    return block
