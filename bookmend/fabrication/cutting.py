"""Draft guard and lining blanks and validate each against its material."""

from dataclasses import dataclass

from bookmend.casework import RESERVE_UM, Loss, Material, Survey
from bookmend.fabrication.shaping import CoverageCheck, GuardProfile, check_coverage, shape_guard


@dataclass(frozen=True)
class Part:
    key: str
    role: str
    start: int
    end: int
    width: int
    material: Material
    problems: tuple[str, ...]
    profile: GuardProfile | None = None
    coverage: CoverageCheck | None = None

    @property
    def length(self) -> int:
        return self.end - self.start

    @property
    def shaped(self) -> bool:
        return self.profile is not None


def _blank(key, role, start, end, width, material, tension, reversible, problems=(),
           profile=None, coverage=None):
    issues = list(problems)
    if material.role != role:
        issues.append("Stock is rated for a different kind of blank.")
    if material.grain != "length":
        issues.append("Stock grain must run along the spine.")
    if RESERVE_UM[material.rating] < RESERVE_UM[tension]:
        issues.append("Stock rating is below the selected tension.")
    if reversible and not material.reversible:
        issues.append("Stock cannot be released by the bench's reversible method.")
    if end - start > material.long_mm or width > material.cross_mm:
        issues.append("Blank exceeds the available stock dimensions.")
    return Part(key, role, start, end, width, material, tuple(issues), profile, coverage)


def cut_guard(
    survey: Survey, loss: Loss, material: Material, lap: int, tension: str, reversible: bool,
) -> Part:
    start, end = loss.start - lap, loss.end + lap
    problems = []
    if lap < 3:
        problems.append("Guard needs at least 3 mm of lap.")
    if start < 0 or end > survey.height:
        problems.append("Full end laps do not fit between head and tail.")
    profile = shape_guard(loss, lap)
    coverage = check_coverage(loss, profile, lap)
    if not coverage.loss_covered:
        problems.append("Shaped guard leaves part of the measured loss uncovered.")
    if not coverage.paper_within_lap:
        problems.append("Shaped guard covers more intact paper than the chosen lap allows.")
    for conflict in coverage.conflicts:
        problems.append("Unavoidable lap on protected paper: " + conflict.describe())
    return _blank(
        loss.key, "guard", start, end, profile.max_width,
        material, tension, reversible, problems, profile, coverage,
    )


def cut_lining(survey: Survey, material: Material, tension: str, reversible: bool) -> Part:
    return _blank(
        "lining", "lining", 0, survey.height, survey.saddle, material, tension, reversible,
    )
