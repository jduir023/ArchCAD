# -*- coding: utf-8 -*-
"""cq-r18: owner-list Notes are code/engineering only, build-ordered, ASCII."""
from __future__ import annotations

import hashlib

from estimator import (
    NOTES_HEADER,
    ascii_owner_text,
    is_code_or_engineering_note,
    code_engineering_note_reasons,
    MaterialReport,
    MaterialEstimator,
    EstimatorSettings,
    render_material_list,
    WARNINGS_HEADER,
)
from tests._offscreen import app
from tests.test_cq_r14 import _close, _window


KY_FOOTING = (
    "2015 IRC (KY) has no deck footing table; sized per 2021 R507.3.1 / "
    "AWC DCA 6; confirm with the local building official."
)
MAX_POST_6_4 = "Max post spacing 6'-4\""

# Item-line (pre-Notes) bodies and detailed CSVs pinned before the cq-r18
# rendering change. Wren bodies are byte-identical. Pole-barn body changes
# only by folding the lag-bolt multiplication sign to 'x'.
WREN_FIXTURE_BODY = "642ecd1e205e0abd71d45397625b6206c04e0d891d53cfec6e87010c1fc6e551"  # port1h c3: stud-length ties, jack head note, waste helper, plate seat
WREN_ACAD_BODY = "c93dd85591eb652b93ead07382ca794e02a968aa748e4a110643996f49b604d8"  # port1h c3: stud-length ties, jack head note, waste helper, plate seat
POLE_BARN_BODY_BEFORE_X = "6a70228da5324d7e761f7e1e77aeda351b282499f3b34e30411afde571c4679b"
WREN_FIXTURE_CSV = "a9492c3b25206912e7e07104b1328f90455e77a78113f11bac132c346f61b705"  # port1h c3: stud-length ties, jack head note, waste helper, plate seat
WREN_ACAD_CSV = "e4a66d43ad0eb82e4267ece4c2ae51720cfae1c9d1b4d344c2bec8918e2fc183"  # port1h c3: stud-length ties, jack head note, waste helper, plate seat
POLE_BARN_CSV = "40ba4b3244ca21a31bf1324bd87b9296993296369e39a124066a0279eb36bf6a"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _notes_block(text: str) -> list[str]:
    if "\n" + NOTES_HEADER + "\n" not in text:
        return []
    rest = text.split("\n" + NOTES_HEADER + "\n", 1)[1]
    if "\n\n" + WARNINGS_HEADER + "\n" in rest:
        rest = rest.split("\n\n" + WARNINGS_HEADER + "\n", 1)[0]
    return [ln for ln in rest.splitlines() if ln]


def _body(text: str) -> str:
    return text.split("\n" + NOTES_HEADER + "\n", 1)[0]


def test_cq_r18_classifier_accepts_code_safety_and_engineering_notes():
    cases = {
        "code_citation": "Max post spacing 6'-4\" per IRC 2015 Table R507.6",
        "ky_footing": KY_FOOTING,
        "snow_psf": "Ground snow load 70 psf is over 40 psf; beam size and post spacing per supplier/PE.",
        "span_over_18_ft": "Joist span 20.1 ft is past IRC 2015 Table R507.6 / 2021 Table R507.5(1) (18 ft); beam size and post spacing per supplier/PE.",
        "middle_beam": "beam carries joists from both sides: outside Table R507.5, supplier/PE to confirm",
        "header_or_lvl": '36" opening \u2192 doubled 2x6; 37" RO, 40" header',
        "pe_or_supplier": "Size, length and count per supplier/PE.",
    }
    for rule, text in cases.items():
        assert is_code_or_engineering_note(text), text
        assert rule in code_engineering_note_reasons(text), (rule, code_engineering_note_reasons(text), text)
    print("test_cq_r18_classifier_accepts_code_safety_and_engineering_notes: PASS")


def test_cq_r18_classifier_rejects_routine_notes():
    rejected = [
        "1 girder line, 3-ply 2x12",
        "Before waste factor",
        "1 tube per 4 sheets",
        '24x24 garage, 4" slab',
        "Outer rim",
        "184 lf perimeter",
        "Over the ledger, under the siding",
        "24\" o.c. over 40 ft \u2014 7'4\" overall ht",
        "Cut from drops. Above the header and under the window sill.",
        "2 coats, 350 sqft/gal coverage, exterior walls only",
    ]
    for text in rejected:
        assert not is_code_or_engineering_note(text), (text, code_engineering_note_reasons(text))
    print("test_cq_r18_classifier_rejects_routine_notes: PASS")


# Exact pole-barn strings Wren called out (cq-r18 follow-up).
POLE_BARN_EMBED = (
    '10 columns: 4.0 ft embed + 12 ft above grade (KY min embed 4 ft, frost 24")'
)
POLE_BARN_TRUSS = (
    'Trusses @ 4 ft o.c. - order from local truss plant '
    '(verify bearing, snow 20 psf KY central)'
)
POLE_BARN_CORNER_TRIM = (
    '4 corners \u00d7 2 pieces up the 12 ft wall = 8, +10% waste. '
    'Profile per supplier.'
)
POLE_BARN_BASE_TRIM = (
    '100 lf wall base (perimeter minus door openings), +10% waste. '
    'Profile per supplier.'
)
HURRICANE_TIES = 'Hurricane ties per IRC R802.11 for uplift'


def test_cq_r18_classifier_pole_barn_keep_and_drop():
    assert is_code_or_engineering_note(POLE_BARN_EMBED)
    assert is_code_or_engineering_note(POLE_BARN_TRUSS)
    assert is_code_or_engineering_note(HURRICANE_TIES)
    assert "R802.11" in HURRICANE_TIES
    assert not is_code_or_engineering_note(POLE_BARN_CORNER_TRIM)
    assert not is_code_or_engineering_note(POLE_BARN_BASE_TRIM)
    assert POLE_BARN_CORNER_TRIM.endswith("Profile per supplier.")
    assert POLE_BARN_BASE_TRIM.endswith("Profile per supplier.")
    print("test_cq_r18_classifier_pole_barn_keep_and_drop: PASS")


def test_cq_r18_header_and_walk_house_notes():
    import test_takeoff_accuracy as T
    import test_material_list_format as F

    assert NOTES_HEADER == "Code and engineering notes"
    for rep in (T.drawing_report(), F.wren_report()):
        text = render_material_list(rep)
        notes = _notes_block(text)
        assert NOTES_HEADER in text.splitlines()
        assert MAX_POST_6_4 in "\n".join(notes)
        assert KY_FOOTING in "\n".join(notes)
        assert "Before waste factor" not in "\n".join(notes)
        assert "1 tube per 4 sheets" not in "\n".join(notes)
        assert "Outer rim" not in "\n".join(notes)
    print("test_cq_r18_header_and_walk_house_notes: PASS")


def test_cq_r18_notes_follow_build_order():
    import test_takeoff_accuracy as T

    rep = T.drawing_report()
    text = render_material_list(rep)
    notes = _notes_block(text)
    assert notes
    sections = [sec for sec, _n, _lines in rep.list_sections()]

    def _sec_index(line: str) -> int:
        for i, sec in enumerate(sections):
            if line.startswith(sec + " - ") or line.startswith(sec + ": "):
                return i
        return len(sections)  # unattached last

    idxs = [_sec_index(line) for line in notes]
    assert idxs == sorted(idxs), idxs
    if len(sections) in idxs:
        first = idxs.index(len(sections))
        assert all(i == len(sections) for i in idxs[first:])
    # No natural-sort jumble: Deck notes stay together after earlier sections.
    if "Deck" in sections:
        d = sections.index("Deck")
        deck_pos = [i for i, v in enumerate(idxs) if v == d]
        if deck_pos:
            assert deck_pos == list(range(deck_pos[0], deck_pos[-1] + 1))
    print("test_cq_r18_notes_follow_build_order: PASS")


def test_cq_r18_owner_list_is_plain_ascii():
    import test_material_list_format as F

    sample = '4 footings 18" \u00d7 3.5 ft; posts \u2264 6 ft; 36" opening \u2192 doubled; 1630 sqft \u00f7 600; ht \u00b7 heel \u2014 plant'
    folded = ascii_owner_text(sample)
    assert folded.isascii()
    assert "\u00d7" not in folded and "x" in folded
    assert "->" in folded and "<=" in folded
    for _name, rep in F._scenarios():
        text = render_material_list(rep)
        assert text.isascii(), (_name, {c for c in text if ord(c) > 127})
    print("test_cq_r18_owner_list_is_plain_ascii: PASS")


def test_cq_r18_item_lines_and_csv_byte_identical():
    import test_takeoff_accuracy as T
    import test_material_list_format as F

    fixture = T.drawing_report()
    acad = F.wren_report()
    barn = MaterialEstimator().run(
        [{"type": "room", "x": 0, "y": 0, "w": 360, "h": 480, "label": "Barn"}],
        EstimatorSettings(building_type="pole_barn"),
    )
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
    print("test_cq_r18_item_lines_and_csv_byte_identical: PASS")


def test_cq_r18_routine_notes_stay_on_the_report_and_csv():
    r = MaterialReport(list_style="house")
    r.add("Lumber", "2x4 stud x 8'", 10, "pcs", "Before waste factor")
    text = render_material_list(r)
    assert NOTES_HEADER not in text.splitlines()
    assert r.lines[0].notes == "Before waste factor"
    assert "Before waste factor" in r.to_csv()
    print("test_cq_r18_routine_notes_stay_on_the_report_and_csv: PASS")


def test_cq_r18_list_export_and_print_are_identical():
    qapp, w = _window()
    try:
        import test_takeoff_accuracy as T

        w._estimator_report = T.drawing_report()
        w._est_refresh_list_view()
        qapp.processEvents()
        shown = w._est_list_view.toPlainText()
        printed = w._est_owner_list_text(apply_filter=False)
        assert shown == printed
        assert shown.isascii()
        assert MAX_POST_6_4 in shown and KY_FOOTING in shown
        assert shown.splitlines().count(NOTES_HEADER) == 1
        assert "Before waste factor" not in _notes_block(shown)
    finally:
        _close(qapp, w)
        qapp.processEvents()
    print("test_cq_r18_list_export_and_print_are_identical: PASS")
