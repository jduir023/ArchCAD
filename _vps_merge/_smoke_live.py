import json, urllib.request

URL = 'http://127.0.0.1:8001/archcad/api/estimate'


def post(payload):
    req = urllib.request.Request(URL, data=json.dumps(payload).encode(),
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


deck = {'items': [], 'settings': {
    'geometry_source': 'form', 'building_type': 'deck',
    'building_sections': [{'label': 'Main', 'width_ft': 12, 'length_ft': 16}],
    'foundation_type': 'posts', 'include_substructure': True, 'include_decking': True,
    'include_concrete': True, 'include_hardware': True, 'waste_pct': 10}}
d = post(deck)
print('DECK: %d lines, csv=%d chars' % (len(d['lines']), len(d['csv'])))

truss = {'items': [], 'settings': {
    'geometry_source': 'form', 'building_type': 'building',
    'building_sections': [{'label': 'Main', 'width_ft': 24, 'length_ft': 30}],
    'foundation_type': 'slab', 'roof_pitch': 4, 'roof_framing': 'truss',
    'truss_type': 'fink', 'truss_spacing_in': 24, 'include_roof': True,
    'include_walls': True, 'include_roofing': True, 'waste_pct': 10}}
t = post(truss)
tl = [l for l in t['lines'] if 'truss' in l['description'].lower()]
print('TRUSS bldg: %d lines, %d truss lines' % (len(t['lines']), len(tl)))
for l in tl[:3]:
    print('   ', l['description'], '=', l['qty'])

perg = {'items': [], 'settings': {
    'geometry_source': 'form', 'building_type': 'pergola',
    'building_sections': [{'label': 'M', 'width_ft': 12, 'length_ft': 14}],
    'include_roof': True, 'include_concrete': True, 'waste_pct': 10}}
p = post(perg)
print('PERGOLA: %d lines, source(meta) keys=%s'
      % (len(p['lines']), list((p.get('source') or {}).keys())[:5]))
print('ALL LIVE SMOKE TESTS PASSED')
