"""Shape guard blanks from the measured, head-to-tail depth of each loss.

A torn edge loses paper by different amounts along its length. A straight strip
cut to the deepest point buries every shallower section under needless stock.
The profiled blank instead follows the measured depth segment by segment, adding
only the chosen lap, and records exactly where that lap lands on surviving paper
or on a protected tongue / handwriting band.
"""

from dataclasses import dataclass

from bookmend.case.survey import DepthSegment, Loss, Protection


@dataclass(frozen=True)
class ProfileSegment:
    """One constant-width stretch of a shaped guard blank."""

    start: int
    end: int
    depth: int
    width: int

    @property
    def length(self) -> int:
        return self.end - self.start


@dataclass(frozen=True)
class GuardProfile:
    key: str
    start: int
    end: int
    segments: tuple[ProfileSegment, ...]

    @property
    def length(self) -> int:
        return self.end - self.start

    @property
    def max_width(self) -> int:
        return max((segment.width for segment in self.segments), default=0)

    @property
    def area(self) -> int:
        return sum(segment.width * segment.length for segment in self.segments)

    def width_at(self, position: int) -> int:
        for segment in self.segments:
            if segment.start <= position < segment.end:
                return segment.width
        raise ValueError("Position is outside the guard profile.")

    def path_d(self, origin_x: float, origin_y: float) -> str:
        """Closed cutting contour with the head edge at origin_y, running tailward."""
        points = [(origin_x, origin_y)]
        x_right = origin_x
        for segment in self.segments:
            points.append((origin_x + segment.width, origin_y + (segment.start - self.start)))
            points.append((origin_x + segment.width, origin_y + (segment.end - self.start)))
        points.append((origin_x, origin_y + self.length))
        return "M " + " L ".join(f"{x:g} {y:g}" for x, y in points) + " Z"


@dataclass(frozen=True)
class CoverageInterval:
    start: int
    end: int
    width_mm: int

    @property
    def length(self) -> int:
        return self.end - self.start


@dataclass(frozen=True)
class ProtectionConflict:
    """A stretch where the required lap cannot avoid covering a protected band."""

    label: str
    kind: str
    start: int
    end: int
    reach: int
    lap_on_band: int

    @property
    def length(self) -> int:
        return self.end - self.start

    def describe(self) -> str:
        return (
            f"{self.start}–{self.end} mm: required {self.lap_on_band} mm lap cannot avoid the "
            f"{self.kind} “{self.label}”"
            + (f" (band begins {self.reach} mm in from the edge)." if self.reach else ".")
        )


@dataclass(frozen=True)
class CoverageCheck:
    """The two coverage gates that decide whether a real contour may be exported."""

    key: str
    missing: tuple[CoverageInterval, ...]
    good_paper: tuple[CoverageInterval, ...]
    conflicts: tuple[ProtectionConflict, ...]
    allowed_lap: int
    lap_overflow_mm: int

    @property
    def loss_covered(self) -> bool:
        return not self.missing

    @property
    def paper_within_lap(self) -> bool:
        return self.lap_overflow_mm == 0

    @property
    def protects_clear(self) -> bool:
        return not self.conflicts

    @property
    def passes(self) -> bool:
        return self.loss_covered and self.paper_within_lap and self.protects_clear


def shape_guard(loss: Loss, lap: int) -> GuardProfile:
    """Build a blank whose width follows each measured depth plus the chosen lap.

    Outside the measured loss the blank keeps only the lap width, so the end laps
    never carry the full deepest depth onto intact head/tail paper.
    """
    segments = [ProfileSegment(loss.start - lap, loss.start, 0, lap)]
    for measured in loss.measured_segments():
        segments.append(ProfileSegment(measured.start, measured.end, measured.depth, measured.depth + lap))
    segments.append(ProfileSegment(loss.end, loss.end + lap, 0, lap))
    return GuardProfile(loss.key, loss.start - lap, loss.end + lap, tuple(segments))


def _depth_at(loss: Loss, position: int) -> int:
    if loss.start <= position < loss.end:
        return loss.depth_at(position)
    return 0


def check_coverage(loss: Loss, profile: GuardProfile, lap: int) -> CoverageCheck:
    """Verify loss coverage, the intact-paper allowance and every protected band."""
    missing = []
    good_paper = []
    overflow = 0
    for segment in profile.segments:
        # Split each constant-width stretch at the loss boundary so surviving
        # paper and open loss are accounted for separately.
        cuts = sorted({segment.start, segment.end, max(segment.start, min(segment.end, loss.start)),
                       max(segment.start, min(segment.end, loss.end))})
        for first, last in zip(cuts, cuts[1:]):
            if first >= last:
                continue
            inside = loss.start <= first < loss.end
            if inside:
                depth = loss.depth_at(first)
                if segment.width < depth + lap:
                    missing.append(CoverageInterval(first, last, depth + lap - segment.width))
            else:
                good_paper.append(CoverageInterval(first, last, segment.width))
                overflow += max(0, segment.width - lap) * (last - first)

    conflicts = []
    for protection in loss.protections:
        for first, last in _overlap_pieces(protection, profile):
            depth = _depth_at(loss, first)
            width = profile.width_at(first)
            paper_width = width - depth
            # The lap band is the outermost `lap` millimetres of surviving paper.
            # It crosses the protected band whenever the guard reaches past the
            # band's inward edge.
            lap_on_band = max(0, min(paper_width, lap) - max(0, protection.reach))
            if lap_on_band > 0:
                conflicts.append(ProtectionConflict(
                    protection.label, protection.kind(), first, last,
                    protection.reach, min(lap_on_band, lap),
                ))
    return CoverageCheck(
        loss.key, tuple(missing), tuple(good_paper), tuple(_merge_conflicts(conflicts)),
        lap, overflow,
    )


def _overlap_pieces(protection: Protection, profile: GuardProfile):
    first = max(protection.start, profile.start)
    last = min(protection.end, profile.end)
    if first >= last:
        return ()
    cuts = sorted({first, last, *(
        edge for segment in profile.segments for edge in (segment.start, segment.end)
        if first < edge < last
    )})
    return tuple(zip(cuts, cuts[1:]))


def _merge_conflicts(conflicts: list[ProtectionConflict]) -> list[ProtectionConflict]:
    merged: list[ProtectionConflict] = []
    for conflict in sorted(conflicts, key=lambda item: (item.label, item.start)):
        if merged and merged[-1].label == conflict.label and merged[-1].end == conflict.start \
                and merged[-1].lap_on_band == conflict.lap_on_band and merged[-1].reach == conflict.reach:
            previous = merged.pop()
            conflict = ProtectionConflict(
                previous.label, previous.kind, previous.start, conflict.end,
                previous.reach, previous.lap_on_band,
            )
        merged.append(conflict)
    return merged
