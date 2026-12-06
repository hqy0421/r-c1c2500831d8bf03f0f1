"""Own repair choices and produce a fresh fit for every use of the trial plan."""

from dataclasses import dataclass, replace

from bookmend.casework import RESERVE_UM, DepthSegment, Loss, Material, Protection, Survey
from bookmend.cutting import cut_guard, cut_lining
from bookmend.fitting import Fit, compare


@dataclass(frozen=True)
class GuardChoice:
    stock: str = "kozo"
    lap: int = 5


class Job:
    def __init__(self, survey: Survey, catalog: dict[str, Material]):
        self.original = survey
        self.survey = survey
        self.catalog = catalog
        self.guards = {loss.key: GuardChoice() for loss in survey.losses}
        self.lining = "tissue"
        self.tension = "normal"
        self.reversible = True

    def configure(self, lining: str, tension: str, reversible: bool) -> None:
        if lining not in self.catalog or tension not in RESERVE_UM:
            raise ValueError("Choose a known lining and tension.")
        self.lining = lining
        self.tension = tension
        self.reversible = reversible

    def change_guard(self, key: str, start: int, end: int, depth: int, stock: str, lap: int) -> None:
        if key not in self.guards or stock not in self.catalog:
            raise ValueError("Choose a known loss and guard stock.")
        if not 0 <= lap <= 30:
            raise ValueError("Lap must be 0–30 mm.")
        old = next(loss for loss in self.survey.losses if loss.key == key)
        # A single-depth edit collapses any earlier measured segments back to one band.
        updated: Loss = replace(old, start=start, end=end, depth=depth, segments=())
        updated.validate(self.survey.height)
        self._replace_loss(updated)
        self.guards[key] = GuardChoice(stock, lap)

    def shape_loss(self, key: str, start: int, end: int, segments: tuple[DepthSegment, ...],
                   stock: str, lap: int) -> None:
        """Record a head-to-tail measured depth profile for one loss."""
        if key not in self.guards or stock not in self.catalog:
            raise ValueError("Choose a known loss and guard stock.")
        if not 0 <= lap <= 30:
            raise ValueError("Lap must be 0–30 mm.")
        if not segments:
            raise ValueError("A shaped loss needs at least one measured depth segment.")
        old = next(loss for loss in self.survey.losses if loss.key == key)
        updated = replace(
            old, start=start, end=end, depth=max(segment.depth for segment in segments),
            segments=tuple(segments),
        )
        updated.validate(self.survey.height)
        self._replace_loss(updated)
        self.guards[key] = GuardChoice(stock, lap)

    def set_protections(self, key: str, protections: tuple[Protection, ...]) -> None:
        """Mark good-paper tongues and handwriting bands that the lap must respect."""
        if key not in self.guards:
            raise ValueError("Choose a known loss.")
        old = next(loss for loss in self.survey.losses if loss.key == key)
        for protection in protections:
            protection.validate(self.survey.height)
        self._replace_loss(replace(old, protections=tuple(protections)))

    def _replace_loss(self, updated: Loss) -> None:
        self.survey = replace(
            self.survey,
            losses=tuple(updated if loss.key == updated.key else loss for loss in self.survey.losses),
        )

    def change_trial_reading(self, index: int, clearance: int) -> None:
        readings = list(self.survey.readings)
        item = replace(readings[index], trial_um=clearance)
        item.validate()
        readings[index] = item
        self.survey = replace(self.survey, readings=tuple(readings))

    def preview(self) -> Fit:
        parts = []
        if self.lining:
            parts.append(cut_lining(
                self.survey, self.catalog[self.lining], self.tension, self.reversible,
            ))
        for loss in self.survey.losses:
            choice = self.guards[loss.key]
            parts.append(cut_guard(
                self.survey, loss, self.catalog[choice.stock], choice.lap,
                self.tension, self.reversible,
            ))
        return compare(self.survey, tuple(parts), self.tension)
