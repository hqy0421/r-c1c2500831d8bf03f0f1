"""Survey and workshop material vocabulary used by the repair bench."""

import json
from dataclasses import dataclass
from pathlib import Path


RESERVE_UM = {"easy": 100, "normal": 200, "firm": 250}
SAMPLES = Path(__file__).resolve().parents[2] / "samples"


@dataclass(frozen=True)
class DepthSegment:
    """One measured depth band of a loss, head-to-tail, in millimetres."""

    start: int
    end: int
    depth: int

    def validate(self) -> None:
        if not 0 <= self.start < self.end:
            raise ValueError("Depth segment must have positive length.")
        if not 1 <= self.depth <= 30:
            raise ValueError("Missing depth must be 1–30 mm.")


@dataclass(frozen=True)
class Loss:
    key: str
    leaf: str
    start: int
    end: int
    depth: int
    segments: tuple[DepthSegment, ...] = ()
    protections: tuple["Protection", ...] = ()

    def validate(self, height: int) -> None:
        if not 0 <= self.start < self.end <= height:
            raise ValueError("Loss must have positive length within the spine.")
        if not 1 <= self.depth <= 30:
            raise ValueError("Missing depth must be 1–30 mm.")
        if self.segments:
            if self.segments[0].start != self.start or self.segments[-1].end != self.end:
                raise ValueError("Depth segments must cover the whole measured loss.")
            cursor = self.start
            for segment in self.segments:
                if segment.start != cursor:
                    raise ValueError("Depth segments must join without gaps or overlap.")
                segment.validate()
                if segment.end > self.end:
                    raise ValueError("Depth segments must stay inside the loss.")
                cursor = segment.end
        for protection in self.protections:
            protection.validate(height)

    def measured_segments(self) -> tuple[DepthSegment, ...]:
        """The actual measured depth shape, splitting a single-depth loss into one band."""
        if self.segments:
            return self.segments
        return (DepthSegment(self.start, self.end, self.depth),)

    def depth_at(self, position: int) -> int:
        """Measured missing depth at a head-to-tail position inside the loss."""
        for segment in self.measured_segments():
            if segment.start <= position < segment.end:
                return segment.depth
        raise ValueError("Position is outside the measured loss.")


@dataclass(frozen=True)
class Protection:
    """Paper that must not be buried by a guard: a good-paper tongue or an ink/handwriting band.

    Reach is measured inward from the original edge in millimetres. A reach of zero
    marks paper that starts right at the edge (a good-paper tongue inside the loss);
    a positive reach marks a band that only begins further in (a handwriting zone).
    """

    label: str
    start: int
    end: int
    reach: int = 0

    def validate(self, height: int) -> None:
        if not 0 <= self.start < self.end <= height:
            raise ValueError("Protected band must have positive length within the spine.")
        if not 0 <= self.reach <= 30:
            raise ValueError("Protected reach must be 0–30 mm inward from the edge.")

    def kind(self) -> str:
        return "handwriting band" if self.reach else "good-paper tongue"


@dataclass(frozen=True)
class Reading:
    start: int
    end: int
    before_um: int
    trial_um: int

    def validate(self) -> None:
        if not all(0 <= gap <= 5000 for gap in (self.before_um, self.trial_um)):
            raise ValueError("Clearance readings must be 0–5000 µm.")


@dataclass(frozen=True)
class Material:
    key: str
    label: str
    role: str
    grain: str
    gauge_um: int
    long_mm: int
    cross_mm: int
    rating: str
    reversible: bool


@dataclass(frozen=True)
class Survey:
    name: str
    height: int
    saddle: int
    readings: tuple[Reading, ...]
    losses: tuple[Loss, ...]

    def validate(self) -> None:
        if not 20 <= self.height <= 400 or not 1 <= self.saddle <= 60:
            raise ValueError("Spine or saddle size is outside the bench range.")
        cursor = 0
        for reading in self.readings:
            reading.validate()
            if reading.start != cursor or not cursor < reading.end <= self.height:
                raise ValueError("Readings must partition the spine from head to tail.")
            cursor = reading.end
        if cursor != self.height:
            raise ValueError("Readings must cover the entire spine.")
        if len({loss.key for loss in self.losses}) != len(self.losses):
            raise ValueError("Loss keys must be unique.")
        for loss in self.losses:
            loss.validate(self.height)


def _segments(raw: object) -> tuple[DepthSegment, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ValueError("Depth segments must be a list.")
    rows = []
    for item in raw:
        if not isinstance(item, dict) or set(item) != {"start", "end", "depth"}:
            raise ValueError("Each depth segment needs start, end and depth.")
        rows.append(DepthSegment(int(item["start"]), int(item["end"]), int(item["depth"])))
    return tuple(rows)


def _protections(raw: object) -> tuple[Protection, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ValueError("Protected bands must be a list.")
    rows = []
    for item in raw:
        if not isinstance(item, dict) or set(item) not in (
            {"label", "start", "end"}, {"label", "start", "end", "reach"},
        ):
            raise ValueError("Each protected band needs a label, start, end and an optional reach.")
        rows.append(Protection(
            str(item["label"]), int(item["start"]), int(item["end"]), int(item.get("reach", 0)),
        ))
    return tuple(rows)


def _read(name: str) -> object:
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def load_bench() -> tuple[dict[str, Material], tuple[Survey, ...]]:
    catalog = {row["key"]: Material(**row) for row in _read("materials.json")}
    surveys = []
    for row in _read("surveys.json"):
        survey = Survey(
            name=row["name"],
            height=row["height"],
            saddle=row["saddle"],
            readings=tuple(Reading(**reading) for reading in row["readings"]),
            losses=tuple(
                Loss(
                    key=loss["key"], leaf=loss["leaf"], start=loss["start"], end=loss["end"],
                    depth=loss["depth"],
                    segments=_segments(loss.get("segments")),
                    protections=_protections(loss.get("protections")),
                )
                for loss in row["losses"]
            ),
        )
        survey.validate()
        surveys.append(survey)
    return catalog, tuple(surveys)
