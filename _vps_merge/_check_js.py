vps = open('vps_estimator.js', encoding='utf-8').read()
mrg = open('merged_estimator.js', encoding='utf-8').read()

print('presence checks:')
toks = ['est_roofsys', 'est_trusstype', 'est_trusssp',
        'roof_framing:', 'truss_type:', 'truss_spacing_in:',
        'value="garage"', 'value="pergola"', 'value="carport"',
        'value="gazebo"', 'value="porch"', 'value="lean_to"']
for tok in toks:
    print('  ' + ('OK  ' if tok in mrg else 'MISS') + ' ' + tok)

print('bracket balance delta (vps_net should equal merged_net):')
for o, c in [('(', ')'), ('{', '}'), ('[', ']')]:
    dv = vps.count(o) - vps.count(c)
    dm = mrg.count(o) - mrg.count(c)
    print('  %s%s: vps_net=%d merged_net=%d  %s' % (o, c, dv, dm, 'OK' if dv == dm else 'IMBALANCE'))

for name, q in [('double', '"'), ('single', "'"), ('backtick', '`')]:
    print('  quote %s: vps%%2=%d merged%%2=%d' % (name, vps.count(q) % 2, mrg.count(q) % 2))

print('lines: vps=%d merged=%d (+%d)' % (
    vps.count(chr(10)), mrg.count(chr(10)), mrg.count(chr(10)) - vps.count(chr(10))))
