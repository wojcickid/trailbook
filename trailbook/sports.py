"""Sport groups: Strava's many ``sport_type`` values folded into a few groups for statistics."""

GROUPS: dict[str, tuple[str, ...]] = {
    "run": ("Run", "TrailRun", "VirtualRun"),
    "walk": ("Walk", "Hike"),
    "ride": (
        "Ride",
        "MountainBikeRide",
        "GravelRide",
        "EBikeRide",
        "EMountainBikeRide",
        "VirtualRide",
        "Velomobile",
        "Handcycle",
    ),
    "swim": ("Swim",),
    "other": (),  # everything else: workouts, yoga, skiing, rowing, ...
}
ALL = "all"
# what an activity added by hand can be (a short list for a quick form)
MANUAL_TYPES = ("Run", "TrailRun", "Walk", "Hike", "Ride", "Swim", "Workout")
NAMES = (*GROUPS, ALL)
# groups measured by distance; "other" and "all" are measured by time
DISTANCE_GROUPS = ("run", "walk", "ride", "swim")

_KNOWN = tuple(t for types in GROUPS.values() for t in types)
_BY_TYPE = {t: g for g, types in GROUPS.items() for t in types}


def group_of(sport_type: str) -> str:
    return _BY_TYPE.get(sport_type, "other")


def sql_filter(group: str) -> tuple[str, tuple[str, ...]]:
    """SQL condition on ``sport_type`` and its parameters, for use after WHERE/AND."""
    if group == ALL:
        return "1 = 1", ()
    if group == "other":
        return f"sport_type NOT IN ({', '.join('?' * len(_KNOWN))})", _KNOWN
    types = GROUPS[group]
    return f"sport_type IN ({', '.join('?' * len(types))})", types
