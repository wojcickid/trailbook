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


def selection(text: str) -> str | None:
    """Several groups as one name, e.g. "run,ride" (in the order of GROUPS; all of them: "all"), or None
    when a name is unknown. One group or "all" stays as it is."""
    names = [n for n in text.split(",") if n]
    if not names or any(n not in NAMES for n in names):
        return None
    if ALL in names or set(names) >= set(GROUPS):
        return ALL
    return ",".join(g for g in GROUPS if g in names)


def members(group: str) -> tuple[str, ...]:
    """The groups in ``group``: one, several ("run,ride") or all."""
    return tuple(GROUPS) if group == ALL else tuple(group.split(","))


def includes(group: str, member: str) -> bool:
    return group == ALL or member in members(group)


def sql_filter(group: str) -> tuple[str, tuple[str, ...]]:
    """SQL condition on ``sport_type`` and its parameters, for use after WHERE/AND; ``group`` is one
    group, several ("run,ride") or all."""
    if group == ALL:
        return "1 = 1", ()
    if "," in group:
        parts = [sql_filter(g) for g in members(group)]
        return "(" + " OR ".join(p[0] for p in parts) + ")", tuple(v for p in parts for v in p[1])
    if group == "other":
        return f"sport_type NOT IN ({', '.join('?' * len(_KNOWN))})", _KNOWN
    types = GROUPS[group]
    return f"sport_type IN ({', '.join('?' * len(types))})", types
