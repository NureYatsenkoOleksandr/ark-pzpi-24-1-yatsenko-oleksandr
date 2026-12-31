"""Pure algorithms that turn sensor data into violation episodes.

They do not touch the database, so the result depends only on the arguments.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from ..models import EventKind, Handoff, HandoffStatus, Severity, ViolationKind

Sample = tuple[datetime, float]
SealedPeriod = tuple[datetime, datetime | None]
Config = dict[str, float]


@dataclass(frozen=True)
class Episode:
    kind: ViolationKind
    severity: Severity
    started_at: datetime
    ended_at: datetime
    peak: float | None = None
    limit: float | None = None
    count: int = 1


def shock_episodes(shocks: Iterable[Sample], limit: float, config: Config) -> list[Episode]:
    """Merge shocks above the limit that are at most shock_merge_s apart."""
    above_limit = sorted(shock for shock in shocks if shock[1] >= limit)
    groups: list[list[Sample]] = []
    for sample in above_limit:
        if groups and _seconds_between(groups[-1][-1], sample) <= config["shock_merge_s"]:
            groups[-1].append(sample)
        else:
            groups.append([sample])
    return [_shock_episode(group, limit, config) for group in groups]


def temperature_episodes(
    readings: Iterable[Sample], low: float, high: float, config: Config
) -> list[Episode]:
    """Find continuous excursions that last at least temp_grace_s."""
    episodes = []
    for group in _out_of_range_groups(readings, low, high, config["temp_gap_s"]):
        if _seconds_between(group[0], group[-1]) >= config["temp_grace_s"]:
            episodes.append(_temperature_episode(group, low, high, config))
    return episodes


def opening_episodes(
    events: Iterable[tuple[datetime, EventKind]], sealed_periods: Sequence[SealedPeriod]
) -> list[Episode]:
    """Opening is a violation only if a seal was active at that moment."""
    episodes: list[Episode] = []
    opened_at: datetime | None = None
    for occurred_at, kind in sorted(events, key=lambda event: event[0]):
        if kind is EventKind.open and opened_at is None:
            opened_at = occurred_at
        elif kind is EventKind.close and opened_at is not None:
            episodes.append(_opening_episode(opened_at, occurred_at))
            opened_at = None
    if opened_at is not None:
        episodes.append(_opening_episode(opened_at, opened_at))
    return [episode for episode in episodes if _is_sealed(episode.started_at, sealed_periods)]


def carrier_at(handoffs: Sequence[Handoff], moment: datetime) -> int | None:
    """Return the carrier responsible at the moment; None means the sender or recipient."""
    accepted = (h for h in handoffs if h.status is HandoffStatus.accepted)
    holder = None
    for handoff in sorted(accepted, key=lambda h: h.resolved_at):
        if handoff.resolved_at > moment:
            break
        holder = handoff.to_carrier_id
    return holder


def _seconds_between(first: Sample, second: Sample) -> float:
    return (second[0] - first[0]).total_seconds()


def _severity(value: float, major_from: float, critical_from: float) -> Severity:
    if value >= critical_from:
        return Severity.critical
    if value >= major_from:
        return Severity.major
    return Severity.minor


def _shock_episode(group: list[Sample], limit: float, config: Config) -> Episode:
    peak = max(peak_g for _, peak_g in group)
    severity = _severity(peak / limit, config["shock_major_ratio"], config["shock_critical_ratio"])
    return Episode(
        kind=ViolationKind.shock,
        severity=severity,
        started_at=group[0][0],
        ended_at=group[-1][0],
        peak=peak,
        limit=limit,
        count=len(group),
    )


def _out_of_range_groups(
    readings: Iterable[Sample], low: float, high: float, max_gap_s: float
) -> list[list[Sample]]:
    groups: list[list[Sample]] = []
    previous: Sample | None = None
    for sample in sorted(readings):
        if low <= sample[1] <= high:
            previous = None
            continue
        if previous and _seconds_between(previous, sample) <= max_gap_s:
            groups[-1].append(sample)
        else:
            groups.append([sample])
        previous = sample
    return groups


def _temperature_episode(group: list[Sample], low: float, high: float, config: Config) -> Episode:
    def deviation(celsius: float) -> float:
        return max(low - celsius, celsius - high)

    worst = max((celsius for _, celsius in group), key=deviation)
    severity = _severity(deviation(worst), config["temp_major_c"], config["temp_critical_c"])
    return Episode(
        kind=ViolationKind.temperature,
        severity=severity,
        started_at=group[0][0],
        ended_at=group[-1][0],
        peak=worst,
        limit=low if worst < low else high,
        count=len(group),
    )


def _opening_episode(opened_at: datetime, closed_at: datetime) -> Episode:
    return Episode(ViolationKind.opening, Severity.critical, opened_at, closed_at)


def _is_sealed(moment: datetime, periods: Sequence[SealedPeriod]) -> bool:
    return any(start <= moment and (end is None or moment < end) for start, end in periods)
