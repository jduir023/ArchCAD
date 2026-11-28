# -*- coding: utf-8 -*-
"""cq-r20: harden H-series tie matching; add the gazebo hurricane-tie note."""
from __future__ import annotations

from estimator import (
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
from tests.test_cq_r19 import TIE_NOTES, _report


# Bare H-numbers that look like a height, a shelf size, or a SKU must DROP.
H_SERIES_FALSE_POSITIVES = (
    'Shelf H10"',
    'H10" shelf',
    "shelf bracket H10",
    "SKU-H1-BOX",
)

GAZEBO_TIE_ITEM = "Hurricane tie (rafters)"
GAZEBO_TIE_NOTE = "1 per rafter at each bearing"


def test_cq_r20_false_h_tokens_drop():
    for text in H_SERIES_FALSE_POSITIVES:
        assert not is_code_or_engineering_note(text), (
            text,
            code_engineering_note_reasons(text),
        )
        assert "hurricane_tie" not in code_engineering_note_reasons(text)
    print("test_cq_r20_false_h_tokens_drop: PASS")


def test_cq_r20_eight_tie_notes_still_keep():
    for build, item, note in TIE_NOTES:
        assert is_code_or_engineering_note(note, item), (build, item, note)
        reasons = code_engineering_note_reasons(note, item)
        assert "hurricane_tie" in reasons, (build, reasons, item, note)
        rep = _report(build)
        hits = [
            ln
            for ln in rep.lines
            if (ln.notes or "").strip() == note
            and _owner_note_item(ln, str(ln.section or "")) == item
        ]
        assert hits, (build, "missing tie line", item, note)
        notes = "\n".join(_notes_block(render_material_list(rep)))
        assert note.replace("\u00d7", "x") in notes or note in notes, (build, notes, note)
    print("test_cq_r20_eight_tie_notes_still_keep: PASS")


def test_cq_r20_gazebo_hurricane_tie_note():
    barn = [{"type": "room", "x": 0, "y": 0, "w": 360, "h": 480, "label": "Barn"}]
    rep = MaterialEstimator().run(
        [dict(i) for i in barn],
        EstimatorSettings(building_type="gazebo"),
    )
    ties = [ln for ln in rep.lines if (ln.description or "") == GAZEBO_TIE_ITEM]
    assert len(ties) == 1, [ln.description for ln in ties]
    ln = ties[0]
    assert ln.notes == GAZEBO_TIE_NOTE
    assert ln.unit == "each"
    assert ln.qty and float(ln.qty) > 0
    # Note-only change: the owner list should now surface this line.
    notes = "\n".join(_notes_block(render_material_list(rep)))
    assert GAZEBO_TIE_NOTE in notes
    assert is_code_or_engineering_note(ln.notes, _owner_note_item(ln, str(ln.section or "")))
    # The detailed-CSV note cell for this line now carries the new string.
    csv = rep.to_csv()
    assert GAZEBO_TIE_NOTE in csv
    print("test_cq_r20_gazebo_hurricane_tie_note: PASS")


def test_cq_r20_item_lines_and_non_gazebo_csv_byte_identical():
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
    print("test_cq_r20_item_lines_and_non_gazebo_csv_byte_identical: PASS")
