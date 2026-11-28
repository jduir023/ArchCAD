"""End-to-end: mimic the web request path (JSON payload -> _settings_from_json
-> MaterialEstimator.run -> to_csv) against the merged engine."""
import importlib.util, sys
from dataclasses import fields as dcf

BASE = r'F:\Free_apps\ArchCAD\_vps_merge'
sys.path.insert(0, BASE)
spec = importlib.util.spec_from_file_location('merged_e', BASE + r'\merged_estimator.py')
M = importlib.util.module_from_spec(spec)
sys.modules['merged_e'] = M
spec.loader.exec_module(M)


def settings_from_json(data):
    s = M.EstimatorSettings()
    for f in dcf(M.EstimatorSettings):
        if f.name not in data:
            continue
        v = data[f.name]
        tn = str(getattr(f.type, '__name__', f.type))
        try:
            if tn.startswith('list'):
                setattr(s, f.name, list(v))
            elif tn == 'bool':
                setattr(s, f.name, v if isinstance(v, bool)
                        else str(v).lower() in ('1', 'true', 'yes', 'on'))
            elif tn == 'int':
                setattr(s, f.name, int(float(v)))
            elif tn == 'float':
                setattr(s, f.name, float(v))
            else:
                setattr(s, f.name, v)
        except (TypeError, ValueError):
            continue
    return s


def run(payload, items=None):
    s = settings_from_json(payload)
    rep = M.MaterialEstimator().run(items or [], s)
    if isinstance(rep, tuple):
        rep = rep[0]
    return s, rep


# 1) Truss building (form geometry)
s, rep = run({
    'geometry_source': 'form', 'building_type': 'building',
    'building_width_ft': 24, 'building_length_ft': 30,
    'building_sections': [{'label': 'Main', 'width_ft': 24, 'length_ft': 30}],
    'door_count': 2, 'window_count': 6, 'foundation_type': 'slab',
    'stud_size': '2x4', 'stud_spacing': 16, 'ceiling_ht_ft': 8, 'roof_pitch': 4,
    'roof_framing': 'truss', 'truss_type': 'fink', 'truss_spacing_in': 24,
    'include_roof': True, 'include_roofing': True, 'include_walls': True,
    'include_siding': True, 'waste_pct': 10})
tl = [l for l in rep.lines if 'truss' in l.description.lower()]
print('TRUSS bldg: roof_framing=%s truss_type=%s -> %d truss lines, csv=%d chars, meta=%s'
      % (s.roof_framing, s.truss_type, len(tl), len(rep.to_csv()), hasattr(rep, 'meta')))
for l in tl[:3]:
    print('   ', l.description, '=', l.qty)

# 2) Stick building (should have NO truss lines, ceiling joists present)
s2, rep2 = run({
    'geometry_source': 'form', 'building_type': 'building',
    'building_sections': [{'label': 'Main', 'width_ft': 24, 'length_ft': 30}],
    'foundation_type': 'slab', 'roof_pitch': 4, 'include_roof': True, 'waste_pct': 10})
tl2 = [l for l in rep2.lines if 'truss' in l.description.lower()]
cj = [l for l in rep2.lines if 'ceiling joist' in l.description.lower()]
print('STICK bldg: truss_lines=%d (expect 0), ceiling_joist_lines=%d (expect >=1)'
      % (len(tl2), len(cj)))

# 3) Pergola / porch open structures
for bt in ('pergola', 'porch'):
    s3, rep3 = run({'geometry_source': 'form', 'building_type': bt,
                    'building_sections': [{'label': 'M', 'width_ft': 12, 'length_ft': 14}],
                    'include_roof': True, 'include_concrete': True, 'waste_pct': 10})
    print('%s: type=%s -> %d lines, csv=%d chars' % (bt.upper(), s3.building_type,
          len(rep3.lines), len(rep3.to_csv())))
