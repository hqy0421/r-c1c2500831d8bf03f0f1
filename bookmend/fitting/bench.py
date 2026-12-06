"""Compare untouched clearance with a trial assembly in the same spine frame."""

from dataclasses import dataclass

from bookmend.casework import RESERVE_UM, Survey
from bookmend.cutting import Part
from bookmend.fabrication.shaping import CoverageCheck, ProtectionConflict


@dataclass(frozen=True)
class Band:
    start: int
    end: int
    before_um: int
    trial_um: int
    stack_um: int
    reserve_um: int
    part_keys: tuple[str, ...]

    @property
    def before_slack(self) -> int:
        return self.before_um - self.reserve_um

    @property
    def slack(self) -> int:
        return self.trial_um - self.stack_um - self.reserve_um


@dataclass(frozen=True)
class Fit:
    survey: Survey
    parts: tuple[Part, ...]
    bands: tuple[Band, ...]
    uncovered: tuple[str, ...]
    coverage: tuple[CoverageCheck, ...] = ()

    @property
    def guard_checks(self) -> tuple[CoverageCheck, ...]:
        return tuple(check for check in self.coverage if check is not None)

    @property
    def protection_conflicts(self) -> tuple[ProtectionConflict, ...]:
        return tuple(
            conflict for check in self.guard_checks for conflict in check.conflicts
        )

    @property
    def losses_covered(self) -> bool:
        return all(check.loss_covered for check in self.guard_checks)

    @property
    def paper_coverage_ok(self) -> bool:
        return all(check.paper_within_lap for check in self.guard_checks)

    @property
    def protections_clear(self) -> bool:
        return all(check.protects_clear for check in self.guard_checks)

    @property
    def ready(self) -> bool:
        return (
            not self.uncovered
            and all(not part.problems for part in self.parts)
            and all(band.slack >= 0 for band in self.bands)
            and self.losses_covered
            and self.paper_coverage_ok
            and self.protections_clear
        )


def compare(survey: Survey, parts: tuple[Part, ...], tension: str) -> Fit:
    usable = tuple(part for part in parts if not part.problems)
    boundaries = {0, survey.height}
    boundaries.update(reading.end for reading in survey.readings)
    for part in usable:
        boundaries.update((part.start, part.end))

    bands = []
    edges = sorted(boundaries)
    for start, end in zip(edges, edges[1:]):
        reading = next(item for item in survey.readings if item.start <= start < item.end)
        layers = tuple(part for part in usable if part.start <= start < part.end)
        bands.append(Band(
            start, end, reading.before_um, reading.trial_um,
            sum(part.material.gauge_um for part in layers), RESERVE_UM[tension],
            tuple(part.key for part in layers),
        ))

    guards = {part.key: part for part in usable if part.role == "guard"}
    uncovered = tuple(
        loss.key for loss in survey.losses
        if loss.key not in guards
        or guards[loss.key].start > loss.start
        or guards[loss.key].end < loss.end
    )
    coverage = tuple(part.coverage for part in parts if part.coverage is not None)
    return Fit(survey, parts, tuple(bands), uncovered, coverage)
