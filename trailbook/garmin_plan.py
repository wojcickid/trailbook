"""Planned workouts sent to the Garmin Connect calendar (experimental, like :mod:`trailbook.garmin`).

A workout may carry its own steps (``steps``, a small JSON format of Trailbook's own, checked by
:func:`check_steps`); without them it goes as one step over its distance or time. Garmin keeps workouts in a
library (templates) and puts them on calendar days; workouts with the same content share one template, so the
list on the watch stays short. The watch picks the calendar up when it syncs.

Sending only happens when asked (a button), in the background, a request at a time with a short pause between
workouts; when Garmin starts refusing (429) the rest waits for the next try.
"""

import hashlib
import json
import logging
import re
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .db import Database
from .garmin import GarminError, GarminSync

log = logging.getLogger("trailbook.garmin")

STEP_TYPES = {"warmup": 1, "cooldown": 2, "interval": 3, "recovery": 4, "rest": 5, "other": 7}
MAX_STEPS = 50  # Garmin's limit, counting a repeat group and each step inside it once
EASY_PACE = 390  # s/km, to estimate how long a workout over a distance takes
PAUSE = 0.5  # seconds between two workouts sent
STOPPING = ("rate_limited", "login", "unavailable")  # errors that end a run; others fail one workout

RUN = {"sportTypeId": 1, "sportTypeKey": "running", "displayOrder": 1}
STRENGTH = {"sportTypeId": 5, "sportTypeKey": "strength_training", "displayOrder": 5}
CARDIO = {"sportTypeId": 6, "sportTypeKey": "cardio_training", "displayOrder": 6}
SPORTS = {"easy": RUN, "long": RUN, "quality": RUN, "race": RUN, "strength": STRENGTH, "cross": CARDIO}

END_LAP = {"conditionTypeId": 1, "conditionTypeKey": "lap.button", "displayOrder": 1, "displayable": True}
END_TIME = {"conditionTypeId": 2, "conditionTypeKey": "time", "displayOrder": 2, "displayable": True}
END_DISTANCE = {"conditionTypeId": 3, "conditionTypeKey": "distance", "displayOrder": 3, "displayable": True}
END_ITERATIONS = {
    "conditionTypeId": 7,
    "conditionTypeKey": "iterations",
    "displayOrder": 7,
    "displayable": False,
}
END_REPS = {"conditionTypeId": 10, "conditionTypeKey": "reps", "displayOrder": 10, "displayable": True}
NO_TARGET = {"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target", "displayOrder": 1}
HR_TARGET = {"workoutTargetTypeId": 4, "workoutTargetTypeKey": "heart.rate.zone", "displayOrder": 4}
PACE_TARGET = {"workoutTargetTypeId": 6, "workoutTargetTypeKey": "pace.zone", "displayOrder": 6}
KILOGRAM = {"unitId": 8, "unitKey": "kilogram", "factor": 1000.0}

EXERCISE = re.compile(r"^[A-Z0-9_]{2,60}/[A-Z0-9_]{2,80}$")


class StepsError(ValueError):
    """``path`` points at the step ("3.2": the second step inside the third), ``code`` says what is wrong."""

    def __init__(self, path: str, code: str):
        super().__init__(f"step {path}: {code}")
        self.path, self.code = path, code


# --- steps ------------------------------------------------------------------------------------


def _number(step: dict[str, Any], key: str, path: str, low: float, high: float, whole: bool = False) -> None:
    value = step.get(key)
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int | float) or not low <= value <= high:
        raise StepsError(path, key)
    if whole and value != int(value):
        raise StepsError(path, key)


def _range(step: dict[str, Any], key: str, path: str, low: float, high: float) -> None:
    value = step.get(key)
    if value is None:
        return
    if (
        not isinstance(value, list)
        or len(value) != 2
        or not all(isinstance(v, int | float) and not isinstance(v, bool) and low <= v <= high for v in value)
        or value[0] > value[1]
    ):
        raise StepsError(path, key)


def _known_exercise(name: str) -> bool:
    """True when the exercise is in Garmin's catalog, or the catalog is not installed to say otherwise."""
    try:
        from garminconnect.exercises import EXERCISES
    except ImportError:
        return True
    return any(f"{e['category']}/{e['exercise']}" == name for e in EXERCISES)


def _check_step(step: Any, path: str, kind: str) -> None:
    if not isinstance(step, dict):
        raise StepsError(path, "step")
    allowed = {"type", "distance", "time", "hr", "pace", "note"}
    if "exercise" in step:
        if kind != "strength":
            raise StepsError(path, "exercise_kind")
        name = step["exercise"]
        if not isinstance(name, str) or not EXERCISE.match(name) or not _known_exercise(name):
            raise StepsError(path, "exercise")
        allowed = {"exercise", "sets", "reps", "time", "rest", "weight", "note"}
        if ("reps" in step) == ("time" in step):
            raise StepsError(path, "reps_or_time")
        _number(step, "sets", path, 1, 30, whole=True)
        _number(step, "reps", path, 1, 1000, whole=True)
        _number(step, "rest", path, 0, 3600)
        _number(step, "weight", path, 0.1, 500)
    else:
        if step.get("type") not in STEP_TYPES:
            raise StepsError(path, "type")
        if "distance" in step and "time" in step:
            raise StepsError(path, "distance_or_time")
        if "hr" in step and "pace" in step:
            raise StepsError(path, "hr_or_pace")
        _number(step, "distance", path, 1, 1_000_000)
        _range(step, "hr", path, 30, 250)
        _range(step, "pace", path, 60, 3600)
    _number(step, "time", path, 1, 7 * 86400)
    if "note" in step and (not isinstance(step["note"], str) or len(step["note"]) > 200):
        raise StepsError(path, "note")
    if set(step) - allowed:
        raise StepsError(path, "unknown:" + ",".join(sorted(set(step) - allowed)))


def check_steps(steps: Any, kind: str) -> list[dict[str, Any]] | None:
    """Checks a workout's steps; returns them (``None`` for none) or raises :class:`StepsError`."""
    if steps is None or steps == []:
        return None
    if not isinstance(steps, list):
        raise StepsError("", "list")
    if kind == "rest":
        raise StepsError("", "rest")
    count = 0
    for i, step in enumerate(steps, 1):
        if isinstance(step, dict) and "repeat" in step:
            if set(step) - {"repeat", "steps", "skip_last_rest"}:
                raise StepsError(
                    str(i), "unknown:" + ",".join(sorted(set(step) - {"repeat", "steps", "skip_last_rest"}))
                )
            _number(step, "repeat", str(i), 1, 100, whole=True)
            inner = step.get("steps")
            if (
                not isinstance(inner, list)
                or not inner
                or "skip_last_rest" in step
                and not isinstance(step["skip_last_rest"], bool)
            ):
                raise StepsError(str(i), "repeat")
            for j, child in enumerate(inner, 1):
                if isinstance(child, dict) and "repeat" in child:
                    raise StepsError(f"{i}.{j}", "nested_repeat")
                _check_step(child, f"{i}.{j}", kind)
            count += 1 + len(inner)
        else:
            _check_step(step, str(i), kind)
            count += _size(step)
    if count > MAX_STEPS:
        raise StepsError("", "too_many")
    return steps


def _size(step: dict[str, Any]) -> int:
    """Garmin steps one step takes: an exercise in sets is a repeat group of the exercise and a rest."""
    if "exercise" in step and (step.get("sets") or 1) > 1:
        return 2 + bool(step.get("rest"))
    return 1 + bool("exercise" in step and step.get("rest"))


def default_steps(w: dict[str, Any]) -> list[dict[str, Any]]:
    """One step over the planned distance or time (or until the lap button)."""
    step: dict[str, Any] = {
        "type": "interval" if w["kind"] in ("easy", "long", "quality", "race") else "other"
    }
    if w.get("distance"):
        step["distance"] = w["distance"]
    elif w.get("duration"):
        step["time"] = w["duration"]
    return [step]


# --- Garmin workouts --------------------------------------------------------------------------


class _Order:
    def __init__(self) -> None:
        self.n = 0

    def next(self) -> int:
        self.n += 1
        return self.n


def _executable(step: dict[str, Any], order: _Order) -> dict[str, Any]:
    kind = step.get("type", "interval")
    out: dict[str, Any] = {
        "type": "ExecutableStepDTO",
        "stepOrder": order.next(),
        "stepType": {"stepTypeId": STEP_TYPES[kind], "stepTypeKey": kind, "displayOrder": STEP_TYPES[kind]},
        "targetType": NO_TARGET,
    }
    if "distance" in step:
        out |= {"endCondition": END_DISTANCE, "endConditionValue": float(step["distance"])}
    elif "time" in step:
        out |= {"endCondition": END_TIME, "endConditionValue": float(step["time"])}
    else:
        out["endCondition"] = END_LAP
    if "hr" in step:
        out |= {
            "targetType": HR_TARGET,
            "targetValueOne": float(step["hr"][0]),
            "targetValueTwo": float(step["hr"][1]),
        }
    elif "pace" in step:  # in m/s, the slower pace first
        slow, fast = step["pace"][1], step["pace"][0]
        out |= {"targetType": PACE_TARGET, "targetValueOne": 1000 / slow, "targetValueTwo": 1000 / fast}
    if step.get("note"):
        out["description"] = step["note"]
    return out


def _repeat(
    times: int, children: list[Any], order: int, skip_last_rest: bool | None = None
) -> dict[str, Any]:
    out = {
        "type": "RepeatGroupDTO",
        "stepOrder": order,
        "stepType": {"stepTypeId": 6, "stepTypeKey": "repeat", "displayOrder": 6},
        "numberOfIterations": times,
        "workoutSteps": children,
        "endCondition": END_ITERATIONS,
        "endConditionValue": float(times),
        "smartRepeat": False,
    }
    if skip_last_rest is not None:
        out["skipLastRestStep"] = skip_last_rest
    return out


def _rest(seconds: float, order: _Order) -> dict[str, Any]:
    return {
        "type": "ExecutableStepDTO",
        "stepOrder": order.next(),
        "stepType": {"stepTypeId": 5, "stepTypeKey": "rest", "displayOrder": 5},
        "endCondition": END_TIME,
        "endConditionValue": float(seconds),
        "targetType": NO_TARGET,
    }


def _exercise(step: dict[str, Any], order: _Order) -> list[dict[str, Any]]:
    """An exercise, in sets with a rest after each (a repeat group, like Garmin's own editor makes)."""
    sets, rest = step.get("sets") or 1, step.get("rest") or 0
    group = order.next() if sets > 1 else None
    category, name = step["exercise"].split("/")
    out = {
        "type": "ExecutableStepDTO",
        "stepOrder": order.next(),
        "stepType": {"stepTypeId": 3, "stepTypeKey": "interval", "displayOrder": 3},
        "targetType": NO_TARGET,
        "category": category,
        "exerciseName": name,
    }
    if "reps" in step:
        out |= {"endCondition": END_REPS, "endConditionValue": float(step["reps"])}
    else:
        out |= {"endCondition": END_TIME, "endConditionValue": float(step["time"])}
    if step.get("weight"):
        # Garmin shows weightValue as kilograms despite the unit's factor (python-garminconnect multiplies by
        # 1000 and the watch then says 12 000 kg), so the value goes as it is
        out |= {"weightValue": float(step["weight"]), "weightUnit": KILOGRAM}
    if step.get("note"):
        out["description"] = step["note"]
    steps = [out] + ([_rest(rest, order)] if rest else [])
    return [_repeat(sets, steps, group)] if group else steps


def _garmin_steps(steps: list[dict[str, Any]], order: _Order) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for step in steps:
        if "repeat" in step:
            group = order.next()
            children = [c for child in step["steps"] for c in _one(child, order)]
            out.append(_repeat(step["repeat"], children, group, step.get("skip_last_rest")))
        else:
            out.extend(_one(step, order))
    return out


def _one(step: dict[str, Any], order: _Order) -> list[dict[str, Any]]:
    return _exercise(step, order) if "exercise" in step else [_executable(step, order)]


def workout_name(w: dict[str, Any], imperial: bool = False) -> str:
    name = w["title"]
    if w.get("distance"):
        value = w["distance"] / (1609.344 if imperial else 1000)
        name += f" {round(value, 1):g} {'mi' if imperial else 'km'}"
    elif w.get("duration"):
        name += f" {round(w['duration'] / 60):g} min"
    return name[:80]


def to_garmin(w: dict[str, Any], imperial: bool = False) -> dict[str, Any] | None:
    """The Garmin workout (the JSON its API takes) for a planned workout; ``None`` for a rest day."""
    sport = SPORTS.get(w["kind"])
    if sport is None:
        return None
    steps = w.get("steps") or default_steps(w)
    estimate = w.get("duration") or (round(w["distance"] / 1000 * EASY_PACE) if w.get("distance") else 0)
    return {
        "workoutName": workout_name(w, imperial),
        "description": (w.get("notes") or "")[:1000] or None,
        "sportType": sport,
        "estimatedDurationInSecs": int(estimate),
        "author": {},
        "workoutSegments": [
            {"segmentOrder": 1, "sportType": sport, "workoutSteps": _garmin_steps(steps, _Order())}
        ],
    }


def fingerprint(workout: dict[str, Any]) -> str:
    """Short hash of a Garmin workout's content: the same content shares one template."""
    text = json.dumps(workout, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


# --- sending ----------------------------------------------------------------------------------


@dataclass
class SendState:
    running: bool = False
    total: int = 0  # workouts in the current/last run
    done: int = 0
    sent: int = 0
    removed: int = 0
    failed: int = 0
    error: str | None = None
    error_code: str | None = None
    finished: float = 0


class PlanSender:
    """Sends planned workouts to the Garmin calendar and takes them off it, in a background thread."""

    def __init__(self, db: Database, garmin: GarminSync, pause: float = PAUSE, clock=time.time):
        self.db = db
        self.garmin = garmin
        self.pause = pause
        self.clock = clock
        self.state = SendState()
        self._queue: list[tuple[str, Any]] = []  # send (id, again), remove id, unschedule (entry id, sent)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def status(self) -> dict[str, Any]:
        return asdict(self.state)

    def today(self) -> str:
        """Today in the athlete's time zone (from the Garmin connection), not the server's."""
        tz = (self.garmin.settings() or {}).get("tz") or "UTC"
        try:
            zone = ZoneInfo(tz)
        except ZoneInfoNotFoundError:
            zone = ZoneInfo("UTC")
        return datetime.fromtimestamp(self.clock(), zone).date().isoformat()

    def workout(self, w: dict[str, Any]) -> dict[str, Any] | None:
        return to_garmin(w, self.db.get("units", "metric") == "imperial")

    def garmin_state(self, w: dict[str, Any]) -> str | None:
        """sent, changed (edited after sending), error or None (never sent)."""
        if w.get("garmin_error"):
            return "error"
        if not w.get("garmin_sent"):
            return None
        workout = self.workout(w)
        current = f"{fingerprint(workout)}@{w['date']}" if workout else None
        return "sent" if current == w["garmin_sent"] else "changed"

    # --- asking -------------------------------------------------------------------------------

    def _connected(self) -> None:
        if self.garmin.settings() is None:
            raise GarminError("not connected", "login")

    def send(self, ids: list[int], again: bool = False) -> int:
        """Queues workouts to send; ``again`` also sends those already in the calendar (a fresh entry)."""
        self._connected()
        rows = [w for w in (self.db.workout(i) for i in ids) if w and w["kind"] != "rest"]
        todo = [w for w in rows if again or self.garmin_state(w) != "sent"]
        self._add([("send", (w["id"], again)) for w in todo])
        return len(todo)

    def remove(self, workout_id: int) -> None:
        """Takes a workout off the Garmin calendar (the workout stays in the plan)."""
        self._connected()
        self._add([("remove", workout_id)])

    def forget(self, rows: list[dict[str, Any]], from_garmin: bool) -> None:
        """For workouts deleted from the plan: their calendar entries are taken off Garmin too, or left there
        (and their templates kept, since an entry left on Garmin still uses its template)."""
        sent = [w for w in rows if w.get("garmin_schedule")]
        if not sent:
            return
        if from_garmin and self.garmin.settings() is not None:
            self._add([("unschedule", (w["garmin_schedule"], w["garmin_sent"])) for w in sent])
        else:
            self.db.keep_garmin_templates({w["garmin_sent"].split("@")[0] for w in sent if w["garmin_sent"]})

    def _add(self, tasks: list[tuple[str, Any]]) -> None:
        if not tasks:
            return
        with self._lock:
            start = not self.state.running  # a running thread takes new tasks before it ends
            if start:
                self.state = SendState(running=True)
            self._queue.extend(tasks)
            self.state.total += len(tasks)
            if start:
                self._thread = threading.Thread(target=self._run, name="trailbook-garmin-plan", daemon=True)
                self._thread.start()

    def wait(self, timeout: float = 10) -> None:
        """For tests: until the queue is done."""
        if self._thread:
            self._thread.join(timeout)

    def stop(self) -> None:
        self._stop.set()

    # --- working ------------------------------------------------------------------------------

    def _run(self) -> None:
        try:
            client = self.garmin.client_factory(self.garmin.token_dir)
            client.resume()
            while True:
                with self._lock:
                    if not self._queue or self._stop.is_set():
                        self._finish()
                        return
                    what, arg = self._queue.pop(0)
                try:
                    if what == "send":
                        self._send(client, *arg)
                    elif what == "remove":
                        self._remove(client, arg)
                    else:
                        self._unschedule(client, *arg)
                except GarminError as error:
                    if error.code in STOPPING:
                        raise
                    log.warning("Garmin plan: %s %s failed: %s", what, arg, error)
                    self.state.failed += 1
                    if what == "send":
                        self.db.set_garmin_error(arg[0], str(error)[:300])
                self.state.done += 1
                if self.pause and self._queue:
                    self._stop.wait(self.pause)
        except GarminError as error:
            log.warning("Garmin plan stopped: %s", error)
            self.state.error, self.state.error_code = str(error), error.code
        except Exception as error:  # report it; the next try starts afresh
            log.exception("Garmin plan failed")
            self.state.error = f"{type(error).__name__}: {error}"
        with self._lock:
            self._finish()

    def _finish(self) -> None:
        """Ends a run (under the lock): what is still queued waits for the next try."""
        self._queue.clear()
        self.state.running = False
        self.state.finished = self.clock()

    def _send(self, client: Any, workout_id: int, again: bool) -> None:
        w = self.db.workout(workout_id)
        if not w:
            return
        workout = self.workout(w)
        if workout is None:
            return
        template = fingerprint(workout)
        sent = f"{template}@{w['date']}"
        if w["garmin_sent"] == sent and w["garmin_schedule"] and not again:
            return
        if w["garmin_schedule"]:
            self._take_off(client, w["garmin_schedule"])
        garmin_id = self.db.garmin_template(template)
        if garmin_id is None:
            garmin_id = int(client.upload_workout(workout))
            self.db.set_garmin_template(template, garmin_id)
            schedule = int(client.schedule_workout(garmin_id, w["date"]))
        else:
            try:
                schedule = int(client.schedule_workout(garmin_id, w["date"]))
            except GarminError as error:
                if error.code in STOPPING:
                    raise
                # the template may have been deleted in Garmin Connect: upload it again, once
                log.info("Garmin plan: template %s not usable (%s), uploading it again", garmin_id, error)
                self.db.delete_garmin_template(template)
                garmin_id = int(client.upload_workout(workout))
                self.db.set_garmin_template(template, garmin_id)
                schedule = int(client.schedule_workout(garmin_id, w["date"]))
        self.db.set_garmin_sent(workout_id, schedule, sent)
        self.state.sent += 1
        if w["garmin_sent"]:
            self._clean_template(client, w["garmin_sent"])

    def _remove(self, client: Any, workout_id: int) -> None:
        w = self.db.workout(workout_id)
        if not w or not w["garmin_schedule"]:
            if w:
                self.db.set_garmin_sent(workout_id, None, None)
            return
        self._take_off(client, w["garmin_schedule"])
        self.db.set_garmin_sent(workout_id, None, None)
        self.state.removed += 1
        if w["garmin_sent"]:
            self._clean_template(client, w["garmin_sent"])

    def _unschedule(self, client: Any, schedule: int, sent: str | None) -> None:
        self._take_off(client, schedule)
        self.state.removed += 1
        if sent:
            self._clean_template(client, sent)

    def _take_off(self, client: Any, schedule: int) -> None:
        """Takes an entry off the calendar; one already gone (removed in Garmin Connect) is fine."""
        try:
            client.unschedule_workout(schedule)
        except GarminError as error:
            if error.code in STOPPING:
                raise
            log.info("Garmin entry %s not taken off (gone already?): %s", schedule, error)

    def _clean_template(self, client: Any, sent: str) -> None:
        """Deletes a template from Garmin once no planned workout uses it."""
        template = sent.split("@")[0]
        garmin_id = self.db.garmin_template(template)
        if garmin_id is None or self.db.garmin_template_used(template):
            return
        try:
            client.delete_workout(garmin_id)
        except GarminError as error:
            if error.code in STOPPING:
                raise
            log.info("Garmin template %s not deleted: %s", garmin_id, error)
        self.db.delete_garmin_template(template)
