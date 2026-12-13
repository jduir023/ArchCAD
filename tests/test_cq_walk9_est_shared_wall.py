"""cq-walk9 (owner pt942u item 3/5): two room-tool rooms that share an edge are
counted with ONE wall on that edge in lumber and drywall (no double wall)."""
import re

from estimator import EstimatorSettings, MaterialEstimator


def _lines(items):
    rep = MaterialEstimator().run(items, EstimatorSettings(building_type='building'))
    out = {}
    for ln in rep.lines:
        d = ln if isinstance(ln, dict) else ln.__dict__
        name = str(d.get('name') or d.get('desc') or d.get('description') or '')
        out[name] = float(d.get('qty', d.get('quantity')) or 0)
    return out


def _plate_ft(lines, kind):
    tot = 0.0
    for name, q in lines.items():
        m = re.search(r"2x4 %s plate . (\d+)'" % kind, name)
        if m:
            tot += q * int(m.group(1))
    return tot


def _drywall_sqft(lines):
    tot = 0.0
    for name, q in lines.items():
        m = re.search(r'drywall walls \((\d+)x(\d+) sheet\)', name)
        if m:
            tot += q * int(m.group(1)) * int(m.group(2))
    return tot


ONE = [{'type': 'room', 'id': 'a', 'x': 0, 'y': 0, 'w': 384, 'h': 144, 'label': 'Main'}]
TWO = [{'type': 'room', 'id': 'a', 'x': 0, 'y': 0, 'w': 240, 'h': 144, 'label': 'Living'},
       {'type': 'room', 'id': 'b', 'x': 240, 'y': 0, 'w': 144, 'h': 144, 'label': 'Bed'}]


def test_shared_room_edge_adds_one_12ft_wall_of_plates():
    a, b = _lines(ONE), _lines(TWO)
    for kind in ('bottom', 'top', 'cap'):
        extra = _plate_ft(b, kind) - _plate_ft(a, kind)
        # One 12 ft shared wall (stock rounding up to the next board length), never two.
        assert 12.0 <= extra < 24.0, (kind, extra)


def test_shared_room_edge_studs_and_drywall_are_one_wall():
    a, b = _lines(ONE), _lines(TWO)
    studs = b["2x4 stud × 8'"] - a["2x4 stud × 8'"]
    assert 0 < studs <= 20, studs           # one 12 ft wall at 16 in o.c. plus corners, not two
    extra = _drywall_sqft(b) - _drywall_sqft(a)
    # One 12 ft x 8 ft wall, both faces (192 sq ft) plus sheet rounding; two walls would be 384+.
    assert 0 < extra < 384.0, extra
