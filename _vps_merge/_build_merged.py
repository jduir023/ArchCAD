"""Build merged_estimator.py = VPS engine + local trusses/open-structures/fill_run.
Deterministic splice via inspect.getsource so ported code is byte-exact."""
import inspect, sys

sys.path.insert(0, r'F:\Free_apps\ArchCAD')
import estimator as L

PATH = r'F:\Free_apps\ArchCAD\_vps_merge\merged_estimator.py'
src = open(PATH, encoding='utf-8').read()


def getsrc(obj):
    return inspect.getsource(obj).rstrip('\n') + '\n'


def splice(text, anchor, replacement, expect=1):
    n = text.count(anchor)
    assert n == expect, f'anchor count {n} != {expect} for: {anchor[:60]!r}'
    return text.replace(anchor, replacement, 1)


# 1) LumberSchedule.fill_run  (insert before summarize)
fill_run = getsrc(L.LumberSchedule.fill_run)
a = "    def summarize(self, raw_lengths_ft: list[float]) -> dict[int, int]:"
src = splice(src, a, fill_run + "\n" + a)

# 2) EstimatorSettings: truss + open-structure fields (before stock_lengths_ft)
fields = (
    "    roof_framing:      str    = 'stick'   # 'stick' (rafters) | 'truss'\n"
    "    truss_type:        str    = 'fink'\n"
    "    truss_spacing_in:  float  = 24.0\n"
    "    truss_chord:       str    = ''\n"
    "    os_post_size:        str   = '6x6'\n"
    "    os_post_spacing_ft:  float = 8.0\n"
    "    os_post_height_ft:   float = 8.0\n"
    "    os_beam_size:        str   = '2x10'\n"
    "    os_rafter_size:      str   = '2x8'\n"
    "    os_rafter_spacing_in: float = 16.0\n"
    "    os_slat_spacing_in:  float = 6.0\n"
    "    os_roof_type:        str   = 'open'\n"
)
a = "    stock_lengths_ft:  list[int] = field(default_factory=lambda: [8, 10, 12, 16])"
src = splice(src, a, fields + a)

# 3) _calc_roof: truss branch right after bldg dims (stick path untouched)
a = ("        bldg_l_ft = self._ft(max(ys) - min(ys))\n\n"
     "        run_ft = bldg_w_ft / 2")
truss_branch = (
    "        bldg_l_ft = self._ft(max(ys) - min(ys))\n\n"
    "        if getattr(settings, 'roof_framing', 'stick') == 'truss':\n"
    "            self._calc_trusses(report, sched, bldg_w_ft, bldg_l_ft, settings)\n"
    "            slope_len = (bldg_w_ft / 2) * math.sqrt(1 + (pitch / 12) ** 2) + ov_ft\n"
    "            roof_area = slope_len * bldg_l_ft * 2\n"
    "            sheets = math.ceil(self._waste(roof_area, waste) / 32)\n"
    "            report.add(self.CAT_ROOF, '7/16\" OSB roof sheathing (4\u00d78 sheet)',\n"
    "                       sheets, 'sheets',\n"
    "                       f'{roof_area:.0f} sqft roof area + {waste:.0f}% waste')\n"
    "            return\n\n"
    "        run_ft = bldg_w_ft / 2")
src = splice(src, a, truss_branch)

# 4) run() dispatch: open structures after pole_barn
a = ("        if btype == 'pole_barn':\n"
     "            self._calc_pole_barn(report, sched, sections, settings)\n"
     "            report.meta = geom['meta']\n"
     "            return report")
disp = a + (
    "\n\n        if btype == 'pergola':\n"
    "            self._calc_pergola(report, sched, sections, settings)\n"
    "            report.meta = geom['meta']\n"
    "            return report\n"
    "        if btype == 'carport':\n"
    "            self._calc_carport(report, sched, sections, settings)\n"
    "            report.meta = geom['meta']\n"
    "            return report\n"
    "        if btype == 'gazebo':\n"
    "            self._calc_gazebo(report, sched, sections, settings)\n"
    "            report.meta = geom['meta']\n"
    "            return report\n"
    "        if btype in ('porch', 'lean_to'):\n"
    "            self._calc_porch(report, sched, sections, settings, roofed=True)\n"
    "            report.meta = geom['meta']\n"
    "            return report")
src = splice(src, a, disp)

# 5) append the ported methods into MaterialEstimator (before the compliance
#    section banner — that's where MaterialEstimator actually ends)
methods = "\n".join(getsrc(m) for m in (
    L.MaterialEstimator._perimeter_posts,
    L.MaterialEstimator._calc_trusses,
    L.MaterialEstimator._calc_pergola,
    L.MaterialEstimator._calc_carport,
    L.MaterialEstimator._calc_gazebo,
    L.MaterialEstimator._calc_porch,
))
marker = "# Kentucky / IRC 2021 Code Compliance Engine"
assert src.count(marker) == 1, 'compliance banner anchor'
idx = src.index(marker)
line_start = src.rfind("\n", 0, idx) + 1          # start of the banner text line
banner_start = src.rfind("\n", 0, line_start - 1) + 1  # start of the ═══ line above it
src = src[:banner_start] + methods + "\n\n" + src[banner_start:]

open(PATH, 'w', encoding='utf-8').write(src)
print('merged written; total lines:', src.count('\n') + 1)
