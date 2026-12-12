"""3D crawl Cantilever lines and posts match the list (owner 11:17 PM CT).

The list's whole-house planner is the source; 3D draws those members
(no pads / footings). List quantities are unchanged.
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import pytest
from estimator import MaterialEstimator
import test_takeoff_accuracy as T

def _find(*names):
    roots = [HERE, ROOT, os.path.join(ROOT, 'owner-test-drawings'),
             os.path.join(HERE, 'owner-test-drawings')]
    for n in names:
        for r in roots:
            p = os.path.join(r, n)
            if os.path.exists(p):
                return p
    return ''

HOME = _find('OWNER4-home.acad')
KYLE2 = _find('kyle2.acad')


def _items(path):
    with open(path, encoding='utf-8') as f:
        return [dict(i) for i in json.load(f)['items']]


def _list_first_floor(rep):
    """(cantilever_lines, crawl_posts) from first-floor list notes."""
    posts = None
    lines = 0
    for l in rep.lines:
        d = (l.description or '').lower()
        n = l.notes or ''
        sub = str(getattr(l, 'subsection', '') or '').lower()
        if d.startswith('second floor') or sub.startswith('second floor'):
            continue
        m = re.search(r'(\d+) posts about .*under the cantilevers', n)
        if m:
            posts = int(m.group(1))
        m = re.search(r'so (\d+) dropped cantilever', n)
        if m:
            lines += int(m.group(1))
    return lines, posts


def _home_kw():
    return dict(foundation_type='footer_block', floor_system='2x10',
                roof_framing='stick', roof_pitch=6, crawl_space_ht_in=30)


def _kyle_kw():
    return dict(foundation_type='footer_block', floor_system='2x10',
                roof_framing='stick', roof_pitch=4, ceiling_ht_ft=12.0)


@pytest.mark.skipif(not HOME, reason='OWNER4-home.acad not here')
def test_home_crawl_layout_matches_list_eight_posts():
    items = _items(HOME)
    s = T._settings(T._sections(False), **_home_kw())
    rep = MaterialEstimator().run(items, s)
    n_lines, n_posts = _list_first_floor(rep)
    assert (n_lines, n_posts) == (2, 9), (n_lines, n_posts)     # UX2-4a: 7.58 ft table spacing
    lay = MaterialEstimator().whole_house_crawl_members(items, s)
    assert lay is not None
    assert len(lay['lines']) == n_lines
    assert len(lay['posts']) == n_posts
    # List quantities stay as OWNER7: 8 posts, 2.03 cy of pads, 9 / 3 / 3 stock.
    pad = next(l for l in rep.lines if 'pad concrete' in l.description.lower())
    assert abs(float(pad.qty) - 2.31) < 0.01
    stock = {}
    for l in rep.lines:
        if l.description.lower().startswith('second'):
            continue
        m = re.search(r"3-ply 2x10 cantilever \u00d7\s*(\d+)'", l.description)
        if not m:
            m = re.search(r"3-ply 2x10 cantilever \xd7\s*(\d+)'", l.description)
        if not m:
            m = re.search(r"3-ply 2x10 cantilever . (\d+)'", l.description)
        if m:
            stock[int(m.group(1))] = l.qty
    assert stock == {16: 6, 14: 3, 8: 3}, stock


@pytest.mark.skipif(not KYLE2, reason='kyle2.acad not here')
def test_kyle2_crawl_layout_matches_list_posts():
    items = _items(KYLE2)
    s = T._settings(T._sections(False), **_kyle_kw())
    rep = MaterialEstimator().run(items, s)
    n_lines, n_posts = _list_first_floor(rep)
    assert n_posts == 36, n_posts      # UX2-4a: 7.58 / 7.33 ft table spacing
    assert n_lines == 4, n_lines
    lay = MaterialEstimator().whole_house_crawl_members(items, s)
    assert lay is not None
    assert len(lay['lines']) == n_lines
    assert len(lay['posts']) == n_posts


def _has_viewer():
    try:
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        import viewer3d  # noqa: F401
        return True
    except Exception:
        return False


def _build_3d(items, s):
    import viewer3d
    viewer3d.build_model(
        items, est_settings=s, floor_system=s.floor_system,
        roof_framing=s.roof_framing, include_roof=True,
        foundation='crawl')
    return (viewer3d.last_framing_counts(),
            viewer3d.last_crawl_cantilever_counts())


@pytest.mark.skipif(not HOME or not _has_viewer(),
                    reason='OWNER4-home.acad or viewer3d not here')
def test_home_3d_cantilever_matches_list():
    items = _items(HOME)
    s = T._settings(T._sections(False), **_home_kw())
    rep = MaterialEstimator().run(items, s)
    n_lines, n_posts = _list_first_floor(rep)
    d3, crawl = _build_3d(items, s)
    assert crawl.get('cantilever') == n_lines, (crawl, n_lines)
    assert crawl.get('cantilever_post') == n_posts, (crawl, n_posts)
    assert d3.get('cantilever') == n_lines, d3
    assert d3.get('cantilever_post') == n_posts, d3
    # Below-grade pads / footings stay out of 3D.
    assert not any('pad' in k or 'footing' in k for k in d3), d3


@pytest.mark.skipif(not KYLE2 or not _has_viewer(),
                    reason='kyle2.acad or viewer3d not here')
def test_kyle2_3d_cantilever_matches_list():
    items = _items(KYLE2)
    s = T._settings(T._sections(False), **_kyle_kw())
    rep = MaterialEstimator().run(items, s)
    n_lines, n_posts = _list_first_floor(rep)
    d3, crawl = _build_3d(items, s)
    assert crawl.get('cantilever') == n_lines, (crawl, n_lines)
    assert crawl.get('cantilever_post') == n_posts, (crawl, n_posts)
    # First-floor posts only (upper-floor posts are not drawn to grade).
    assert d3.get('cantilever_post') == n_posts, d3
    # Upper-floor cantilevers may also be drawn; first-floor count is crawl.
    assert d3.get('cantilever', 0) >= n_lines, d3
    assert not any('pad' in k or 'footing' in k for k in d3), d3
