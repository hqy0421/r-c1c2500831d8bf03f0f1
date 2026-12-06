"""Edit measured depth segments and protected bands for one torn edge."""

from tkinter import ttk

from bookmend.case.survey import DepthSegment, Protection
from bookmend.workshop.panes import Pane


class ProfilePane(Pane):
    def __init__(self, owner, job, loss_key):
        super().__init__(
            owner, "Edge profile & protected paper",
            "Shape the guard from measured head-to-tail depths, then record good-paper "
            "tongues and handwriting bands the lap must respect.",
            "900x680",
        )
        self.owner = owner
        self.job = job
        self.loss_key = loss_key
        self.loss = next(item for item in job.survey.losses if item.key == loss_key)
        choice = job.guards[loss_key]

        head = self.row()
        ttk.Label(head, text=f"{loss_key} · {self.loss.leaf} · loss {self.loss.start}–{self.loss.end} mm").pack(
            side="left", padx=(0, 12),
        )
        self.lap = self.entry(head, "Chosen lap mm", choice.lap, 8)
        self.stock, _ = self.selection(
            head, "Guard stock", [key for key in owner.catalog if owner.catalog[key].role == "guard"],
            choice.stock, 12,
        )

        ttk.Label(self.surface, text="Measured depth segments (head to tail)",
                  style="Section.TLabel").pack(anchor="w", pady=(8, 2))
        self.segment_grid = self.tree(self.surface, (
            ("Start mm", 110), ("End mm", 110), ("Depth mm", 110),
        ), 6)
        segment_row = self.row()
        self.seg_start = self.entry(segment_row, "Start", "", 8)
        self.seg_end = self.entry(segment_row, "End", "", 8)
        self.seg_depth = self.entry(segment_row, "Depth", "", 8)
        self.button(segment_row, "Add segment", self.add_segment)
        self.button(segment_row, "Remove selected", self.remove_segment)
        self.button(segment_row, "Use single depth", self.flatten_segments)

        ttk.Label(self.surface, text="Protected paper (tongues and handwriting bands)",
                  style="Section.TLabel").pack(anchor="w", pady=(8, 2))
        self.protection_grid = self.tree(self.surface, (
            ("Label", 200), ("Start mm", 100), ("End mm", 100), ("Reach from edge mm", 150), ("Kind", 140),
        ), 5)
        protect_row = self.row()
        self.p_label = self.entry(protect_row, "Label", "", 18)
        self.p_start = self.entry(protect_row, "Start", "", 8)
        self.p_end = self.entry(protect_row, "End", "", 8)
        self.p_reach = self.entry(protect_row, "Reach (0 = tongue at edge)", "0", 8)
        self.button(protect_row, "Add protected band", self.add_protection)
        self.button(protect_row, "Remove selected", self.remove_protection)

        actions = self.row()
        self.button(actions, "Apply shaped guard", self.apply, "Export.TButton")
        self.button(actions, "Refresh check", self.repaint)
        self.check_grid = self.tree(self.surface, (
            ("Coverage gate", 220), ("Result", 120), ("Detail", 480),
        ), 5)
        self.paint_segments()
        self.paint_protections()
        self.repaint()

    def paint_segments(self):
        rows = [(f"{s.start}-{s.end}", (s.start, s.end, s.depth)) for s in self.loss.measured_segments()]
        self.paint_rows(self.segment_grid, rows)

    def paint_protections(self):
        rows = [
            (p.label, (p.label, p.start, p.end, p.reach, p.kind()))
            for p in self.loss.protections
        ]
        self.paint_rows(self.protection_grid, rows)

    def add_segment(self):
        segment = DepthSegment(
            int(self.seg_start.get()), int(self.seg_end.get()), int(self.seg_depth.get()),
        )
        existing = [
            DepthSegment(s.start, s.end, s.depth) for s in self.loss.measured_segments()
            if not (s.start == segment.start and s.end == segment.end)
        ]
        existing.append(segment)
        existing.sort(key=lambda item: item.start)
        self.loss = self._rebuild(existing, self.loss.protections)
        self.paint_segments()
        self.repaint()

    def remove_segment(self):
        selected = self.segment_grid.selection()
        if not selected:
            raise ValueError("Choose a segment to remove.")
        start, end = (int(value) for value in selected[0].split("-"))
        remaining = [s for s in self.loss.measured_segments() if not (s.start == start and s.end == end)]
        if not remaining:
            raise ValueError("A shaped loss needs at least one depth segment.")
        self.loss = self._rebuild(tuple(remaining), self.loss.protections)
        self.paint_segments()
        self.repaint()

    def flatten_segments(self):
        self.loss = self._rebuild(
            (DepthSegment(self.loss.start, self.loss.end, self.loss.depth),), self.loss.protections,
        )
        self.paint_segments()
        self.repaint()

    def add_protection(self):
        protection = Protection(
            self.p_label.get().strip(), int(self.p_start.get()), int(self.p_end.get()),
            int(self.p_reach.get() or 0),
        )
        protection.validate(self.job.survey.height)
        self.loss = self._rebuild(self.loss.measured_segments(), (*self.loss.protections, protection))
        self.paint_protections()
        self.repaint()

    def remove_protection(self):
        selected = self.protection_grid.selection()
        if not selected:
            raise ValueError("Choose a protected band to remove.")
        label = selected[0]
        remaining = tuple(p for p in self.loss.protections if p.label != label)
        self.loss = self._rebuild(self.loss.measured_segments(), remaining)
        self.paint_protections()
        self.repaint()

    def _rebuild(self, segments, protections):
        from dataclasses import replace
        return replace(self.loss, segments=tuple(segments),
                       depth=max(s.depth for s in segments), protections=tuple(protections))

    def apply(self):
        self.job.shape_loss(
            self.loss_key, self.loss.start, self.loss.end, self.loss.measured_segments(),
            self.stock.get(), int(self.lap.get()),
        )
        self.job.set_protections(self.loss_key, self.loss.protections)
        self.owner._refresh()
        self.repaint()
        self.notice.set(f"{self.loss_key} shaped guard applied to the trial.")

    def repaint(self):
        if not hasattr(self, "check_grid"):
            return
        from bookmend.fabrication.shaping import check_coverage, shape_guard
        lap = int(self.lap.get())
        profile = shape_guard(self.loss, lap)
        check = check_coverage(self.loss, profile, lap)
        rows = [
            ("loss", ("loss", "Pass" if check.loss_covered else "FAIL",
             "Every measured depth segment is covered by depth + lap." if check.loss_covered
             else "; ".join(f"{m.start}–{m.end} mm short by {m.width_mm} mm" for m in check.missing))),
            ("paper", ("paper", "Pass" if check.paper_within_lap else "FAIL",
             f"Intact paper only carries the {lap} mm lap "
             f"({sum(i.length for i in check.good_paper)} mm of end lap)." if check.paper_within_lap
             else f"{check.lap_overflow_mm} mm² of intact paper covered beyond the lap.")),
        ]
        if check.conflicts:
            for index, conflict in enumerate(check.conflicts):
                rows.append((f"protection-{index}", ("protection", "UNAVOIDABLE", conflict.describe())))
        else:
            bands = len(self.loss.protections)
            rows.append(("protection", ("protection", "Pass",
                         f"No lap crosses a protected band ({bands} recorded)." if bands
                         else "No protected bands recorded.")))
        self.paint_rows(self.check_grid, rows)
        width_line = " · ".join(
            f"{s.start}–{s.end}: {s.width} mm" for s in profile.segments
        )
        self.notice.set(f"Blank widths — {width_line}.")
