
"""Regression tests for Wren Walk #45 - Italianate Villa (Batch 43).

Walk #45 on 5616af4 built an Italianate Villa (2-story brick villa: two 16x16 ft
rooms plus a 12x6 ft SE wing on each storey, an 18x6 ft front metal-awning porch
recessed west of the SE wing, a 20x6 ft rear deck) and logged 2 bugs:

1. MEDIUM: the front porch stairs went off the porch's west side into the yard
   instead of south toward the front walkway, and the front railing stayed
   unbroken. The porch is ledgered on its east edge against the SE wing, so the
   edge opposite the ledger is the west side and the Batch 42 covered-porch rule
   (opposite the ledger, facing the front) never fired.
   Fix: a covered Porch that sits in front of the enclosed house takes any free
   edge that faces the plan front, whichever edge carries the ledger.
2. LOW/MEDIUM: a pale cream strip on the west face of the SE wing where it meets
   the porch. Not trim: the porch-facing skin (x 46.2) of the wing's west wall
   was drywall and the wing-interior skin (x 49.8) was siding, on both storeys.
   Fix: _swap_reversed_wall_skins trades the materials of such a reversed pair
   when the outer skin faces a Porch and looks back toward the house centre.
3. Bundles Preset #44 "Italianate Villa" (assets/presets/italianate-villa.acad,
   7,598 B, 27 items, SHA256 17b7f6b8056ebb89dda00222d88baef628605bd6255f5a8baeae89ce7318640c).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

import viewer3d as v3
from drawing_library import house_preset_path, list_house_presets
from scene3d import build_scene


REPO = Path(__file__).resolve().parents[1]
PRESET_NAME = "italianate-villa.acad"
PRESET_PATH = REPO / "assets" / "presets" / PRESET_NAME
EXPECTED_BYTES = 7598
EXPECTED_SHA256 = "17b7f6b8056ebb89dda00222d88baef628605bd6255f5a8baeae89ce7318640c"


def _bb(f):
    pts = f.get("v") or f.get("pts") or ()
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    zs = [p[2] for p in pts]
    return min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)


_WIN = []


def _window():
    """The real MainWindow, opened headless (offscreen)."""
    if not _WIN:
        from tests._offscreen import app
        app()
        from mainwindow import MainWindow
        _WIN.append(MainWindow())
    return _WIN[0]


def _faces(name=PRESET_NAME):
    """Batch 44: build through the REAL app path (MainWindow opens the preset and
    builds 3D with the drawing's estimator settings). Batch 43 called
    build_model(items, foundation='crawl', stories=2, rich=True) without
    est_settings, so the brick villa was modelled with vinyl siding, its porch got
    a ledger, and the test passed while live 3D still put the stairs on the west
    side (a brick veneer wall takes no ledger)."""
    w = _window()
    assert w._open_preset(name), name
    return w._build_3d_faces('', rich=True)[0]


def _faces_bare(name=PRESET_NAME):
    """The old model-only path (no estimator settings), kept for comparison."""
    data = json.loads((REPO / "assets" / "presets" / name).read_text(encoding="utf-8"))
    return v3.build_model(data["items"], foundation="crawl", stories=2, rich=True)


def test_preset_44_bundled_and_listed():
    assert PRESET_PATH.is_file()
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == EXPECTED_BYTES
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA256
    data = json.loads(raw.decode("utf-8"))
    assert len(data.get("items") or []) == 27
    presets = list_house_presets()
    names = [Path(fn).name for _label, fn in presets]
    assert len(presets) == 57, names
    assert ("Italianate Villa", PRESET_NAME) in [
        (label, Path(fn).name) for label, fn in presets]
    assert house_preset_path(PRESET_NAME).resolve() == PRESET_PATH.resolve()


def test_bug1_front_porch_stairs_on_front_edge_toward_walkway():
    faces = _faces()
    # Front porch: x -168..48, y 96..168 (front edge y = 168), SE wing x 48..192.
    deck = [_bb(f) for f in faces if f.get("m") == "deck"]
    front_treads = [b for b in deck if b[1] > 168.5]
    assert front_treads, "front porch stairs are not on the front edge"
    assert all(b[0] >= -78.5 and b[3] <= -41.5 for b in front_treads), front_treads
    # No stair flight left on the porch west side edge.
    west_treads = [b for b in deck
                   if b[3] < -168.5 and b[0] > -240.0 and b[1] > 90.0 and b[4] < 175.0]
    assert west_treads == []
    # Front railing is cut at the stair opening (x -78..-42).
    runs = [_bb(f) for f in faces if f.get("m") == "rail"
            and abs(_bb(f)[1] - 168.8) < 0.4 and abs(_bb(f)[4] - 168.8) < 0.4
            and _bb(f)[3] - _bb(f)[0] > 5.0]
    assert runs
    assert not any(b[0] < -43.0 and b[3] > -77.0 for b in runs), runs
    # West side railing stays continuous.
    west_runs = [_bb(f) for f in faces if f.get("m") == "rail"
                 and abs(_bb(f)[0] + 168.8) < 0.4 and abs(_bb(f)[3] + 168.8) < 0.4
                 and _bb(f)[4] - _bb(f)[1] > 5.0]
    assert west_runs
    assert min(b[1] for b in west_runs) <= 96.5 and max(b[4] for b in west_runs) >= 167.5
    # Awning cover posts on the front edge flank the stair opening.
    posts = {(_bb(f)[0], _bb(f)[3]) for f in faces
             if f.get("detail") == "coverpost" and _bb(f)[1] > 168.5}
    assert any(px < -78.0 and qx > -98.0 for px, qx in posts), posts
    assert any(qx > -42.0 and px < -22.0 for px, qx in posts), posts
    assert not any(px < -42.0 and qx > -78.0 for px, qx in posts), posts


def test_bug1_rear_deck_stairs_stay_on_west_end():
    faces = _faces()
    # Batch 44: on the real app path the brick villa's rear deck has no ledger
    # (veneer wall), and its stairs come off the deck's east end (x 120..160),
    # which is what Wren saw and passed in the live spot-check. The model-only
    # path (vinyl default, ledger on y1) puts them on the west end.
    rear = [_bb(f) for f in faces if f.get("m") == "deck"
            and (_bb(f)[0] > 120.5 or _bb(f)[3] < -120.5)
            and _bb(f)[1] > -170.0 and _bb(f)[4] < -95.0
            and _bb(f)[3] - _bb(f)[0] > 1.0]
    assert rear, "rear deck lost its end stairs"
    assert all(b[0] > 120.5 for b in rear), rear
    bare = [_bb(f) for f in _faces_bare() if f.get("m") == "deck"
            and _bb(f)[3] < -120.5 and _bb(f)[1] > -170.0 and _bb(f)[4] < -95.0
            and _bb(f)[3] - _bb(f)[0] > 1.0]
    assert bare, "model-only path lost its west-end rear stairs"


def test_bug1_greek_revival_and_dogtrot_stairs_unchanged():
    faces = _faces("greek-revival.acad")
    front = [_bb(f) for f in faces if f.get("m") == "deck" and _bb(f)[1] > 216.5]
    assert front and all(b[0] >= -18.5 and b[3] <= 18.5 for b in front)
    data = json.loads((REPO / "assets" / "presets" / "appalachian-dogtrot-cabin.acad")
                      .read_text(encoding="utf-8"))
    faces = v3.build_model(data["items"], foundation="crawl", stories=2, rich=True)
    assert faces


def _wall_plane_materials(name, planes, y_lo, y_hi):
    faces = _faces(name)
    sc = build_scene(faces, None, "exterior",
                     {"stage": "furnished", "style": "shaded", "framing": True})
    hits = {}
    for m in sc.meshes:
        if m.part != "wall":
            continue
        V = np.asarray(m.verts)          # scene verts are (x, z, y)
        idx = np.asarray(m.index).reshape(-1, 3)
        for t in idx:
            p = V[t]
            for plane in planes:
                if not np.all(np.abs(p[:, 0] - plane) < 0.15):
                    continue
                if p[:, 2].min() < y_lo or p[:, 2].max() > y_hi:
                    continue
                if p[:, 2].max() - p[:, 2].min() < 8.0:
                    continue    # Batch 44: skip the 3.6 in corner-post return faces
                story = 1 if p[:, 1].mean() < 96.0 else 2
                hits.setdefault((round(plane), story), set()).add(str(m.material))
    return hits


def test_bug2_se_wing_west_face_is_siding_on_porch_side():
    # Wing west wall: porch-side skin x 46.2, wing-side skin x 49.8.
    hits = _wall_plane_materials(PRESET_NAME, (46.2, 49.8), 94.0, 170.0)
    for story in (1, 2):
        outer = hits.get((46, story), set())
        inner = hits.get((50, story), set())
        assert any(m.startswith("siding") for m in outer), (story, outer)
        assert not any(m.startswith("drywall") for m in outer), (story, outer)
        assert any(m.startswith("drywall") for m in inner), (story, inner)
        assert not any(m.startswith("siding") for m in inner), (story, inner)


def test_bug2_skin_swap_limited_to_porch_facing_reversed_walls():
    # Audit: the swap must leave deck / patio / courtyard facing walls alone.
    swapped = {}
    orig = v3._swap_reversed_wall_skins
    cur = [None]

    def spy(faces, items, wall_h):
        before = {id(f): f.get("m") for f in faces}
        orig(faces, items, wall_h)
        n = sum(1 for f in faces if id(f) in before and before[id(f)] != f.get("m"))
        if n:
            swapped[cur[0]] = n

    v3._swap_reversed_wall_skins = spy
    try:
        for _label, fn in list_house_presets():
            cur[0] = Path(fn).name
            _faces(cur[0])
    finally:
        v3._swap_reversed_wall_skins = orig
    # Batch 44: Preset #45 Acadian Creole Cottage has the same porch-facing
    # reversed wall skins and gets the same correction (4 faces).
    assert set(swapped) <= {"italianate-villa.acad", "mediterranean-courtyard.acad",
                            "shouse-metal-barndo.acad",
                            "acadian-creole-cottage.acad"}, swapped
    # Batch 45: _orient_reentrant_open_air_walls now faces porch-facing
    # re-entrant walls outward before they are cut, so the Italianate, Shouse
    # and Acadian skins are already right and the later swap has nothing to
    # trade there. Only Mediterranean Courtyard's porch-facing skins still
    # reach the swap reversed.
    assert "italianate-villa.acad" not in swapped, swapped


def test_bug1_live_path_passes_brick_settings_and_porch_has_no_ledger():
    # Documents the divergence: the app path hands build_model the brick
    # (masonry) estimator settings, and the porch then has no ledger.
    w = _window()
    assert w._open_preset(PRESET_NAME)
    seen = []
    orig_bm = v3.build_model
    orig_ss = v3._deck_stair_side

    def bm(*a, **k):
        seen.append(k.get('est_settings'))
        return orig_bm(*a, **k)

    calls = []

    def ss(lay, house_items=None):
        r = orig_ss(lay, house_items)
        calls.append((lay.get('kind'), (lay.get('ledger') or {}).get('edge'), r))
        return r

    import mainwindow  # noqa: F401
    v3.build_model = bm
    v3._deck_stair_side = ss
    try:
        w._build_3d_faces('', rich=True)
    finally:
        v3.build_model = orig_bm
        v3._deck_stair_side = orig_ss
    assert seen and seen[-1] is not None
    assert 'masonry' in str(getattr(seen[-1], 'siding_type', '')).lower()
    porch = [c for c in calls if c[0] == 'Porch']
    assert porch and all(c[1] is None for c in porch), porch
    assert all(c[2] == 'y1' for c in porch), porch


def test_bug1_front_stairs_match_between_app_path_and_model_path():
    for faces in (_faces(), _faces_bare()):
        deck = [_bb(f) for f in faces if f.get('m') == 'deck']
        assert [b for b in deck if b[1] > 168.5]
        assert [b for b in deck
                if b[3] < -168.5 and b[0] > -240.0 and b[1] > 90.0 and b[4] < 175.0] == []
