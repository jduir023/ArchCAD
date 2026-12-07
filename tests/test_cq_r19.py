# -*- coding: utf-8 -*-
"""cq-r19: KEEP Simpson H-series / hurricane-tie notes on every build type."""
from __future__ import annotations

from estimator import (
    NOTES_HEADER,
    is_code_or_engineering_note,
    code_engineering_note_reasons,
    MaterialEstimator,
    EstimatorSettings,
    render_material_list,
    _owner_note_item,
)
from tests.test_cq_r18 import (
    _sha,
    _body,
    _notes_block,
    WREN_FIXTURE_BODY,
    WREN_ACAD_BODY,
    POLE_BARN_BODY_BEFORE_X,
    WREN_FIXTURE_CSV,
    WREN_ACAD_CSV,
    POLE_BARN_CSV,
)


# One real tie note from each of the eight build types. The H-series
# name or 'hurricane tie' lives on the item; the note is the quantity
# wording that previously dropped (pole-barn H10 was already KEEP via
# bearing, and is now also tagged hurricane_tie).
TIE_NOTES = (
    ("walk_house", "H2.5A joist-to-beam tie", "One per joist at the beam"),
    (
        "pole_barn",
        "Truss-to-column bracket (Simpson H10 or equal)",
        "2 trusses that land on a column, both bearing walls",  # B3 GC-A15 (was "Two per truss")
    ),
    (
        "deck",
        "Hurricane tie at cantilever beam (Simpson H2.5A)",
        "One tie where each joist crosses the beam.",
    ),
    (
        "porch",
        "Hurricane tie at cantilever beam (Simpson H2.5A)",
        "One tie where each joist crosses the beam.",
    ),
    ("pergola", "Hurricane / rafter tie (H1)", "2 per rafter (both beams)"),
    ("carport", "Hurricane tie (H2.5A)", "1 per rafter at beam"),
    ("garage", "Hurricane tie (Simpson H2.5A)", "1 per joist end \u00d7 2 ends"),
    ("shed", "Hurricane tie (Simpson H2.5A)", "1 per joist end \u00d7 2 ends"),
)

_BARN = [{"type": "room", "x": 0, "y": 0, "w": 360, "h": 480, "label": "Barn"}]


def _report(build: str):
    import test_material_list_format as F

    if build == "walk_house":
        return F.wren_report()
    return MaterialEstimator().run(
        [dict(i) for i in _BARN],
        EstimatorSettings(building_type=build),
    )


def test_cq_r19_classifier_keeps_h_series_and_hurricane_tie():
    cases = [
        ("Use an H1 tie", None),
        ("Install H2.5A at each joist", None),
        ("H10 or equal at both truss bearings", None),
        ("Hurricane ties per IRC R802.11 for uplift", None),
        ("One per joist at the beam", "H2.5A joist-to-beam tie"),
    ]
    for note, item in cases:
        assert is_code_or_engineering_note(note, item), (note, item)
        assert "hurricane_tie" in code_engineering_note_reasons(note, item), (
            note,
            item,
            code_engineering_note_reasons(note, item),
        )
    print("test_cq_r19_classifier_keeps_h_series_and_hurricane_tie: PASS")


def test_cq_r19_one_tie_note_kept_for_each_build():
    for build, item, note in TIE_NOTES:
        assert is_code_or_engineering_note(note, item), (build, item, note)
        reasons = code_engineering_note_reasons(note, item)
        assert "hurricane_tie" in reasons, (build, reasons, item, note)
        rep = _report(build)
        hits = []
        for ln in rep.lines:
            n = (ln.notes or "").strip()
            it = _owner_note_item(ln, str(ln.section or ""))
            if n == note and it == item:
                hits.append(ln)
        assert hits, (build, "missing tie line", item, note)
        text = render_material_list(rep)
        notes = "\n".join(_notes_block(text))
        assert note.replace("\u00d7", "x") in notes or note in notes, (
            build,
            notes,
            note,
        )
        assert "H1" in item or "H2.5A" in item or "H10" in item or "hurricane tie" in item.lower()
    print("test_cq_r19_one_tie_note_kept_for_each_build: PASS")


def test_cq_r19_hdu_header_and_hclips_are_not_hurricane_ties():
    # These H-something tokens must not fire the new rule.
    not_ties = [
        ("Simpson HDU8 holdown, 2 per post", None),
        ("2 per post", "Simpson HDU8 holdown"),
        ("2 per panel edge", "Plywood H-clips (panel edge support)"),
        (
            '72" opening \u2192 doubled 2x10; 73" RO, 79" header',
            "2x10 header \u00d7 8' (door)",
        ),
        (
            "Cut from drops. Above the header and under the window sill.",
            "2x6 header \u00d7 8' (window)",
        ),
        ("One per joist at the beam", None),  # note alone, no type name
        ('Graspable, 34-38" ht', "Handrail"),
    ]
    for note, item in not_ties:
        reasons = code_engineering_note_reasons(note, item)
        assert "hurricane_tie" not in reasons, (note, item, reasons)
    # Header-table notes still KEEP via the existing header rule, not H-series.
    header_note = '72" opening \u2192 doubled 2x10; 73" RO, 79" header'
    assert is_code_or_engineering_note(header_note, "2x10 header \u00d7 8' (door)")
    assert "header_or_lvl" in code_engineering_note_reasons(
        header_note, "2x10 header \u00d7 8' (door)"
    )
    print("test_cq_r19_hdu_header_and_hclips_are_not_hurricane_ties: PASS")


def test_cq_r19_item_lines_and_csv_byte_identical():
    import test_takeoff_accuracy as T
    import test_material_list_format as F

    fixture = T.drawing_report()
    acad = F.wren_report()
    barn = _report("pole_barn")
    assert _sha(_body(render_material_list(fixture))) == WREN_FIXTURE_BODY
    assert _sha(_body(render_material_list(acad))) == WREN_ACAD_BODY
    assert _sha(fixture.to_csv()) == WREN_FIXTURE_CSV
    assert _sha(acad.to_csv()) == WREN_ACAD_CSV
    assert _sha(barn.to_csv()) == POLE_BARN_CSV
    barn_body = _body(render_material_list(barn))
    restored = barn_body.replace(
        '30-Lag bolt 1/2"x4" (girt-to-column)',
        '30-Lag bolt 1/2"\u00d74" (girt-to-column)',
    )
    assert _sha(restored) == POLE_BARN_BODY_BEFORE_X
    print("test_cq_r19_item_lines_and_csv_byte_identical: PASS")
