from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from itertools import product

# Initial state of the correct reducer: no measurement has been accepted yet.
INITIAL_CURRENT: Fraction | None = None
INITIAL_HAS_VALUE = False
# The broken negative control initializes its accumulator to zero instead.
BROKEN_INITIAL_CURRENT: Fraction | None = Fraction(0)
BROKEN_INITIAL_HAS_VALUE = True


@dataclass(frozen=True)
class Measurement:
    value: Fraction | None
    accepted: bool


@dataclass(frozen=True)
class ReducerState:
    current: Fraction | None


def reduce_step(state: ReducerState, measurement: Measurement) -> ReducerState:
    """One step of the minimum reducer specification.

    Rejected or absent measurements leave the state unchanged; the first
    accepted measurement initializes the minimum; afterwards the state is
    the smaller of the current minimum and the new measurement.
    """
    if not measurement.accepted or measurement.value is None:
        return state
    if state.current is None:
        return ReducerState(measurement.value)
    return ReducerState(min(state.current, measurement.value))


def broken_reduce_step(state: ReducerState, measurement: Measurement) -> ReducerState:
    """Intentionally broken zero-initialized reducer (negative control)."""
    current = state.current if state.current is not None else Fraction(0)
    if not measurement.accepted or measurement.value is None:
        return ReducerState(current)
    return ReducerState(min(current, measurement.value))


def run_reducer(measurements: list[Measurement], *, broken: bool = False) -> ReducerState:
    step = broken_reduce_step if broken else reduce_step
    state = ReducerState(BROKEN_INITIAL_CURRENT if broken else INITIAL_CURRENT)
    for measurement in measurements:
        state = step(state, measurement)
    return state


def accepted_values(measurements: list[Measurement]) -> list[Fraction]:
    return [m.value for m in measurements if m.accepted and m.value is not None]


def check_properties(measurements: list[Measurement], *, broken: bool = False) -> dict[str, bool]:
    """Exhaustively evaluate the six reducer properties on one sequence."""
    state = run_reducer(measurements, broken=broken)
    accepted = accepted_values(measurements)
    return {
        "empty": (state.current is None) if not measurements else True,
        "rejected_unchanged": _rejected_unchanged(measurements, broken=broken),
        "first_accepted_initializes": _first_accepted_initializes(measurements, broken=broken),
        "minimum_belongs": (state.current in accepted) if accepted else state.current is None,
        "minimum_le_all": all(state.current is not None and state.current <= value for value in accepted) if accepted else True,
        "all_positive_positive": (state.current is not None and state.current > 0)
        if accepted and all(value > 0 for value in accepted)
        else True,
    }


def _rejected_unchanged(measurements: list[Measurement], *, broken: bool) -> bool:
    step = broken_reduce_step if broken else reduce_step
    initial = ReducerState(BROKEN_INITIAL_CURRENT if broken else INITIAL_CURRENT)
    # Replay and confirm every rejected/absent step is a no-op.
    state = initial
    for measurement in measurements:
        next_state = step(state, measurement)
        if (not measurement.accepted or measurement.value is None) and next_state != state:
            return False
        state = next_state
    return True


def _first_accepted_initializes(measurements: list[Measurement], *, broken: bool) -> bool:
    accepted = accepted_values(measurements)
    if not accepted:
        return True
    prefix: list[Measurement] = []
    for measurement in measurements:
        prefix.append(measurement)
        if measurement.accepted and measurement.value is not None:
            state = run_reducer(prefix, broken=broken)
            return state.current == measurement.value
    return True


def exhaustive_finite_domain_check(max_length: int = 4) -> bool:
    """Check all properties over all short sequences on a finite domain."""
    options = [
        Measurement(None, False),
        Measurement(None, True),
        Measurement(Fraction(-1), True),
        Measurement(Fraction(-1), False),
        Measurement(Fraction(0), True),
        Measurement(Fraction(2), True),
        Measurement(Fraction(2), False),
    ]
    for length in range(max_length + 1):
        for sequence in product(options, repeat=length):
            props = check_properties(list(sequence))
            if not all(props.values()):
                return False
    return True
