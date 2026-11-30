"""Build the 30x40 garage into DennCad and run the material take-off.

Run headless (prints take-off + saves .acad):   python _garage_build.py
Launch the app showing the built garage:         pythonw _garage_build.py --gui
"""
import os, sys
if '--gui' in sys.argv:
    os.environ['QT_QPA_PLATFORM'] = 'windows'        # force real window even if env set to offscreen
else:
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication
import mainwindow
from items import RoomItem, WallItem, DoorItem, WindowItem
from estimator import MaterialEstimator

IN = 12  # inches per foot
W_FT, L_FT = 30, 40
W, L = W_FT * IN, L_FT * IN        # 360 x 480 inches


def add(scene, item, x=None, y=None, rot=None, layer=0):
    if x is not None:
        item.setPos(x, y)
    if rot:
        item.setRotation(rot)
    item._layer_idx = layer
    scene.addItem(item)
    return item


def build_scene(c):
    c.new_project()
    s = c.scene()
    # Floor area (drives slab / roof / area take-off) + visual
    add(s, RoomItem(W, L), 0, 0)
    # 4 exterior walls (perimeter -> framing + siding)
    add(s, WallItem(0, 0, W, 0, 'exterior'))
    add(s, WallItem(W, 0, W, L, 'exterior'))
    add(s, WallItem(W, L, 0, L, 'exterior'))
    add(s, WallItem(0, L, 0, 0, 'exterior'))
    # 3 overhead garage doors on the front (bottom) 30' wall
    add(s, DoorItem(9 * IN, 7 * IN), 24,  L - 40)   # 9x7  (9'w x 7'h)
    add(s, DoorItem(7 * IN, 9 * IN), 150, L - 40)   # 7x9  (7'w x 9'h)
    add(s, DoorItem(7 * IN, 9 * IN), 252, L - 40)   # 7x9  (7'w x 9'h)
    # 1 36" man door on the left wall
    add(s, DoorItem(36, 80), 6, 210, rot=90)
    # 8 windows (3'x4') around the shell
    for wx in (48, 168, 288):                       # top wall (3)
        add(s, WindowItem(36, 0, 48), wx, 0)
    for wy in (60, 180, 300):                        # right wall (3)
        add(s, WindowItem(0, 36, 48), W, wy)
    for wy in (60, 360):                             # left wall (2)
        add(s, WindowItem(0, 36, 48), 0, wy)


def configure_estimator(app_win):
    e = app_win
    e._est_bldg_type.setCurrentText('Garage - Detached')   # slab + roof/roofing/siding ON
    e._est_stud_sz.setCurrentText('2x4')                   # 2x4 construction
    e._est_pitch.setCurrentText('4/12')                    # 4/12 pitch
    e._est_roof_system.setCurrentText('Trusses')           # engineered trusses
    e._est_truss_type.setCurrentText('Fink (common)')
    e._est_truss_sp.setCurrentText('24" o.c.')
    e._est_siding_type.setCurrentText('Hardie / fiber cement')
    e._est_roofing_type.setCurrentText('Shingles')         # roof not specified -> shingles
    e._est_ceil_ht.setValue(10.0)                          # 10' walls for the 9'-tall doors
    e._est_foundation.setCurrentText('Concrete Pad (Slab)')
    e._est_door_count.setValue(4)                          # fallback only (doors are drawn)
    e._est_win_count.setValue(8)
    # Shell only: turn off interior finishes (user specified exterior/structure only)
    for chk in (e._est_chk_drywall, e._est_chk_insulation, e._est_chk_flooring,
                e._est_chk_electrical, e._est_chk_plumbing, e._est_chk_hvac,
                e._est_chk_trim):
        chk.setChecked(False)
    # Keep shell trades on
    for chk in (e._est_chk_walls, e._est_chk_roof, e._est_chk_roofing,
                e._est_chk_siding, e._est_chk_concrete, e._est_chk_hardware,
                e._est_chk_doors_windows):
        chk.setChecked(True)
    # Sync the dock's section list to the drawn 30x40 footprint
    try:
        e._est_detect_sections()
    except Exception:
        pass


def collect_dicts(c):
    out = []
    for it in c.scene().items():
        if hasattr(it, 'to_dict'):
            d = it.to_dict()
            d['layer_idx'] = getattr(it, '_layer_idx', 0)
            out.append(d)
    return out


def format_report(report):
    lines = []
    cats = report.categories() if hasattr(report, 'categories') else \
        sorted({ln.category for ln in report.lines})
    grand = 0
    for cat in cats:
        rows = [ln for ln in report.lines if ln.category == cat]
        if not rows:
            continue
        lines.append('')
        lines.append('  ' + cat.upper())
        lines.append('  ' + '-' * 58)
        for ln in rows:
            qty = ln.qty
            qs = f'{qty:,.0f}' if float(qty).is_integer() else f'{qty:,.1f}'
            note = f'   ({ln.notes})' if ln.notes else ''
            lines.append(f'    {qs:>7} {ln.unit:<8} {ln.description}{note}')
            grand += 1
    lines.append('')
    lines.append(f'  TOTAL LINE ITEMS: {grand}')
    return '\n'.join(lines)


def main():
    gui = '--gui' in sys.argv
    app = QApplication(sys.argv)
    win = mainwindow.MainWindow()
    win.resize(1500, 950)
    c = win._canvas
    build_scene(c)
    configure_estimator(win)
    app.processEvents()

    # Populate the on-screen estimator panel
    try:
        win._act_calculate_materials()
    except Exception as exc:
        print('calc panel error:', exc)

    # Run the estimator directly for a printable take-off
    settings = win._build_est_settings()
    report = MaterialEstimator().run(collect_dicts(c), settings)

    # Save the project
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'Garage_30x40.acad')
    c.project_path = out
    c.save_project()

    txt = format_report(report)
    header = ('=' * 62 + '\n'
              '  GARAGE 30\' x 40\'  —  MATERIAL TAKE-OFF\n'
              '  2x4 walls @ 10\' | 4/12 pitch | Hardie siding | slab\n'
              '  Openings: 1x (9x7) + 2x (7x9) OH doors, 1x 36" man door, 8 windows\n'
              + '=' * 62)
    print(header)
    print(txt)
    print('\n  Saved project: ' + out)

    if gui:
        win.show()
        sys.exit(app.exec())


if __name__ == '__main__':
    main()
