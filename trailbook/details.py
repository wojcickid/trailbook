"""More about one activity, read from what its source sent (the ``raw`` column).

Each source names things its own way: the Strava archive has the columns of ``activities.csv`` (text, display
names), the Strava API a SummaryActivity, Garmin its activity summary. :func:`extras` folds them into one
dict with the same keys and units for all of them; a key is missing when the source has no value for it.

Units: metres, seconds, m/s, °C, watts, kcal. Cadence is in steps per minute for running and walking (Strava
counts one leg, so its value is doubled) and in revolutions per minute for cycling.
"""

import json
from typing import Any

from . import sports

# Garmin's training effect labels → keys of the frontend texts
TE_LABELS = {
    "RECOVERY": "recovery",
    "AEROBIC_BASE": "base",
    "TEMPO": "tempo",
    "LACTATE_THRESHOLD": "threshold",
    "VO2MAX": "vo2max",
    "ANAEROBIC_CAPACITY": "anaerobic",
    "SPEED": "speed",
}


def _num(value: Any) -> float | None:
    """A number from JSON or from the archive CSV ("21.0", "", None); zero and junk count as missing."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value).strip().replace(",", "."))
    except ValueError:
        return None
    return number if number == number and number != 0 else None  # NaN and 0 are "no value"


def _text(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def _steps_cadence(group: str, value: float | None) -> float | None:
    """Strava's running cadence counts one leg; steps per minute count both."""
    return value * 2 if value and group in ("run", "walk") else value


def _archive(raw: dict[str, str], group: str) -> dict[str, Any]:
    humidity = _num(raw.get("Humidity"))
    weather = {
        "temperature": _num(raw.get("Weather Temperature")),
        "feels_like": _num(raw.get("Apparent Temperature")),
        "humidity": round(humidity * 100) if humidity and humidity <= 1 else humidity,
        "wind": _num(raw.get("Wind Speed")),
        "gust": _num(raw.get("Wind Gust")),
    }
    return {
        "description": _text(raw.get("Activity Description")),
        "gear": _text(raw.get("Activity Gear")),
        "calories": _num(raw.get("Calories")),
        "relative_effort": _num(raw.get("Relative Effort")),
        "max_speed": _num(raw.get("Max Speed")),
        "gap_speed": _num(raw.get("Average Grade Adjusted Pace")) if group == "run" else None,
        "cadence": _steps_cadence(group, _num(raw.get("Average Cadence"))),
        "steps": _num(raw.get("Total Steps")),
        "elevation_low": _num(raw.get("Elevation Low")),
        "elevation_high": _num(raw.get("Elevation High")),
        "elevation_loss": _num(raw.get("Elevation Loss")),
        "power": _num(raw.get("Average Watts")),
        "power_weighted": _num(raw.get("Weighted Average Power")),
        "temperature": _num(raw.get("Average Temperature")),
        "dirt_distance": _num(raw.get("Dirt Distance")),
        "weather": {k: v for k, v in weather.items() if v is not None} or None,
    }


def _strava_api(raw: dict[str, Any], group: str) -> dict[str, Any]:
    return {
        "description": _text(raw.get("description")),
        "calories": _num(raw.get("calories")),
        "relative_effort": _num(raw.get("suffer_score")),
        "max_speed": _num(raw.get("max_speed")),
        "cadence": _steps_cadence(group, _num(raw.get("average_cadence"))),
        "elevation_low": _num(raw.get("elev_low")),
        "elevation_high": _num(raw.get("elev_high")),
        "power": _num(raw.get("average_watts")),
        "power_weighted": _num(raw.get("weighted_average_watts")),
        "temperature": _num(raw.get("average_temp")),
    }


def _garmin(raw: dict[str, Any], group: str) -> dict[str, Any]:
    cadence = (
        raw.get("averageBikingCadenceInRevPerMinute")
        if group == "ride"
        else raw.get("averageRunningCadenceInStepsPerMinute")
    )
    zones = [round(_num(raw.get(f"hrTimeInZone_{i}")) or 0) for i in range(1, 6)]
    stride = _num(raw.get("avgStrideLength"))  # centimetres
    label = TE_LABELS.get(str(raw.get("trainingEffectLabel") or "").upper())
    return {
        "description": _text(raw.get("description")),
        "location": _text(raw.get("locationName")),
        "calories": _num(raw.get("calories")),
        "max_speed": _num(raw.get("maxSpeed")),
        "gap_speed": _num(raw.get("avgGradeAdjustedSpeed")) if group == "run" else None,
        "cadence": _num(cadence),
        "steps": _num(raw.get("steps")),
        "elevation_low": _num(raw.get("minElevation")),
        "elevation_high": _num(raw.get("maxElevation")),
        "elevation_loss": _num(raw.get("elevationLoss")),
        "power": _num(raw.get("avgPower")),
        "power_weighted": _num(raw.get("normPower")),
        "training_effect": _num(raw.get("aerobicTrainingEffect")),
        "anaerobic_effect": _num(raw.get("anaerobicTrainingEffect")),
        "training_effect_label": label,
        "training_load": _num(raw.get("activityTrainingLoad")),
        "vo2max": _num(raw.get("vO2MaxValue")),
        "hr_zones": zones if any(zones) else None,
        "stride_length": stride / 100 if stride else None,
        "ground_contact": _num(raw.get("avgGroundContactTime")),
        "vertical_oscillation": _num(raw.get("avgVerticalOscillation")),
        "vertical_ratio": _num(raw.get("avgVerticalRatio")),
        "body_battery": _num(raw.get("differenceBodyBattery")),
        "water": _num(raw.get("waterEstimated")),
    }


READERS = {"archive": _archive, "strava": _strava_api, "garmin": _garmin}


def extras(source: str, sport_type: str, raw: str | None) -> dict[str, Any]:
    """Everything known about the activity besides the columns of the ``activities`` table."""
    reader = READERS.get(source)
    if not reader or not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    found = reader(data, sports.group_of(sport_type))
    return {k: round(v, 2) if isinstance(v, float) else v for k, v in found.items() if v is not None}
