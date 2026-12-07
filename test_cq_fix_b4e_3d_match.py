"""3D per-piece stick framing matches the takeoff (owner 3:44 PM)."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
import viewer3d
from estimator import MaterialEstimator
import test_takeoff_accuracy as T
import test_cq_fix_b4c_roof_planes as B

HERE = os.path.dirname(os.path.abspath(__file__))
KYLE2 = os.path.join(HERE, 'kyle2.acad')
KYLES = os.path.join(HERE, 'kyles monstrosity.acad')


def _items(path):
    with open(path, encoding='utf-8') as f:
        return [dict(i) for i in json.load(f)['items']]


def _note_counts(rep):
    """Actual members in the notes (not +10% waste qty)."""
    import re
    out = {'rafter': 0, 'hip_rafter': 0, 'jack_rafter': 0}
    seen_jack = seen_hip = False
    for l in rep.lines:
        if l.category != 'Roof Framing':
            continue
        d = l.description.lower()
        n = l.notes or ''
        if 'jack rafter' in d:
            if not seen_jack:
                m = re.search(r'(\d+) jacks:', n)
                if m:
                    out['jack_rafter'] += int(m.group(1)); seen_jack = True
            continue
        if 'hip rafter' in d:
            if not seen_hip:
                m = re.search(r'(\d+) hips,', n)
                if m:
                    out['hip_rafter'] += int(m.group(1)); seen_hip = True
            continue
        if ' rafter \u00d7' in d or d.endswith(" rafter") or ' rafter \u00d7' in d or ' rafter ×' in d:
            for m in re.finditer(r'(\d+) (?:rafters|commons)', n):
                out['rafter'] += int(m.group(1))
    return out


def _build(items, **kw):
    s = T._settings(T._sections(False), **kw)
    faces = viewer3d.build_model(
        items, est_settings=s, floor_system=s.floor_system,
        roof_framing=s.roof_framing, include_roof=True,
        roof_style='hip' if kw.get('roof_framing') == 'stick' else 'gable',
        foundation='footer_block')
    return faces, viewer3d.last_framing_counts(), viewer3d.last_piece_framing_counts(), s


@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_kyle2_3d_members_match_takeoff_notes():
    items = _items(KYLE2)
    rep = B._run(items, **B.STICK_B)
    want = _note_counts(rep)
    # 43+43 Upper, 48+48 wings, 74 strip commons; 4 hips, 24 jacks
    assert want['rafter'] == 258, want   # B3 stations: ceil(L/s)+1 (+2 vs floor+1)
    assert want['hip_rafter'] == 4 and want['jack_rafter'] == 24, want
    cj = sum(l.qty for l in rep.lines if 'ceiling joist' in l.description)
    assert cj == 242
    _faces, d3, per, s = _build(items, **B.STICK_B)
    assert d3.get('rafter') == 258, d3
    assert d3.get('hip_rafter') == 4, d3
    assert d3.get('jack_rafter') == 24, d3
    assert d3.get('ceiling_joist') == 242, d3
    lay = MaterialEstimator().piece_roof_frame_layout(items, s)
    assert lay and len(lay) == 4
    labels = sorted(p['label'] for p in lay)
    assert 'Upper roof' in labels and any('56x9' in x or 'unlabelled' in x for x in labels)
    by = {p['label']: p['counts'] for p in lay}
    # wings + upper + strip
    assert sum(c['rafter'] for c in by.values()) == 258
    assert sum(c['hip_rafter'] for c in by.values()) == 4
    for row in per:
        for k, v in row['counts'].items():
            if k == 'ridge_beam':
                continue
            assert row['drawn'].get(k, 0) == v, (row, k)


@pytest.mark.skipif(not os.path.exists(KYLES), reason='kyles not here')
def test_kyles_3d_drops_the_nested_roof_and_matches():
    items = _items(KYLES)
    _faces, d3, per, s = _build(items, **B.STICK_B)
    lay = MaterialEstimator().piece_roof_frame_layout(items, s)
    assert lay and len(lay) == 1 and lay[0]['kind'] == 'hip'
    c = lay[0]['counts']
    assert c['rafter'] == 104 and c['hip_rafter'] == 4 and c['jack_rafter'] == 144, c
    assert d3.get('rafter') == 104, d3   # B3 stations (+2); was 102
    assert d3.get('hip_rafter') == 4 and d3.get('jack_rafter') == 144, d3
    assert d3.get('plane_rafter', 0) == 0
    rep = B._run(items, **B.STICK_B)
    cj = sum(l.qty for l in rep.lines if 'ceiling joist' in l.description)
    assert cj == 176                      # the real 50 ft span box (fix4f item 1), was 168
    assert d3.get('ceiling_joist') == 176, d3
    assert d3.get('plane_rafter', 0) == 0
    assert len(lay) == 1  # nested 41x56 dropped
    assert all(row['drawn'].get('rafter', 0) == row['counts']['rafter'] for row in per)


def test_single_piece_layout_is_none_and_3d_path_unchanged(monkeypatch):
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': 480, 'h': 360, 'label': 'Shop'},
             {'type': 'roof', 'x': -24, 'y': -24, 'w': 528, 'h': 408,
              'pitch': 6, 'ridge': 'x'}]
    s = T._settings(T._sections(False), **B.STICK_B)
    assert MaterialEstimator().piece_roof_frame_layout(items, s) is None
    # A one-room hip with no drawn roof stays on the B4b takeoff-matched path.
    hip = [{'type': 'room', 'x': 0, 'y': 0, 'w': 336, 'h': 480, 'label': 'Living'}]
    sh = T._settings(T._sections(False), roof_framing='stick', stick_roof_style='hip',
                     waste_pct=0, include_roof=True, building_type='building')
    viewer3d.build_model(hip, est_settings=sh, roof_framing='stick', include_roof=True,
                         roof_style='hip', foundation='slab')
    d3 = viewer3d.last_framing_counts()
    assert d3.get('hip_rafter') == 4 and d3.get('rafter', 0) > 0
    assert not viewer3d.last_piece_framing_counts()


def _hurricane_zs(faces):
    zs = []
    for f in faces or []:
        if f.get('m') == 'hurricane' or f.get('part') == 'tie':
            zs.append(min(v[2] for v in f['v']))
    return zs


@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_kyle2_hurricane_ties_sit_on_the_piece_plates():
    """Ties at each rafter-to-plate, not the plan-box 192 in (Wren 27c34f1)."""
    items = _items(KYLE2)
    faces, d3, per, s = _build(items, **B.STICK_B)
    zs = _hurricane_zs(faces)
    assert zs, 'no hurricane ties drawn'
    # Strap boxes run plate to plate+6; flange is at plate+3.5. No plan-box 192.
    # Raised short-side eave plate is 250.5 in (strap 252-258), not the
    # un-raised 216 in plate (Wren FAIL on 5951d9d).
    assert all((107.5 <= z <= 114.5) or (215.5 <= z <= 222.5)
               or (249.5 <= z <= 258.5) for z in zs), set(round(z, 1) for z in zs)
    assert any(249.5 <= z <= 258.5 for z in zs)
    assert not any(abs(z - 192.0) < 1.0 for z in zs)
    # Porch strip: ties only where its rafters bear (the house wall at
    # y=108 and the wing walls), none along its beamless north edge y=0.
    north, south = 0, 0
    for f in faces:
        if f.get('m') != 'hurricane' and f.get('part') != 'tie':
            continue
        xs = [v[0] for v in f['v']]; ys = [v[1] for v in f['v']]
        cx, cy = sum(xs)/len(xs), sum(ys)/len(ys)
        if 360.0 + 24 <= cx <= 1032.0 - 24:
            if cy < 54.0:
                north += 1
            elif cy < 108.0 + 8:
                south += 1
    assert north == 0, north
    assert south > 0
    # Same number as the list: 182 on the gables + 60 of the strip's 102.
    rep = B._run(items, **B.STICK_B)
    n_list = sum(l.qty for l in rep.lines if l.description.startswith('Hurricane tie (Simpson H2.5A)'))
    assert d3.get('hurricane') == n_list == 243, (d3.get('hurricane'), n_list)   # B3 stations: one more rafter
    assert any('north edge has no drawn bearing wall or beam' in w for w in rep.warnings)


@pytest.mark.skipif(not os.path.exists(KYLES), reason='kyles not here')
def test_kyles_ties_3d_equal_list():
    items = _items(KYLES)
    faces, d3, per, s = _build(items, **B.STICK_B)
    rep = B._run(items, **B.STICK_B)
    n_list = sum(l.qty for l in rep.lines if l.description.startswith('Hurricane tie (Simpson H2.5A)'))
    assert d3.get('hurricane') == n_list == 252   # B3 stations: +2 rafters, one tie each
    assert not [w for w in rep.warnings if 'no drawn bearing wall or beam under' in w]
