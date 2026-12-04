"""3D Phase 1b (owner t815u): deck covers (awning / pergola) and composite decking.
One plan feeds the estimate and the 3D model; wood decks with no cover stay identical."""
import os, sys, json, dataclasses, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import viewer3d as v3
import deck_cover
from estimator import MaterialEstimator
import test_takeoff_accuracy as T

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, 'test_data', 'deck_samples')
_DECK_WORDS = ('Deck board', 'deck screws', 'Composite', 'composite', 'clips', 'fascia')


def _items(name):
    with open(os.path.join(SAMPLES, name + '.acad'), encoding='utf-8') as f:
        return json.load(f)['items']


def _lines(items, **kw):
    s = dataclasses.replace(T._settings(T._sections(False)), **kw)
    rep = MaterialEstimator().run([dict(i) for i in items], s)
    return [(l.category, l.description, l.qty, l.unit) for l in rep.lines]


def _per_box():
    tmp = []
    v3._prism(tmp, [(0, 0), (1, 0), (1, 1), (0, 1)], 0, 1, 'x', 1)
    return len(tmp)


def _faces(cfg, surface='wood'):
    return v3.build_model(_items('deck-wood'), wall_height_in=96.0, foundation='crawl',
                          pole={'deck_cover': cfg, 'deck_surface': {'material': surface}})


def test_defaults_keep_wood_takeoff_identical():
    it = _items('deck-wood')
    base = _lines(it)
    assert base == _lines(it, deck_material='wood', deck_cover='none')
    assert not any('Cover:' in l[1] or 'omposite' in l[1] for l in base)
    assert any('Deck board (' in l[1] for l in base)


def test_composite_swaps_boards_and_fasteners_only():
    it = _items('deck-wood')
    w = _lines(it)
    g = _lines(it, deck_material='composite', deck_comp_style='grooved', deck_comp_color='Walnut')
    wb = [l[2] for l in w if 'Deck board (' in l[1]]
    gb = [l[2] for l in g if 'Composite deck board, grooved, Walnut (' in l[1]]
    assert wb and gb == wb                                  # same rows and lengths
    assert not any('3" deck screws (exterior)' in l[1] for l in g)
    assert any('hidden-fastener clips' in l[1] and l[2] > 0 for l in g)
    assert any('Composite fascia board' in l[1] and l[2] > 0 for l in g)
    s = _lines(it, deck_material='composite', deck_comp_style='solid')
    ws = [l for l in w if '3" deck screws (exterior)' in l[1]][0]
    ss = [l for l in s if 'composite deck screws' in l[1]][0]
    assert ss[2] == ws[2]                                   # face screws replace the wood screws 1:1
    rest = lambda L: sorted(l for l in L if not any(k in l[1] for k in _DECK_WORDS))
    assert rest(w) == rest(g) == rest(s)                    # nothing else in the list moves


def test_cover_lines_add_without_touching_the_deck():
    it = _items('deck-wood')
    w = _lines(it)
    for st, rf, want in (('awning', 'metal', 'Metal roof panel'), ('awning', 'shingles', 'Architectural shingles'),
                         ('awning', 'polycarbonate', 'Polycarbonate corrugated panel'), ('pergola', 'metal', 'shade slat')):
        c = _lines(it, deck_cover=st, deck_cover_roofing=rf)
        assert [l for l in c if 'Cover:' not in l[1]] == w
        assert any(want in l[1] for l in c), (st, rf)
        for key in ('Cover: PT 6x6 post', 'footing tube', 'ABU66', 'beam (2-ply)', 'ledger ×', 'rafter'):
            assert any(key in l[1] and l[2] > 0 for l in c), (st, key)


def test_cover_3d_matches_takeoff_counts():
    k = _per_box()
    it = _items('deck-wood')
    for cfg in ({'style': 'awning', 'roofing': 'metal', 'pitch': 2.0}, {'style': 'pergola'}):
        faces = _faces(cfg)
        L = _lines(it, deck_cover=cfg['style'], deck_cover_roofing=cfg.get('roofing', 'metal'),
                   deck_cover_pitch=cfg.get('pitch', 2.0))
        posts_t = [l for l in L if 'Cover: PT 6x6 post' in l[1]][0][2]
        raf_t = [l for l in L if l[1].startswith('Rear Deck: Cover: PT') and 'rafter' in l[1]][0][2]
        posts_3d = sum(1 for f in faces if f.get('detail') == 'coverpost') // k
        raf_faces = sum(1 for f in faces if f.get('detail') == 'coverrafter')
        assert posts_3d == posts_t and posts_t >= 2
        assert raf_faces == raf_t * (6 if cfg['style'] == 'awning' else k)
        if cfg['style'] == 'pergola':
            slat_t = [l for l in L if 'shade slat' in l[1]][0][2]
            pieces = sum(deck_cover._runs(240 / 12.0 + 2.0).values())   # stock pieces per slat
            assert sum(1 for f in faces if f.get('detail') == 'coverslat') // k * pieces == slat_t
        else:
            assert any(f.get('m') == 'roof' and f.get('detail') == 'metal' for f in faces)
    assert not any(f.get('m') == 'cover_frame' for f in _faces({'style': 'none'}))
    # composite fascia is drawn only for a composite deck (it is listed only then)
    assert not any(f.get('detail') == 'deckfascia' for f in _faces({'style': 'none'}))
    assert any(f.get('detail') == 'deckfascia' for f in _faces({'style': 'none'}, 'composite'))


def test_cover_and_deck_stages():
    S = v3.SEQ_BASE
    keys = [k for _l, k in v3.BUILD_SEQUENCE]
    roof_frame = keys.index('seq_roofframe')
    floor = keys.index('seq_floor')
    assert v3._stage_allows('cover_frame', S + roof_frame)
    assert not v3._stage_allows('cover_frame', S + floor)
    assert v3._stage_allows('deck_frame', S + floor)
    assert not v3._stage_allows('deck', S + floor)
    assert v3._stage_allows('deck', S + keys.index('seq_exterior'))


def test_old_deck_stage_test_has_no_silent_skip():
    import scene3d
    quad = [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)]
    faces = [{'m': m, 'v': quad, 'n': (0, 0, 1), 'detail': ''} for m in ('deck', 'deck_frame', 'porch', 'rail')]
    cam = {'az': 0.85, 'el': 0.58, 'center': (0, 0, 0)}

    def mats(stage):
        flt = {'stage': stage, 'framing': True, 'framing_ghost': False, 'fixtures': True}
        return {(t[0] if isinstance(t, tuple) else t)['m'] for t in scene3d.visible_faces(faces, cam, 'exterior', flt)}
    a, b = mats('seq_floor'), mats('seq_exterior')
    assert 'deck' not in a and 'deck_frame' in a
    assert {'deck', 'deck_frame', 'rail'} <= b


def test_walnut_reads_dark():
    hx = dict(v3.DECK_COMPOSITE_COLORS)['Walnut'].lstrip('#')
    r, g, b = (int(hx[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    assert 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.4 and r > b


def test_deck_opts_saved_only_when_set_and_read_back(tmp_path):
    import mainwindow as mw
    from tests.test_cq_wainscot import _make_window
    w = _make_window()
    assert w._deck_opts == mw._DECK_OPTS_DEFAULT
    p = tmp_path / 'd.acad'
    shutil.copy(os.path.join(SAMPLES, 'deck-wood.acad'), p)
    w._deck_opts_read(str(p))
    assert w._deck_opts == mw._DECK_OPTS_DEFAULT
    w._est_write_settings_to_file(str(p))
    est = json.load(open(p, encoding='utf-8'))['estimator']
    assert 'deck_surface' not in est and 'deck_cover' not in est
    w._deck_opts = dict(mw._DECK_OPTS_DEFAULT, material='composite', comp_color='Walnut',
                        cover='awning', cover_roofing='shingles', cover_pitch=3.0)
    w._est_write_settings_to_file(str(p))
    est = json.load(open(p, encoding='utf-8'))['estimator']
    assert est['deck_surface'] == {'material': 'composite', 'style': 'grooved', 'color': 'Walnut'}
    assert est['deck_cover'] == {'style': 'awning', 'roofing': 'shingles', 'pitch': 3.0}
    w._deck_opts = dict(mw._DECK_OPTS_DEFAULT)
    w._deck_opts_read(str(p))
    assert w._deck_opts['material'] == 'composite' and w._deck_opts['cover'] == 'awning'
    assert w._deck_opts['cover_pitch'] == 3.0
    kw = w._est_optional_settings_kwargs()
    assert kw['deck_material'] == 'composite' and kw['deck_cover'] == 'awning'
    assert kw['deck_cover_roofing'] == 'shingles'


def test_menu_drives_drawing_settings_and_classic_is_view_only():
    from tests.test_cq_3d_phase1 import _dlg, _wall_win
    w, wall = _wall_win()
    d = _dlg(w)
    d._view._faces = list(d._view._faces or []) + [{'m': 'deck', 'v': [(0, 0, 0)] * 3}]
    m = d._build_menu(None, None)
    titles = [a.text() for a in m.actions()]
    assert 'Deck material' in titles and 'Deck cover (awning / pergola)' in titles
    keep = list(m.actions())
    cov_act = [a for a in keep if a.text() == 'Deck cover (awning / pergola)'][0]
    cov = cov_act.menu()
    calls = []
    w._set_deck_opts = lambda **k: calls.append(k)
    cacts = list(cov.actions())
    [a for a in cacts if a.text() == 'Pergola (open slats)'][0].trigger()
    [a for a in cacts if a.text() == 'Awning, clear polycarbonate'][0].trigger()
    assert calls == [{'cover': 'pergola'}, {'cover': 'awning', 'cover_roofing': 'polycarbonate'}]
    mat_act = [a for a in keep if a.text() == 'Deck material'][0]
    mat = mat_act.menu()
    macts = list(mat.actions())
    comp_act = [a for a in macts if a.text() == 'Composite, grooved'][0]
    comp = comp_act.menu()
    kacts = list(comp.actions())
    [a for a in kacts if a.text() == 'Walnut'][0].trigger()
    assert calls[-1] == {'material': 'composite', 'comp_style': 'grooved', 'comp_color': 'Walnut'}
    assert d._view._deck_look == ('compg', dict(v3.DECK_COMPOSITE_COLORS)['Walnut'])
    d.renderer_kind = 'classic'
    assert d._menu_deck_cover(m) is None                    # Classic: view only
    n = len(calls)
    d._deck_pick('pt', '#8f8556')
    assert len(calls) == n and d._view._deck_look == ('pt', '#8f8556')


def test_awning_pitch_fits_under_the_eave():
    p = deck_cover.plan(240, 144, {'style': 'awning', 'pitch': 3.0}, 96.0)
    assert p['z_ledger'] <= 92.0 + 1e-6 and p['z_beam'] >= deck_cover.MIN_BEAM_TOP_IN - 1.0
    assert p['fitted'] and 'pitch cut' in deck_cover.lines(p)[0][3]
    q = deck_cover.plan(240, 96, {'style': 'awning', 'pitch': 2.0}, 120.0)
    assert not q['fitted'] and q['pitch'] == 2.0
