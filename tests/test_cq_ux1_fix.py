"""UX1-fix (owner 2026-12-13): door style save + overhead inference, R602.7(2) W_eq and the
floors-above check after a tightened-spacing ERROR, and old-format roofs on 2-story drawings."""
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))


def _walls(wall_type='exterior_6'):
    return [
        {'type': 'wall', 'id': 'e1', 'x1': 0, 'y1': 0, 'x2': 480, 'y2': 0, 'wall_type': 'exterior_6'},
        {'type': 'wall', 'id': 'e2', 'x1': 480, 'y1': 0, 'x2': 480, 'y2': 360, 'wall_type': 'exterior_6'},
        {'type': 'wall', 'id': 'e3', 'x1': 480, 'y1': 360, 'x2': 0, 'y2': 360, 'wall_type': 'exterior_6'},
        {'type': 'wall', 'id': 'e4', 'x1': 0, 'y1': 360, 'x2': 0, 'y2': 0, 'wall_type': 'exterior_6'},
        {'type': 'wall', 'id': 'i1', 'x1': 240, 'y1': 0, 'x2': 240, 'y2': 360, 'wall_type': 'interior'},
    ]


# -- door inference --------------------------------------------------------------------------------

@pytest.mark.parametrize('d,bt,style', [
    ({'width': 84.0, '_host_wall_type': 'exterior_6'}, 'building', 'interior'),     # 7 ft residential: swing
    ({'width': 96.0, '_host_wall_type': 'exterior_6'}, 'building', 'overhead'),     # 8 ft residential
    ({'width': 84.0, '_host_wall_type': 'exterior_6'}, 'pole_barn', 'overhead'),    # 7 ft pole barn
    ({'width': 84.0}, 'shop', 'overhead'),                                          # unknown host = exterior
    ({'width': 96.0, '_host_wall_type': 'interior'}, 'pole_barn', 'interior'),      # interior wall: exempt
    ({'width': 120.0, '_host_wall_type': 'interior', 'label': 'garage'}, None, 'interior'),
    ({'width': 96.0, '_host_wall_type': 'interior', 'door_style': 'overhead'}, None, 'overhead'),  # explicit wins
])
def test_inferred_style_threshold_and_interior_exemption(d, bt, style):
    from door_styles import validate_door_style
    dd = dict(d)
    if bt:
        dd['_building_type'] = bt
    assert validate_door_style(dd).style == style


def test_with_door_context_tags_copies_only():
    from door_styles import with_door_context
    door = {'type': 'door', 'id': 'd1', 'x': 240, 'y': 100, 'width': 96.0, 'wall_id': 'i1'}
    styled = {'type': 'door', 'id': 'd2', 'x': 0, 'y': 100, 'width': 96.0, 'wall_id': 'e4',
              'door_style': 'glass'}
    items = _walls() + [door, styled]
    out = with_door_context(items, 'pole_barn')
    d1 = [o for o in out if o.get('id') == 'd1'][0]
    assert d1['_host_wall_type'] == 'interior' and d1['_building_type'] == 'pole_barn'
    assert '_host_wall_type' not in door                      # input not changed
    assert [o for o in out if o.get('id') == 'd2'][0] is styled
    grp = with_door_context([{'type': 'group', 'children': items}], None)[0]
    assert [c for c in grp['children'] if c.get('id') == 'd1'][0]['_host_wall_type'] == 'interior'


def test_interior_wide_door_round_trip_stays_interior_with_hardware():
    from tests._offscreen import app as _make_app
    _make_app()
    from door_styles import with_door_context
    from items import DoorItem
    from estimator import MaterialEstimator as ME
    door = {'type': 'door', 'id': 'd1', 'x': 240, 'y': 100, 'width': 96.0, 'height': 80, 'wall_id': 'i1'}
    tagged = [o for o in with_door_context(_walls() + [door], 'building') if o.get('id') == 'd1'][0]
    it = DoorItem.from_dict(tagged)
    assert it.door_style == 'interior'
    saved = it.to_dict()
    assert saved['door_style'] == 'interior'                  # persisted: no re-inference on reopen
    assert not any(k.startswith('_') for k in saved)          # context keys are never saved
    again = DoorItem.from_dict(dict(saved, wall_id='i1'))
    assert again.door_style == 'interior'
    me = ME()
    assert me._door_style(saved) == 'interior'
    assert me._door_hardware(saved) and not me._door_sliding(saved)   # hinges + lever set
    # Estimator: listed as a pre-hung unit, not an overhead unit.
    from estimator import EstimatorSettings
    rep = ME().run(_walls() + [door], EstimatorSettings(building_type='building'))
    txt = ' '.join(repr(l) for l in rep.lines)
    assert '96"×80" pre-hung door unit' in txt
    assert 'overhead garage door unit' not in txt


def test_code_made_default_door_stays_unstyled_on_save():
    from tests._offscreen import app as _make_app
    _make_app()
    from items import DoorItem
    d = DoorItem(144.0, 96.0)
    assert 'door_style' not in d.to_dict()                    # downstream inference still applies
    d.set_style('interior')
    assert d.to_dict()['door_style'] == 'interior'            # an explicit choice is kept


# -- R602.7(2) W_eq ------------------------------------------------------------------------------

def test_girder_table_width_is_left_plus_right():
    from code_tables import girder_table_width_ft
    from estimator import MaterialEstimator as ME
    assert girder_table_width_ft(10.0) == 20.0
    assert girder_table_width_ft(10.0, 14.0) == 24.0
    m = ME()
    assert m._house_girder(8.0, 8.0)[2] == 16.0
    assert m._house_girder(8.0, 8.0, bay_right_ft=12.0)[2] == 20.0


# -- old-format roofs on 2-story drawings ------------------------------------------------------

def _two_story():
    return [
        {'type': 'room', 'id': 'r1', 'x': 0, 'y': 0, 'w': 480, 'h': 360, '_story': 1},
        {'type': 'room', 'id': 'r2', 'x': 0, 'y': 0, 'w': 240, 'h': 360, '_story': 2},
    ]


def test_old_roof_over_upper_walls_only_sits_on_story_2():
    from viewer3d import old_roof_storey
    roof = {'type': 'roof', 'id': 'a', 'x': -24, 'y': -24, 'w': 288, 'h': 408}
    assert old_roof_storey(roof, _two_story() + [roof], 96.0, 2) == (2, None)


def test_old_roof_over_story_1_walls_only_sits_on_story_1():
    from viewer3d import old_roof_storey
    roof = {'type': 'roof', 'id': 'b', 'x': 216, 'y': -24, 'w': 288, 'h': 408}   # eaves touch story 2
    assert old_roof_storey(roof, _two_story() + [roof], 96.0, 2) == (1, None)


def test_old_roof_over_both_takes_the_highest_plate_and_warns():
    from viewer3d import old_roof_storey, _upper_storey_default
    roof = {'type': 'roof', 'id': 'c', 'x': -24, 'y': -24, 'w': 528, 'h': 408}
    st, warn = old_roof_storey(roof, _two_story() + [roof], 96.0, 2)
    assert st == 2 and warn and 'storey 2' in warn
    assert _upper_storey_default(roof, _two_story() + [roof], 96.0, 2) == 2
