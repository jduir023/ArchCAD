"""Properties-panel widget for a door's exterior access: stairs, porch, deck and awning.

``DoorAccessPanel`` shows Add / Remove buttons for each item and, for what is added, every
option (dimensions, elevation, offset along the wall, distance from the wall, materials,
joists, beam, footings, rails, stairs, porch roof, awning) with live IRC warnings.
It edits the saved per-door keys (``door_access3d.ACCESS_DEFAULTS``) and never touches the
scene itself: the main window turns ``changed`` / ``action`` into undoable commands.
"""
from __future__ import annotations

import qt_compat  # noqa: F401
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
                               QLabel, QPushButton, QVBoxLayout, QWidget)

import door_access3d as da

# group names: which block of options a field belongs to
#   plat = any platform / landing, deck = deck or porch only, stairs, rail, proof = porch roof, awn
_C = 'combo'
_S = 'spin'
_K = 'check'

MAT_OPTS = (('Treated pine', 'wood'), ('Cedar', 'cedar'), ('Composite', 'composite'), ('PVC', 'pvc'),
            ('Concrete (poured)', 'concrete'), ('Precast concrete', 'precast'))
COLOR_OPTS = tuple((k.capitalize(), k) for k in da.COMP_COLORS)
DIR_OPTS = (('Straight out', 'out'), ('To the left', 'left'), ('To the right', 'right'),
            ('No stairs', 'none'))
SIDE_OPTS = (('Both sides', 'both'), ('Left', 'left'), ('Right', 'right'), ('None', 'none'))
BAL_OPTS = (('2x2 wood', 'wood'), ('Composite', 'composite'), ('Square metal', 'metal_sq'),
            ('Round metal', 'metal_round'), ('Cable', 'cable'))
RAILM_OPTS = (('Wood', 'wood'), ('Composite', 'composite'), ('Metal', 'metal'))
CAP_OPTS = (('Dark pyramid', 'pyramid'), ('Flat', 'flat'), ('None', 'none'))
JOIST_OPTS = (('Auto', ''), ('2x6', '2x6'), ('2x8', '2x8'), ('2x10', '2x10'), ('2x12', '2x12'))
SP_OPTS = (('Auto (16)', 0.0), ('12 in', 12.0), ('16 in', 16.0), ('24 in', 24.0))
BEAM_OPTS = (('Auto', ''), ('2x8 doubled', '2x8x2'), ('2x10 doubled', '2x10x2'),
             ('2x10 tripled', '2x10x3'), ('2x12 doubled', '2x12x2'), ('2x12 tripled', '2x12x3'))
FOOT_OPTS = (('Concrete footing (sonotube)', 'sonotube'), ('Precast pier block', 'pier'),
             ('Helical pile', 'helical'))
BOARD_OPTS = (('Along the wall', 'parallel'), ('Out from the wall', 'perp'))
ROOF_OPTS = (('None', 'none'), ('Gable', 'gable'), ('Lean-to', 'lean_to'))
POST_OPTS = (('6x6', 6), ('4x4', 4))
CEIL_OPTS = (('None', 'none'), ('Beadboard', 'beadboard'))
AWN_STYLE_OPTS = (('Gable', 'gable'), ('Lean-to', 'lean_to'))
SUP_OPTS = (('Knee braces', 'knee'), ('Posts', 'posts'), ('Steel brackets', 'brackets'),
            ('None', 'none'))
AWR_OPTS = (('Match house', 'house'), ('Metal', 'metal'))

# (group, key, label, kind, options-or-(lo, hi, decimals, suffix, special), tooltip)
FIELDS = (
    ('plat', 'access_mat', 'Material', _C, MAT_OPTS, ''),
    ('plat', 'access_color', 'Colour', _C, COLOR_OPTS, 'Composite and PVC boards'),
    ('plat', 'access_w', 'Width', _S, (0, 480, 0, '"', 'Auto'), 'Along the wall'),
    ('plat', 'access_d', 'Depth', _S, (0, 240, 0, '"', 'Auto'), 'Out from the wall (landing run)'),
    ('plat', 'access_h', 'Elevation', _S, (0, 120, 1, '"', 'From threshold'),
     'Top surface height above grade; stairs, guards and footings follow'),
    ('plat', 'access_off', 'Offset along wall', _S, (-240, 240, 0, '"', None),
     'Slide the platform right (+) or left (-) of the door centre, as seen from outside facing the house'),
    ('plat', 'access_gap', 'Distance from wall', _S, (0, 12, 1, '"', None), 'Gap between wall and decking'),
    ('plat', 'lattice', 'Lattice skirting', _K, None, 'Under a raised wood platform'),
    ('deck', 'joist_size', 'Joists', _C, JOIST_OPTS, ''),
    ('deck', 'joist_sp', 'Joist spacing', _C, SP_OPTS, ''),
    ('deck', 'beam', 'Beam', _C, BEAM_OPTS, 'Auto adds a doubled 2x10 beam past 8 ft deep'),
    ('deck', 'footing', 'Footings', _C, FOOT_OPTS, ''),
    ('deck', 'boards', 'Board direction', _C, BOARD_OPTS, ''),
    ('deck', 'picture', 'Picture-frame border', _K, None, ''),
    ('stairs', 'stair_dir', 'Stairs run', _C, DIR_OPTS, 'Direction the flight leaves the platform, as seen from outside facing the house (same as the 3D view)'),
    ('stairs', 'stair_n', 'Risers', _S, (0, 30, 0, '', 'Auto'), 'Auto = fewest that stay under 7-3/4 in'),
    ('stairs', 'stair_tread', 'Tread depth', _S, (0, 16, 2, '"', 'Auto (10.5)'), '10 in minimum'),
    ('stairs', 'stair_w', 'Stair width', _S, (0, 96, 0, '"', 'Auto (43)'), '36 in minimum'),
    ('stairs', 'stair_stringers', 'Stringers', _S, (0, 8, 0, '', 'Auto'), 'Auto = 16 in o.c. (12 in under composite)'),
    ('stairs', 'stair_open', 'Open risers', _K, None, ''),
    ('stairs', 'stair_skirt', 'Skirt boards', _K, None, ''),
    ('rail', 'rail_side', 'Handrail side', _C, SIDE_OPTS, 'Guards go on both sides above 30 in'),
    ('rail', 'rail_mat', 'Rail material', _C, RAILM_OPTS, ''),
    ('rail', 'rail_bal', 'Balusters', _C, BAL_OPTS, ''),
    ('rail', 'rail_cap', 'Post caps', _C, CAP_OPTS, ''),
    ('proof', 'access_roof', 'Porch roof', _C, ROOF_OPTS, ''),
    ('proof', 'roof_pitch', 'Roof pitch', _S, (0, 14, 1, '/12', 'Default'), ''),
    ('proof', 'roof_post', 'Roof posts', _C, POST_OPTS, ''),
    ('proof', 'roof_ceiling', 'Ceiling', _C, CEIL_OPTS, ''),
    ('proof', 'roof_h', 'Roof height', _S, (0, 144, 0, '"', 'Default (83)'), 'Floor to the underside of the front beam'),
    ('awn', 'awning', 'Awning style', _C, AWN_STYLE_OPTS, ''),
    ('awn', 'awning_pitch', 'Pitch', _S, (0, 14, 1, '/12', 'Default'), ''),
    ('awn', 'awning_depth', 'Depth (projection)', _S, (0, 96, 0, '"', 'Default (42)'), ''),
    ('awn', 'awning_over', 'Overhang each side', _S, (0, 48, 0, '"', None), 'Past the door frame, each side'),
    ('awn', 'awning_h', 'Mount height above door', _S, (0, 48, 0, '"', 'Default'), 'Roof edge at the wall over the door head'),
    ('awn', 'awning_support', 'Supports', _C, SUP_OPTS, ''),
    ('awn', 'awning_roofing', 'Roofing', _C, AWR_OPTS, ''),
)
_GROUPS = (('plat', 'Platform / landing'), ('deck', 'Deck / porch frame'), ('stairs', 'Stairs'),
           ('rail', 'Railing'), ('proof', 'Porch roof'), ('awn', 'Awning'))

_KIND_KEYS = [k for g, k, *_ in FIELDS if g != 'awn'] + ['access']
_AWN_KEYS = [k for g, k, *_ in FIELDS if g == 'awn']


def reset_keys(keys):
    """Default values for ``keys``."""
    return {k: da.ACCESS_DEFAULTS[k] for k in keys}


def kind_keys():
    return list(_KIND_KEYS)


def awning_keys():
    return list(_AWN_KEYS)


class DoorAccessPanel(QWidget):
    """Add / Remove buttons, every option and the live code warnings."""
    changed = Signal()          # an option was edited
    action = Signal(str)        # 'add_stairs', 'remove_stairs', 'add_porch', ... 'remove_awning'

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loading = False
        self._awn_on = False
        self.warnings = []
        self._widgets: dict[str, QWidget] = {}
        self._rows: dict[str, tuple] = {}
        self._group_widgets: dict[str, list] = {g: [] for g, _t in _GROUPS}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        self._btns: dict[str, QPushButton] = {}
        for item, label in (('stairs', 'stairs'), ('porch', 'porch'), ('deck', 'deck'), ('awning', 'awning')):
            row = QHBoxLayout()
            row.setSpacing(4)
            add = QPushButton(f'Add {label}')
            rem = QPushButton('Remove')
            add.setObjectName(f'door_acc_add_{item}')
            rem.setObjectName(f'door_acc_remove_{item}')
            add.setToolTip(f'Add exterior {label} to this door (drawn in the plan, 3D and the estimate)')
            rem.setToolTip(f'Remove the {label}')
            add.clicked.connect(lambda _c=False, it=item: self.action.emit(f'add_{it}'))
            rem.clicked.connect(lambda _c=False, it=item: self.action.emit(f'remove_{it}'))
            row.addWidget(add, 1)
            row.addWidget(rem, 1)
            lay.addLayout(row)
            self._btns[f'add_{item}'] = add
            self._btns[f'remove_{item}'] = rem
        self._info = QLabel('')
        self._info.setWordWrap(True)
        lay.addWidget(self._info)
        for gkey, title in _GROUPS:
            head = QLabel(f'<b>{title}</b>')
            lay.addWidget(head)
            form = QFormLayout()
            form.setSpacing(3)
            form.setContentsMargins(0, 0, 0, 0)
            lay.addLayout(form)
            self._group_widgets[gkey] = [head]
            for g, key, label, kind, opts, tip in FIELDS:
                if g != gkey:
                    continue
                w = self._make(kind, opts, tip)
                lbl = QLabel(label + ':')
                form.addRow(lbl, w)
                self._widgets[key] = w
                self._rows[key] = (lbl, w)
                self._group_widgets[gkey].extend([lbl, w])
        self._warn = QLabel('')
        self._warn.setWordWrap(True)
        self._warn.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self._warn)

    # ── construction ──────────────────────────────────────────────────────────
    def _make(self, kind, opts, tip):
        if kind == _C:
            w = QComboBox()
            for lab, val in opts:
                w.addItem(lab, val)
            w.currentIndexChanged.connect(self._edited)
        elif kind == _S:
            lo, hi, dec, suf, special = opts
            w = QDoubleSpinBox()
            w.setRange(lo, hi)
            w.setDecimals(dec)
            if suf:
                w.setSuffix(suf)
            w.setSingleStep(1.0 if dec <= 1 else 0.25)
            if special:
                w.setSpecialValueText(special)
            w.editingFinished.connect(self._edited)
            w.valueChanged.connect(lambda _v, ww=w: None)
        else:
            w = QCheckBox()
            w.toggled.connect(self._edited)
        w.setMinimumWidth(110)
        if tip:
            w.setToolTip(tip)
        return w

    # ── data ──────────────────────────────────────────────────────────────────
    def _edited(self, *_):
        if not self._loading:
            self.changed.emit()

    def values(self) -> dict:
        out = {}
        for g, key, _l, kind, opts, _t in FIELDS:
            w = self._widgets[key]
            dv = da.ACCESS_DEFAULTS[key]
            if key == 'awning' and not self._awn_on:
                out[key] = 'none'
                continue
            if kind == _C:
                v = w.currentData()
                out[key] = type(dv)(v) if not isinstance(dv, str) else str(v)
            elif kind == _S:
                v = float(w.value())
                out[key] = int(round(v)) if isinstance(dv, int) else v
            else:
                out[key] = 1 if w.isChecked() else 0
        return out

    def load(self, access: dict, door_w: float, thr_above: float, out_swing: bool = False) -> None:
        """Show ``access`` (the door's stored keys)."""
        self._loading = True
        try:
            a = dict(da.ACCESS_DEFAULTS)
            a.update(access or {})
            for g, key, _l, kind, opts, _t in FIELDS:
                w = self._widgets[key]
                v = a.get(key, da.ACCESS_DEFAULTS[key])
                if kind == _C:
                    i = w.findData(v)
                    if i < 0 and isinstance(v, float):
                        i = w.findData(float(v))
                    w.setCurrentIndex(max(0, i))
                elif kind == _S:
                    w.setValue(float(v))
                else:
                    w.setChecked(bool(int(v)))
            cfg = da.normalize(a)
            # Barndo walk bug 10: show the balusters the takeoff and 3D use (composite
            # under a composite rail), not the stored '2x2 wood' default.
            bw = self._widgets['rail_bal']
            if bw.currentData() != cfg['bal']:
                i = bw.findData(cfg['bal'])
                if i >= 0:
                    bw.setCurrentIndex(i)
            self._awn_on = cfg['awning'] != 'none'
            L = da.layout(cfg, float(door_w), 3.0, float(thr_above), out_swing)
            kind = cfg['kind']
            has_kind = kind != 'none'
            is_dp = kind in ('deck', 'porch')
            wood = cfg['mat'] in ('wood', 'cedar', 'composite', 'pvc')
            has_awn = cfg['awning'] != 'none'
            vis = {'plat': has_kind, 'deck': is_dp and wood, 'stairs': has_kind,
                   'rail': has_kind, 'proof': kind == 'porch', 'awn': has_awn}
            for gkey, ws in self._group_widgets.items():
                for w in ws:
                    w.setVisible(vis[gkey])
            for key in ('access_color',):
                lbl, w = self._rows[key]
                show = has_kind and cfg['mat'] in ('composite', 'pvc')
                lbl.setVisible(show)
                w.setVisible(show)
            for key in ('lattice',):
                lbl, w = self._rows[key]
                show = has_kind and wood
                lbl.setVisible(show)
                w.setVisible(show)
            for key in ('stair_open', 'stair_skirt', 'stair_stringers'):
                lbl, w = self._rows[key]
                show = has_kind and wood
                lbl.setVisible(show)
                w.setVisible(show)
            have = {'stairs': kind == 'stairs', 'porch': kind == 'porch', 'deck': kind == 'deck',
                    'awning': has_awn}
            for it, on in have.items():
                self._btns[f'remove_{it}'].setEnabled(on)
                self._btns[f'add_{it}'].setEnabled(not on)
            lines = []
            if has_kind:
                if L['n']:
                    lines.append(f"Top surface {L['h']:.1f} in above grade; {L['n']} risers at "
                                 f"{L['h'] / L['n']:.2f} in, treads {L['run']:.1f} in, {L['sw']:.0f} in wide.")
                else:
                    lines.append(f"Top surface {L['h']:.1f} in above grade; no stairs.")
                lines.append(f"{L['W']:.0f} x {L['D']:.0f} in {kind}.")
            if L.get('aw'):
                aw = L['aw']
                lines.append(f"Awning {aw['w']:.0f} in wide x {aw['depth']:.0f} in out, "
                             f"{aw['pitch']:g}/12 {aw['style'].replace('_', '-')}.")
            if not lines:
                lines.append('No exterior access. Add stairs, a porch, a deck or an awning.')
            self._info.setText('<br>'.join(lines))
            w = da.validate(cfg, L) if (has_kind or has_awn) else []
            html = []
            for lvl, txt in w:
                col = '#d9822b' if lvl == 'warn' else '#7a8a99'
                html.append(f'<span style="color:{col}">{"&#9888; " if lvl == "warn" else "&#8226; "}{txt}</span>')
            self._warn.setText('<br>'.join(html))
            self.warnings = w
        finally:
            self._loading = False
