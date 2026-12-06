"""Read shop-survey grids as explicit spine intervals and leaf losses."""

import csv
import io
import re

from bookmend.case.documents import integer, survey_from
from bookmend.case.survey import DepthSegment, Protection


def _read_table(text, header, limit):
    if not isinstance(text, str) or len(text) > 29000:
        raise ValueError("Enter a survey table of at most 29,000 characters.")
    buffer = io.StringIO(text.removeprefix("﻿"), newline="")
    parser = csv.reader(buffer, strict=True)
    try:
        headings = next(parser, [])
        if [item.strip().lower() for item in headings] != list(header):
            raise ValueError("Expected columns: " + ", ".join(header))
        rows = []
        for row in parser:
            if not row or not any(item.strip() for item in row):
                continue
            if len(row) != len(header):
                raise ValueError(f"Line {parser.line_num} has {len(row)} cells; expected {len(header)}.")
            cleaned = [item.strip() for item in row]
            if any("\n" in cell or "\r" in cell for cell in cleaned):
                raise ValueError(f"Line {parser.line_num} has a line break inside one cell.")
            rows.append((parser.line_num, dict(zip(header, cleaned, strict=True))))
        if not 1 <= len(rows) <= limit:
            raise ValueError(f"The table needs 1 to {limit} data rows.")
        return rows
    except csv.Error as error:
        raise ValueError(f"The survey CSV is invalid near line {parser.line_num}.") from error


def _number(cells, name, line):
    value = cells[name]
    if not re.fullmatch(r"[0-9]{1,6}", value):
        raise ValueError(f"Line {line}: {name} must use a nonnegative whole number.")
    return int(value)


def _optional_table(text, header, limit):
    if text is None or not text.strip():
        return []
    return _read_table(text, header, limit)


def intake(name, height, saddle, readings, losses, profiles="", protections=""):
    integer(height, 20, 400, "Spine")
    before = _read_table(readings, ("start", "end", "before_um", "trial_um"), 150)
    damaged = _read_table(losses, ("key", "leaf", "start", "end", "depth"), 130)
    shaped = _optional_table(profiles, ("key", "start", "end", "depth"), 260)
    guarded = _optional_table(protections, ("key", "label", "start", "end", "reach"), 260)
    read = [
        {key: _number(cells, key, number) for key in cells}
        for number, cells in before
    ]
    damage = [
        {key: value if key in ("key", "leaf") else _number(cells, key, number) for key, value in cells.items()}
        for number, cells in damaged
    ]
    segments_by_key = {}
    for number, cells in shaped:
        segments_by_key.setdefault(cells["key"], []).append({
            "start": _number(cells, "start", number),
            "end": _number(cells, "end", number),
            "depth": _number(cells, "depth", number),
        })
    protections_by_key = {}
    for number, cells in guarded:
        protections_by_key.setdefault(cells["key"], []).append({
            "label": cells["label"],
            "start": _number(cells, "start", number),
            "end": _number(cells, "end", number),
            "reach": _number(cells, "reach", number),
        })
    for row in damage:
        key = row["key"]
        if key in segments_by_key:
            row["segments"] = segments_by_key[key]
        if key in protections_by_key:
            row["protections"] = protections_by_key[key]
    return survey_from({"name": name, "height": height, "saddle": saddle, "readings": read, "losses": damage})


def csv_text(survey, kind):
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    if kind == "readings":
        writer.writerow(("start", "end", "before_um", "trial_um"))
        writer.writerows((r.start, r.end, r.before_um, r.trial_um) for r in survey.readings)
    elif kind == "losses":
        writer.writerow(("key", "leaf", "start", "end", "depth"))
        writer.writerows((r.key, r.leaf, r.start, r.end, r.depth) for r in survey.losses)
    elif kind == "profiles":
        writer.writerow(("key", "start", "end", "depth"))
        for loss in survey.losses:
            writer.writerows(
                (loss.key, segment.start, segment.end, segment.depth)
                for segment in loss.measured_segments()
            )
    elif kind == "protections":
        writer.writerow(("key", "label", "start", "end", "reach"))
        for loss in survey.losses:
            writer.writerows(
                (loss.key, item.label, item.start, item.end, item.reach)
                for item in loss.protections
            )
    else:
        raise ValueError("Choose readings, losses, profiles or protections.")
    return output.getvalue()
