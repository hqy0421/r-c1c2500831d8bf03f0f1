import unittest
from dataclasses import replace

from bookmend.casework import DepthSegment, Protection, load_bench
from bookmend.fabrication.shaping import check_coverage, shape_guard
from bookmend.job import Job
from bookmend.worksheet import make_sheet


class ShapingTests(unittest.TestCase):
    def setUp(self):
        catalog, surveys = load_bench()
        self.catalog = catalog
        self.survey = surveys[0]
        self.job = Job(self.survey, catalog)
        self.g06 = next(loss for loss in self.survey.losses if loss.key == "G06")

    def test_profile_follows_each_measured_segment_instead_of_deepest_strip(self):
        profile = shape_guard(self.g06, 5)
        widths = {(segment.start, segment.end): segment.width for segment in profile.segments}
        # End laps keep only the lap width, not the deepest depth.
        self.assertEqual(widths[(40, 45)], 5)
        self.assertEqual(widths[(69, 74)], 5)
        # Each measured band keeps its own depth plus the same lap.
        self.assertEqual(widths[(45, 53)], 2 + 5)
        self.assertEqual(widths[(53, 62)], 5 + 5)
        self.assertEqual(widths[(62, 69)], 3 + 5)
        self.assertEqual(profile.max_width, 10)

    def test_shaped_guard_covers_every_loss_segment_and_only_the_lap_on_good_paper(self):
        fit = self.job.preview()
        guard = next(part for part in fit.parts if part.key == "G06")
        check = guard.coverage
        self.assertTrue(check.loss_covered)
        self.assertEqual(check.missing, ())
        self.assertTrue(check.paper_within_lap)
        self.assertEqual(check.lap_overflow_mm, 0)
        # The two end-lap stretches are the only intact paper the blank touches.
        self.assertEqual(
            sorted((row.start, row.end, row.width_mm) for row in check.good_paper),
            [(40, 45, 5), (69, 74, 5)],
        )
        self.assertTrue(fit.ready)

    def test_single_depth_loss_still_shapes_but_uses_one_band(self):
        g32 = next(loss for loss in self.survey.losses if loss.key == "G32")
        profile = shape_guard(g32, 5)
        self.assertEqual([(s.start, s.end, s.width) for s in profile.segments],
                         [(125, 130, 5), (130, 152, 9), (152, 157, 5)])

    def test_handwriting_band_conflict_names_the_unavoidable_lap_segment(self):
        # Ink band begins 3 mm in from the edge; the 5 mm lap must cross it.
        note = Protection("Margin note", 56, 60, reach=3)
        loss = replace(self.g06, protections=(note,))
        self.job.set_protections("G06", (note,))
        fit = self.job.preview()
        guard = next(part for part in fit.parts if part.key == "G06")
        conflict = guard.coverage.conflicts[0]
        self.assertEqual((conflict.start, conflict.end), (56, 60))
        self.assertEqual(conflict.lap_on_band, 2)
        self.assertEqual(conflict.kind, "handwriting band")
        self.assertIn("56–60 mm", conflict.describe())
        self.assertFalse(guard.coverage.protects_clear)
        self.assertFalse(fit.ready)
        self.assertFalse(fit.protections_clear)
        self.assertTrue(any("Margin note" in problem for problem in guard.problems))

    def test_good_paper_tongue_at_the_edge_is_flagged_over_its_whole_span(self):
        tongue = Protection("Deckled tongue", 84, 89, reach=0)
        self.job.set_protections("G19", (tongue,))
        fit = self.job.preview()
        guard = next(part for part in fit.parts if part.key == "G19")
        conflict, = guard.coverage.conflicts
        self.assertEqual((conflict.start, conflict.end, conflict.lap_on_band), (84, 89, 5))
        self.assertEqual(conflict.kind, "good-paper tongue")
        self.assertFalse(fit.ready)

    def test_protection_outside_lap_reach_does_not_block(self):
        # A deep band that the lap never reaches leaves the trial exportable.
        note = Protection("Deep note", 56, 60, reach=5)
        self.job.set_protections("G06", (note,))
        self.assertTrue(self.job.preview().ready)

    def test_reducing_lap_clears_the_protection_but_is_itself_rejected_below_minimum(self):
        note = Protection("Margin note", 56, 60, reach=3)
        self.job.set_protections("G06", (note,))
        # Lap of 3 mm stops exactly at the band edge, so the conflict disappears.
        self.job.change_guard("G06", 45, 69, 5, "kozo", 3)
        guard = next(part for part in self.job.preview().parts if part.key == "G06")
        self.assertEqual(guard.coverage.conflicts, ())
        # Lap of 2 removes the conflict but violates the 3 mm minimum, still blocking export.
        self.job.change_guard("G06", 45, 69, 5, "kozo", 2)
        fit = self.job.preview()
        guard = next(part for part in fit.parts if part.key == "G06")
        self.assertEqual(guard.coverage.conflicts, ())
        self.assertTrue(any("at least 3 mm" in problem for problem in guard.problems))
        self.assertFalse(fit.ready)

    def test_export_requires_both_protection_and_paper_coverage_gates(self):
        note = Protection("Margin note", 56, 60, reach=3)
        self.job.set_protections("G06", (note,))
        with self.assertRaisesRegex(ValueError, "conflicts"):
            make_sheet(self.job)
        self.job.set_protections("G06", ())
        svg = make_sheet(self.job)
        self.assertIn("data-contour", svg)

    def test_recorded_segments_round_trip_through_a_shaped_loss(self):
        segments = (
            DepthSegment(45, 58, 2), DepthSegment(58, 64, 6), DepthSegment(64, 69, 1),
        )
        self.job.shape_loss("G06", 45, 69, segments, "kozo", 5)
        loss = next(item for item in self.job.survey.losses if item.key == "G06")
        self.assertEqual(loss.depth, 6)
        self.assertEqual(loss.measured_segments(), segments)
        profile = shape_guard(loss, 5)
        self.assertEqual(profile.max_width, 11)
        check = check_coverage(loss, profile, 5)
        self.assertTrue(check.passes)

    def test_segments_must_join_without_gaps(self):
        bad = (DepthSegment(45, 58, 2), DepthSegment(60, 69, 3))
        with self.assertRaisesRegex(ValueError, "join without gaps"):
            self.job.shape_loss("G06", 45, 69, bad, "kozo", 5)

    def test_contour_path_is_a_closed_polygon_along_the_segmented_edge(self):
        profile = shape_guard(self.g06, 5)
        d = profile.path_d(8.0, 33.0)
        self.assertTrue(d.startswith("M 8 33"))
        self.assertTrue(d.endswith("Z"))
        # The deepest band pushes the contour to x = 8 + 10 = 18 mm.
        self.assertIn("18", d)
        # Returns to the head edge at the tail end of the blank.
        self.assertTrue(f"8 {33 + profile.length:g}" in d)


if __name__ == "__main__":
    unittest.main()
