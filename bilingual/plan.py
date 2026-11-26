"""Polynomial beat planner for bilingual sign-off.

Each occurrence is one serial group with a fixed license window.  A bilingual
group occupies the longer of its two reading durations; a downgraded group
keeps only its required language.  Groups never overlap and the earliest
feasible start is always ``max(window start, previous group end)``.

The planner never searches individual beats and never enumerates the 2**n
bilingual subsets.  For a fixed mode vector the greedy earliest placement is
deterministic; dynamic programming keeps only the smallest reachable end beat
for each number of downgrades, which dominates every later end beat.
"""
from dataclasses import dataclass

from timing.windows import BeatWindow, fits_window, next_start_beat


@dataclass(frozen=True, slots=True)
class PlanningItem:
    occurrence: str
    window: BeatWindow
    bilingual_beats: int
    mono_beats: int
    downgradable: bool
    kept_language: str


@dataclass(frozen=True, slots=True)
class PlannedMode:
    occurrence: str
    mode: str
    window: tuple[int, int]
    interval: tuple[int, int]
    reading_beats: int
    kept_language: str


class PlanningFailure(Exception):
    def __init__(self, code: str, message: str, occurrence: str,
                 window: tuple[int, int], interval: tuple[int, int] | None = None,
                 required_downgrades: int | None = None,
                 max_downgrades: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.occurrence = occurrence
        self.window = window
        self.interval = interval
        self.required_downgrades = required_downgrades
        self.max_downgrades = max_downgrades

    def __str__(self):
        return self.message


def _place(window: BeatWindow, previous_end: int | None, beats: int):
    """Return the earliest interval for one group, or None when it overflows."""
    start = next_start_beat(window, previous_end)
    end = start + beats
    if not fits_window(window, start, end):
        return None
    return start, end


def _step(states: dict[int, int | None], item: PlanningItem) -> dict[int, int]:
    """Advance one DP layer, keeping the minimum end beat per downgrade count."""
    moved: dict[int, int] = {}

    def consider(used: int, end: int):
        current = moved.get(used)
        if current is None or end < current:
            moved[used] = end

    for used, previous_end in states.items():
        bilingual = _place(item.window, previous_end, item.bilingual_beats)
        if bilingual is not None:
            consider(used, bilingual[1])
        if item.downgradable:
            mono = _place(item.window, previous_end, item.mono_beats)
            if mono is not None:
                consider(used + 1, mono[1])
    return moved


def _run_dp(items: tuple[PlanningItem, ...]):
    """Run the budget-free DP, returning (all layers, first empty index or None)."""
    layers: list[dict] = [{0: None}]
    for index, item in enumerate(items):
        moved = _step(layers[-1], item)
        if not moved:
            return layers, index
        layers.append(moved)
    return layers, None


def suffix_feasible(items: tuple[PlanningItem, ...], start_index: int,
                    previous_end: int | None, budget: int) -> bool:
    """Whether items[start_index:] can be laid out with at most ``budget`` drops."""
    states = {0: previous_end} if previous_end is not None else {0: None}
    for item in items[start_index:]:
        states = _step(states, item)
        if not states:
            return False
        states = {used: end for used, end in states.items() if used <= budget}
        if not states:
            return False
    return True


def _hard_failure(items: tuple[PlanningItem, ...], layers: list[dict],
                  empty_index: int) -> PlanningFailure:
    """No mode assignment can place the empty-index group inside its window."""
    target = items[empty_index]
    best_end = min(layers[empty_index].values())
    start = next_start_beat(target.window, best_end)
    # Report the shortest interval the group could still occupy from that beat.
    beats = target.bilingual_beats if not target.downgradable else target.mono_beats
    code = 'bilingual_required' if not target.downgradable else 'outside_window'
    return PlanningFailure(
        code,
        f'Occurrence {target.occurrence!r} cannot fit inside its license window',
        target.occurrence, (target.window.start, target.window.end),
        (start, start + beats),
    )


def plan_bilingual(items: tuple[PlanningItem, ...], max_downgrades: int) -> tuple[PlannedMode, ...]:
    """Choose modes under the downgrade quota, then place groups earliest-first.

    Primary objective: keep as many bilingual groups as possible.  Ties prefer
    keeping the earlier occurrence bilingual, so downgrades are pushed as late
    as the feasibility constraints allow.
    """
    if not items:
        return ()

    layers, empty_index = _run_dp(items)
    if empty_index is not None:
        # Hard structural impossibility: no mode vector schedules every group.
        raise _hard_failure(items, layers, empty_index)

    final_states = layers[-1]
    minimum = min(final_states)
    if minimum > max_downgrades:
        first = items[0]
        raise PlanningFailure(
            'downgrade_quota',
            f'A feasible plan needs {minimum} downgrades but only {max_downgrades} are allowed',
            first.occurrence, (first.window.start, first.window.end), None,
            minimum, max_downgrades,
        )

    remaining_budget = max_downgrades
    previous_end = None
    chosen: list[PlannedMode] = []
    for index, item in enumerate(items):
        bilingual = _place(item.window, previous_end, item.bilingual_beats)
        if bilingual is not None and suffix_feasible(
            items, index + 1, bilingual[1], remaining_budget
        ):
            start, end = bilingual
            chosen.append(PlannedMode(item.occurrence, 'bilingual',
                                      (item.window.start, item.window.end),
                                      (start, end), item.bilingual_beats, item.kept_language))
            previous_end = end
            continue
        if not item.downgradable:
            start = next_start_beat(item.window, previous_end)
            raise PlanningFailure(
                'bilingual_required',
                f'Occurrence {item.occurrence!r} must stay bilingual but cannot be scheduled',
                item.occurrence, (item.window.start, item.window.end),
                (start, start + item.mono_beats),
            )
        mono = _place(item.window, previous_end, item.mono_beats)
        if mono is None:
            start = next_start_beat(item.window, previous_end)
            raise PlanningFailure(
                'outside_window',
                f'Occurrence {item.occurrence!r} cannot fit inside its license window',
                item.occurrence, (item.window.start, item.window.end),
                (start, start + item.mono_beats),
            )
        start, end = mono
        chosen.append(PlannedMode(item.occurrence, 'monolingual',
                                  (item.window.start, item.window.end),
                                  (start, end), item.mono_beats, item.kept_language))
        previous_end = end
        remaining_budget -= 1
    return tuple(chosen)
