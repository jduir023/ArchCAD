"""
DennCad — Main window  (Phase 4: Ribbon + Rulers + Scale + Page Boundary)
"""

import crash_log as _crash_log  # CQ-08: logged, not silent
from PySide6.QtWidgets import (
    QMainWindow, QToolBar, QStatusBar, QDockWidget, QWidget,
    QVBoxLayout, QHBoxLayout, QLabel, QMessageBox, QToolButton,
    QButtonGroup, QComboBox, QDoubleSpinBox, QSpinBox, QDialog, QFormLayout,
    QDialogButtonBox, QTreeWidget, QTreeWidgetItem, QInputDialog,
    QStackedWidget, QFrame, QGridLayout, QPushButton, QGraphicsItem,
    QScrollArea, QAbstractScrollArea, QColorDialog, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView, QMenu, QFileDialog, QLineEdit,
    QSizePolicy, QLayout, QCheckBox, QTabWidget, QPlainTextEdit,
)
from PySide6.QtCore import (
    Qt, QSize, QPointF, QMarginsF, QSizeF, QRect, QRectF, QLineF, QTimer, QEvent,
    QObject, QSettings,
)
from PySide6.QtGui  import (
    QAction, QFont, QKeySequence, QShortcut, QColor, QCursor,
    QPdfWriter, QPageSize, QPageLayout, QPainter, QUndoCommand,
    QIcon, QPixmap, QPen,
)

from canvas import (
    CADCanvas, _MoveCmd, _PropCmd, _AddCmd, _DeleteCmd,
    choose_file_path,
    TOOL_SELECT, TOOL_PAN, TOOL_ROOM, TOOL_ROOF, TOOL_WALL, TOOL_DECK,
    TOOL_DOOR, TOOL_WINDOW, TOOL_DIMENSION,
    TOOL_POST, TOOL_JOIST, TOOL_SHAPE, TOOL_LINE, TOOL_TEXT,
    TOOL_FIXTURE,
)
from items  import WALL_TYPES, GroupItem
from rulers import HRuler, VRuler, RULER_W
from fixture_panel import FixturePanel
from estimator import (
    EstimatorSettings, MaterialEstimator, MaterialReport, CodeChecker, CodeReport,
    SIDING_CHOICES, SIDING_BY_ID,
    ROOF_FRAMING_NEW_DEFAULT, normalize_roof_framing, roof_framing_from_acad,
    STICK_ROOF_STYLE_NEW_DEFAULT, normalize_stick_roof_style,
    stick_roof_style_from_acad,
    RAFTER_OVERHANG_DEFAULT_FT, RAFTER_OVERHANG_UI_INIT_IN,
    RAFTER_OVERHANG_LEGACY_FT, RAFTER_OVERHANG_LEGACY_IN,
    rafter_overhang_from_acad, put_rafter_overhang, room_ceiling_combo_state,
    HOUSE_DEFAULT_FOUNDATION as _HOUSE_DEFAULT_FOUNDATION,
    FOUNDATION_LABELS as _EST_FOUNDATION_LABELS,
    FOUNDATION_WHEN_MISSING as _EST_FOUNDATION_WHEN_MISSING,
)
from code_tables import (
    min_floor_joist, min_deck_joist, min_footing_dia, KY_DEFAULTS,
    deck_footing_dia_in,
)
from irc2024_tables import DEFAULT_FROST_DEPTH_IN  # B3 GC 14:27: one frost default
from floorplan import (
    build_floorplan as _build_floorplan,
    build_floorplan_2story as _build_floorplan_2s,
    LAYOUTS as _FP_LAYOUTS,
    TWO_STORY as _FP_TWO_STORY,
    program_footprint as _fp_footprint,
)
from pathlib import Path
import logging
import os
import sys
import re

_log = logging.getLogger(__name__)

import project_io
from project_settings import ProjectSettings, frost_depth_saved

# Estimator-block keys this build writes itself. On save they are rebuilt from
# the widgets; any other key in the opened file's block is kept (CQ-07).
_EST_MANAGED_KEYS = frozenset((
    'concrete_supply', 'truss_source', 'wind_speed_mph', 'wind_exposure',
    'ground_snow_psf', 'prefer_2ply_beams', 'lumber_species', 'roof_framing',
    'stick_roof_style', 'rafter_overhang_ft', 'include_roof', 'foundation_label',
    'pb_band_size', 'pb_hole_dia_in',
    'pb_bags_per_hole', 'drywall_wall_in', 'drywall_ceiling_in', 'building_type',
    'building_type_label', 'ceiling_ht_ft', 'pb_col_height_ft', 'pb_roof_color',
    'pb_wall_color', 'pb_trim_color', 'pb_wainscot', 'pb_wainscot_height_ft',
    'pb_wainscot_color', 'wainscot_on', 'wainscot_height_ft', 'wainscot_material',
    'wainscot_color', 'deck_surface', 'deck_cover',
    'roof_pitch', 'floor_system', 'crawl_space_ht_in', 'plate_count', 'joist_size',
    'include_siding', 'siding_color', 'trim_color',
    'siding_pick', 'siding_3d', 'stone_accent', 'walkout', 'roof_style_3d',
    'roof_material', 'glass_gable',
))

# Hillside walk (Dec 16): building-wide picks saved with the plan (.acad estimator
# block). None = the default; keys are written only when set, so old files stay
# byte-identical. siding_3d is a 3D-only siding look over an estimator siding choice.
_PLAN_BLDG_DEFAULT = {'siding_pick': None, 'siding_3d': None, 'stone_accent': None,
                      'walkout': None, 'roof_style_3d': None, 'roof_material': None,
                      'glass_gable': None}
# Bug 5: roof style picker. Gable / Hip are the Materials stick (or truss) roof style;
# the others are saved as roof_style_3d and drive the 3D roof.
ROOF_STYLE_CHOICES = (('gable', 'Gable'), ('hip', 'Hip'), ('shed', 'Shed (low slope)'),
                      ('flat', 'Flat (low slope)'), ('gambrel', 'Gambrel'),
                      ('mansard', 'Mansard'), ('aframe', 'A-frame'))
# A-frame walk bug 5: A-frame is a 3D roof shape (the takeoff frames it as a gable).
_SHAPE_ROOF_KEYS = ('shed', 'flat', 'gambrel', 'mansard', 'aframe')
# Cape Cod walk bug 10: a building Hip pick is saved too (drawn roof pieces follow it).
_BLDG_ROOF_PICK_KEYS = _SHAPE_ROOF_KEYS + ('hip',)
STONE_ACCENTS = (('none', 'None'), ('wainscot', 'Stone wainscot'),
                 ('metal_wainscot', 'Metal wainscot'),
                 ('lower', 'Lower-level stone'), ('both', 'Wainscot + lower level'))


# Cape Cod walk bug 8: a 3D / Building siding look's own estimator siding.
_VIEWER_SIDING_PREF = {'shake': 'wood_shake'}


def _room_item_is_garage(item) -> bool:
    """A Room is a garage when its Kind is Garage or its name says garage."""
    if str(getattr(item, 'kind', '') or '').lower() == 'garage':
        return True
    return 'garage' in str(getattr(item, 'label', '') or '').lower()


def _read_plan_bldg(path):
    out = dict(_PLAN_BLDG_DEFAULT)
    try:
        import json
        with open(path, encoding='utf-8') as fh:
            est = (json.load(fh) or {}).get('estimator') or {}
    except (OSError, ValueError, TypeError, AttributeError):
        return out
    if not isinstance(est, dict):
        return out
    if est.get('siding_pick') in SIDING_BY_ID:
        out['siding_pick'] = est['siding_pick']
    sd = est.get('siding_3d')
    if isinstance(sd, dict) and sd.get('viewer'):
        out['siding_3d'] = {'viewer': str(sd['viewer']), 'over': str(sd.get('over') or '')}
    if est.get('stone_accent') == 'lower':
        out['stone_accent'] = 'lower'
    if est.get('roof_style_3d') in _BLDG_ROOF_PICK_KEYS:
        out['roof_style_3d'] = est['roof_style_3d']
    from viewer3d import ROOF_MATERIAL_IDS as _RMIDS
    if est.get('roof_material') in _RMIDS:
        out['roof_material'] = est['roof_material']
    if est.get('glass_gable') in ('front', 'both'):
        out['glass_gable'] = est['glass_gable']      # A-frame walk bug 8
    from viewer3d import WALKOUT_CHOICES
    if est.get('walkout') in {k for k, _l in WALKOUT_CHOICES} - {'auto'}:
        out['walkout'] = est['walkout']
    return out

def _valid_hex(v):
    import re as _re
    return isinstance(v, str) and bool(_re.fullmatch(r'#[0-9a-fA-F]{6}', v))


def _read_house_colors(path):
    """{'siding_color', 'trim_color'} from a .acad estimator block; a missing or
    bad key (old drawings) is None = follow the 3D colour preset."""
    out = {'siding_color': None, 'trim_color': None}
    try:
        import json
        with open(path, encoding='utf-8') as fh:
            est = (json.load(fh) or {}).get('estimator') or {}
        for k in out:
            if _valid_hex(est.get(k)):
                out[k] = est[k].lower()
    except Exception:
        pass
    return out


WIND_SPEED_MIN = 85
WIND_SPEED_MAX = 200
WIND_SPEED_DEFAULT = 115
WIND_EXPOSURES = ('B', 'C', 'D')
WIND_EXPOSURE_DEFAULT = 'B'
LUMBER_SPECIES = ('SP', 'DF-L', 'HF', 'SPF')
LUMBER_SPECIES_DEFAULT = 'SP'
WIND_TIP = 'Per 2024 IRC Figure R301.2(2) (R301.2.1); confirm with local building dept.'

GROUND_SNOW_MIN = 0
GROUND_SNOW_MAX = 300
GROUND_SNOW_DEFAULT = 30
GROUND_SNOW_TIP = (
    'Ground snow load for your area, from your building department '
    '(2024 IRC Figure R301.2(3), ASD ground snow, R301.2.3; or IBC 1608). '
    'Headers over 70 psf are sized as LVL.'
)


def parse_ground_snow(raw, default: int = GROUND_SNOW_DEFAULT):
    """(psf, warning_or_None). Missing/blank uses default with no warning."""
    if raw is None or (isinstance(raw, str) and not str(raw).strip()):
        return default, None
    try:
        n = int(round(float(raw)))
    except (TypeError, ValueError):
        return default, (
            f'Ground snow load {raw!r} is not a number; using {default} psf.')
    if n < GROUND_SNOW_MIN:
        return GROUND_SNOW_MIN, (
            f'Ground snow load {n} psf is below {GROUND_SNOW_MIN}; '
            f'using {GROUND_SNOW_MIN} psf.')
    if n > GROUND_SNOW_MAX:
        return GROUND_SNOW_MAX, (
            f'Ground snow load {n} psf is above {GROUND_SNOW_MAX}; '
            f'using {GROUND_SNOW_MAX} psf.')
    return n, None



def _as_pref_2ply(raw, default: bool = False) -> bool:
    """Truthy file/UI values become True; missing or unrecognized stay default."""
    if raw is None or (isinstance(raw, str) and not str(raw).strip()):
        return default
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in ('1', 'true', 'yes', 'on'):
        return True
    if text in ('0', 'false', 'no', 'off'):
        return False
    return default


def parse_wind_speed(raw, default: int = WIND_SPEED_DEFAULT):
    """(mph, warning_or_None). Missing/blank uses default with no warning."""
    if raw is None or (isinstance(raw, str) and not str(raw).strip()):
        return default, None
    try:
        n = int(round(float(raw)))
    except (TypeError, ValueError):
        return default, f'Wind speed {raw!r} is not a number; using {default} mph.'
    if n < WIND_SPEED_MIN:
        return WIND_SPEED_MIN, (
            f'Wind speed {n} mph is below {WIND_SPEED_MIN}; '
            f'using {WIND_SPEED_MIN} mph.')
    if n > WIND_SPEED_MAX:
        return WIND_SPEED_MAX, (
            f'Wind speed {n} mph is above {WIND_SPEED_MAX}; '
            f'using {WIND_SPEED_MAX} mph.')
    return n, None


def parse_wind_exposure(raw, default: str = WIND_EXPOSURE_DEFAULT):
    """(B/C/D, warning_or_None).

    Exact B/C/D is accepted with no warning. Any other string is mapped only
    when a single exposure letter is unambiguous (e.g. 'Exp C'). Values like
    'Coastal' are not first-letter-matched to C; they fall back to B.
    """
    if raw is None or not str(raw).strip():
        return default, None
    text = str(raw).strip()
    upper = text.upper()
    if upper in WIND_EXPOSURES:
        return upper, None
    named = re.fullmatch(r'(?:EXPOSURE|EXP\.? )\s*([BCD])', upper)
    if named:
        letter = named.group(1)
        return letter, f"Wind exposure '{text}' mapped to {letter}."
    letters = set(re.findall(r'(?<![A-Z0-9])([BCD])(?![A-Z0-9])', upper))
    if len(letters) == 1:
        letter = next(iter(letters))
        return letter, f"Wind exposure '{text}' mapped to {letter}."
    return default, f"Unknown wind exposure '{text}'; using {default}."


def parse_lumber_species(raw, default: str = LUMBER_SPECIES_DEFAULT):
    """(SP/DF-L/HF/SPF, warning_or_None). Missing/blank uses default."""
    if raw is None or not str(raw).strip():
        return default, None
    text = str(raw).strip()
    key = re.sub(r'\s*#\s*2\s*$', '', text, flags=re.I).strip().upper()
    key = re.sub(r'\s+', '', key.replace('_', '-'))
    aliases = {
        'SP': 'SP',
        'DF-L': 'DF-L', 'DFL': 'DF-L', 'DF': 'DF-L',
        'HF': 'HF',
        'SPF': 'SPF',
    }
    if key in aliases:
        return aliases[key], None
    return default, f"Unknown lumber species '{text}'; using {default}."


def lumber_species_grade(species=None) -> str:
    """Published-table grade label, e.g. 'SP #2' or 'SPF #2'."""
    key, _ = parse_lumber_species(species)
    return f'{key} #2'


def _plain_hyphens(text) -> str:
    """Display-only: turn em/en dashes and the minus sign into ASCII hyphens."""
    return (text or '').replace('\u2014', '-').replace('\u2013', '-').replace('\u2212', '-')


PB_BAND_SIZE_DEFAULT = ''
PB_HOLE_DIA_DEFAULT = 0.0
PB_HOLE_DIA_MIN = 0.0
PB_HOLE_DIA_MAX = 36.0
PB_BAGS_DEFAULT = 0.0
PB_BAGS_MIN = 0.0
PB_BAGS_MAX = 40.0
PB_BAND_SIZES = ('', '2x8', '2x10', '2x12', '2x14')


def _norm_lumber_size(raw) -> str:
    return re.sub(r'\s+', '', str(raw or '').strip().lower().replace('X', 'x'))


def parse_pb_band_size(raw, allowed=None, default: str = PB_BAND_SIZE_DEFAULT):
    """(allowed size or default, warning_or_None). Blank / per-supplier is OK."""
    allowed = list(allowed if allowed is not None else PB_BAND_SIZES)
    if raw is None or not str(raw).strip():
        return default, None
    text = str(raw).strip()
    if text.lower() in ('per supplier/pe', 'auto', 'none'):
        return default, None
    want = _norm_lumber_size(text)
    for item in allowed:
        if _norm_lumber_size(item) == want:
            return item, None
    shown = 'Per supplier/PE' if default in ('', None) else default
    return default, f"Unknown pole-barn band size '{text}'; using {shown}."


def parse_pb_hole_dia(raw, lo=PB_HOLE_DIA_MIN, hi=PB_HOLE_DIA_MAX,
                      default=PB_HOLE_DIA_DEFAULT):
    """(inches, warning_or_None). Missing/blank uses default with no warning."""
    if raw is None or (isinstance(raw, str) and not str(raw).strip()):
        return default, None
    try:
        n = float(raw)
    except (TypeError, ValueError):
        return default, (
            f"Invalid pole-barn hole diameter '{raw}'; using {default:g} in."
        )
    if n < float(lo) or n > float(hi):
        return default, (
            f"Pole-barn hole diameter {n:g} in is outside {lo:g}-{hi:g}; "
            f"using {default:g} in."
        )
    return n, None


def parse_pb_bags_per_hole(raw, lo=PB_BAGS_MIN, hi=PB_BAGS_MAX,
                           default=PB_BAGS_DEFAULT):
    """(bags, warning_or_None). Missing/blank uses default with no warning."""
    if raw is None or (isinstance(raw, str) and not str(raw).strip()):
        return default, None
    try:
        n = float(raw)
    except (TypeError, ValueError):
        return default, (
            f"Invalid pole-barn bags per hole '{raw}'; using {default:g}."
        )
    if n < float(lo) or n > float(hi):
        return default, (
            f"Pole-barn bags per hole {n:g} is outside {lo:g}-{hi:g}; "
            f"using {default:g}."
        )
    return n, None



# Drywall thickness override: 0 = Auto (the framing rule). Only 1/2" and
# 5/8" are offered in the UI; junk or a missing field is Auto.
_DRYWALL_IN_AUTO = 0.0
_DRYWALL_IN_CHOICES = (0.5, 0.625)
_DRYWALL_IN_LABELS = {0.0: 'Auto', 0.5: '1/2"', 0.625: '5/8"'}


def parse_drywall_in(raw, default: float = _DRYWALL_IN_AUTO):
    """(inches, warning_or_None). Missing/blank/0 is Auto, no warning."""
    if raw is None or (isinstance(raw, str) and not str(raw).strip()):
        return default, None
    s = str(raw).strip().lower().replace('in', '').replace('"', '').strip()
    if s in ('auto', '0', '0.0', 'rule'):
        return 0.0, None
    if s in ('1/2', '0.5', '.5', '0.50'):
        return 0.5, None
    if s in ('5/8', '0.625', '.625'):
        return 0.625, None
    try:
        n = float(s)
    except (TypeError, ValueError):
        return default, f"Invalid drywall thickness '{raw}'; using Auto."
    if abs(n) < 1e-9:
        return 0.0, None
    for choice in _DRYWALL_IN_CHOICES:
        if abs(n - choice) < 1e-6:
            return choice, None
    return default, "Drywall thickness %r is not Auto, 1/2 in, or 5/8 in; using Auto." % (raw,)



_DECK_HEIGHT_HINT = 'e.g. 4\'6" or 54"; bare number = feet'
DECK_HEIGHT_MAX_IN = 240.0
# Properties limits (inches). Typing past one is refused and the stored value comes back.
PROP_MAX_WALL_HEIGHT_IN = 360.0    # 30 ft wall
OPENING_MAX_W_IN = 240.0           # Tudor walk bug 4: widest door / window (a 20 ft overhead)
# Garage preset on Room Properties (owner walk Dec 16): 9-15 ft walls, 10 ft default.
# Shared with the starter wizard (floorplan), so the note and the preset agree.
from floorplan import GARAGE_HEIGHTS_FT, GARAGE_DEFAULT_FT, garage_note as _garage_note
PROP_MAX_PEAK_IN = 480.0           # 40 ft roof peak
PROP_MAX_OVERHANG_IN = 72.0        # 6 ft eave overhang
PROP_MAX_ELEV_IN = 600.0           # base / floor / plate
PROP_MAX_SIZE_IN = 12000.0         # 1000 ft
PROP_MAX_POS_IN = 60000.0          # 5000 ft from the origin
PROP_MAX_LINE_LENGTH_IN = 6000.0   # 500 ft wall / line
PROP_MAX_RIDGE_SPAN_FACTOR = 2.0   # ridge at most 2 spans back from the front eave
DECK_HEIGHT_RANGE_ERR = (
    'Porch height "{0}" is over 20 ft; enter feet-inches like 4\'6"'
)


def deck_height_range_err(typed) -> str:
    """Status text when a typed porch/deck height is over 20 ft."""
    raw = '' if typed is None else str(typed).strip()
    return DECK_HEIGHT_RANGE_ERR.format(raw)


def parse_deck_height_in(text):
    """Parse porch/deck walking-surface height to inches.

    A bare number is feet (4 -> 48). Returns (inches, error):
      blank        -> (None, None)  omit the key
      valid        -> (float, None)
      unparsable   -> (None, msg)
      over 20 ft   -> (None, deck_height_range_err(typed))
    A typed 0 returns (0.0, None).
    """
    import math
    if text is None:
        return None, None
    raw = str(text).strip()
    if not raw:
        return None, None
    trans = {
        '\u2018': "'", '\u2019': "'", '\u2032': "'", '\u00b4': "'",
        '\u201c': '"', '\u201d': '"', '\u2033': '"',
        '\u2013': '-', '\u2014': '-', '\u2212': '-',
    }
    s = raw
    for a, b in trans.items():
        s = s.replace(a, b)
    s = re.sub(r'\s+', ' ', s).strip().lower()
    err = (
        f'Cannot read deck height "{raw}". '
        f'Try 4\'6" or 54"; a bare number is feet.'
    )

    def _ok(inches):
        if inches is None or inches < 0 or not math.isfinite(inches):
            return None, err
        if inches > DECK_HEIGHT_MAX_IN:
            return None, deck_height_range_err(raw)
        return float(inches), None

    m = re.fullmatch(
        r'(\d+(?:\.\d+)?)\s*(?:\x27|ft|feet|foot)\s*-?\s*'
        r'(\d+(?:\.\d+)?)\s*(?:\x22|in|inch|inches)?',
        s)
    if m:
        return _ok(float(m.group(1)) * 12.0 + float(m.group(2)))
    m = re.fullmatch(r'(\d+(?:\.\d+)?)\s*(?:\x27|ft|feet|foot)', s)
    if m:
        return _ok(float(m.group(1)) * 12.0)
    m = re.fullmatch(r'(\d+(?:\.\d+)?)\s*(?:\x22|in|inch|inches)', s)
    if m:
        return _ok(float(m.group(1)))
    m = re.fullmatch(r'(\d+(?:\.\d+)?)', s)
    if m:
        return _ok(float(m.group(1)) * 12.0)
    return None, err


def about_text() -> str:
    from app_defaults import DISCLAIMER
    return (
        'DennCad\n'
        'DennTech\n\n'
        f'{DISCLAIMER}\n\n'
        'Drawings, prices, and code numbers stay on this computer. '
        'DennCad does not collect data.'
    )


# Project types shown in the estimator "Type" dropdown → estimator building_type
# key.  Ordered enclosed structures first, then open / accessory structures.
PROJECT_TYPES = [
    ('House - Single Story', 'building'),
    ('House - Two Story',    'building'),
    ('Cabin',                'building'),
    ('Tiny Home',            'building'),
    ('Workshop',             'building'),
    ('Sunroom',              'building'),
    ('Garage - Detached',    'garage'),
    ('Garage - Attached',    'garage'),
    ('Shed',                 'shed'),
    ('Barn (Pole Barn)',     'pole_barn'),
    ('Deck',                 'deck'),
    ('Covered Porch',        'porch'),
    ('Lean-To',              'lean_to'),
    ('Pergola',              'pergola'),
    ('Carport',              'carport'),
    ('Gazebo',               'gazebo'),
]
_PROJECT_TYPE_LABELS = [lbl for lbl, _ in PROJECT_TYPES]
_PROJECT_TYPE_ALIASES = {
    'House — Single Story': 'House - Single Story',
    'House — Two Story':    'House - Two Story',
    'Garage — Detached':    'Garage - Detached',
    'Garage — Attached':    'Garage - Attached',
}


def _canon_project_type(label: str) -> str:
    """Map a saved or typed project-type label to the current combo text."""
    if not label:
        return label
    if label in _PROJECT_TYPE_LABELS:
        return label
    if label in _PROJECT_TYPE_ALIASES:
        return _PROJECT_TYPE_ALIASES[label]
    plain = _plain_hyphens(label)
    if plain in _PROJECT_TYPE_LABELS:
        return plain
    return label


def _combo_set_text(combo, text: str) -> bool:
    """Select a combo item, accepting old en/em-dash and minus-sign names."""
    if combo is None or not text:
        return False
    seen = []
    for cand in (text, _plain_hyphens(text), _canon_project_type(text)):
        if not cand or cand in seen:
            continue
        seen.append(cand)
        if combo.findText(cand) >= 0:
            combo.setCurrentText(cand)
            return True
    return False



def _install_combo_text_aliases(combo) -> None:
    """Let setCurrentText accept old en/em-dash and minus-sign labels."""
    from PySide6.QtWidgets import QComboBox

    def _set(text, _combo=combo):
        if _combo.findText(text) >= 0:
            QComboBox.setCurrentText(_combo, text)
            return
        if _combo_set_text(_combo, text):
            return
        QComboBox.setCurrentText(_combo, text)

    combo.setCurrentText = _set



def _siding_profile_id(value) -> str:
    """Resolve a saved siding profile id or old Vinyl label to an id."""
    raw = '' if value is None else str(value)
    if not raw:
        return raw
    if raw in SIDING_BY_ID:
        return raw
    want = _plain_hyphens(raw)
    for choice in SIDING_CHOICES:
        if choice['id'] == raw or choice['label'] == raw or _plain_hyphens(choice['label']) == want:
            return choice['id']
    return raw


_PROJECT_TYPE_KEY   = {lbl: key for lbl, key in PROJECT_TYPES}
_PROJECT_TYPE_KEY.update({
    old: _PROJECT_TYPE_KEY[new] for old, new in _PROJECT_TYPE_ALIASES.items()
})
_TWO_STORY_LABELS   = {'House - Two Story', 'House — Two Story'}
# Building-type keys that behave like an enclosed building (walls + interior).
_ENCLOSED_KEYS   = {'building', 'garage', 'shed'}
# Keys that use the open-structure post/beam/rafter/slat settings group.
_OPEN_STRUCT_KEYS = {'pergola', 'carport', 'gazebo', 'porch', 'lean_to'}
_OS_ROOF_MAP = {'Open (slats)': 'open', 'Metal': 'metal',
                'Shingles': 'shingles', 'Polycarbonate': 'polycarbonate'}
_TRUSS_TYPE_KEY = {
    'Fink (common)': 'fink', 'King Post': 'king_post', 'Queen Post': 'queen',
    'Howe': 'howe', 'Double Fink (WW)': 'double_fink', 'Scissor (vaulted)': 'scissor',
    'Attic (room-in-attic)': 'attic', 'Mono (single-slope)': 'mono',
    'Gambrel (barn)': 'gambrel', 'Hip': 'hip',
}
_TRUSS_SPACING_CHOICES = ['16" o.c.', '24" o.c.', '32" o.c.', '36" o.c.', '48" o.c.']
_SURFACE_MODE_LABEL = {
    'walls': 'Walls',
    'rails': 'Rails',
    'rails_4': 'Rail framing, balusters 4"',
    'rails_55': 'Rail framing, balusters 5.5"',
}
_SURFACE_MODE_KEY = {label: key for key, label in _SURFACE_MODE_LABEL.items()}


def _truss_spacing_in(text: str) -> float:
    """Inches from a truss-spacing label. 48 in is 4 ft on center."""
    head = str(text).split('"')[0].strip()
    try:
        return float(head)
    except ValueError:
        return 24.0

# ═════════════════════════════════════════════════════════════════════════════
# Estimator presets — 2024 IRC code-accurate
# ═════════════════════════════════════════════════════════════════════════════
# Structural member sizes are derived from code_tables span tables so every
# preset satisfies the 2024 IRC (national model code) for its geometry.
# Each preset is a dict of EstimatorSettings-style overrides consumed by
# MainWindow._est_apply_preset().  'includes' is a short-name->bool trade map.

_KY_FROST_IN = int(KY_DEFAULTS.get('frost_depth_in', DEFAULT_FROST_DEPTH_IN))  # B3 GC 14:27


def _clip_joist(sz: str) -> str:
    """Clamp a code lookup result to a size the joist combo can display."""
    sz = sz.replace('+', '')
    return sz if sz in ('2x6', '2x8', '2x10', '2x12') else '2x12'


def _clip_ftg_dia(dia: int) -> int:
    for d in (8, 10, 12, 16):
        if dia <= d:
            return d
    return 16


def _op(width_in, height_in, qty=1):
    """One opening-schedule entry (rough-opening width/height in inches)."""
    return {'width_in': float(width_in), 'height_in': float(height_in), 'qty': int(qty)}


# GC-check-B4 B4-13: roof framing is on for new house projects; a loaded file
# without the saved field keeps the pre-B4b default (off). A saved value wins.
EST_ROOF_DEFAULT_NEW_PROJECT = True
EST_ROOF_DEFAULT_OLD_FILE = False
# cq-fix-integ: Roofing materials / roof extras on an old file without a saved
# includes value (0671be9 default; B2's house rule is for new projects only).
EST_ROOFING_DEFAULT_OLD_FILE = False
# Owner ruling 2026-12-06 12:53 CT (option a): "Apply the new fixes, like roof
# framing on houses, when old drawings open." True = B2's house roof rule
# (roof framing + Roofing on, extras off, siding on) also runs when a file
# opens; deck files keep their saved type and get the deck rule (roof off).
# False = the 11:44 ruling (b): old files open with the 0671be9 roof boxes.
EST_B2_ROOF_RULE_ON_OPEN = True


def _est_type_roof_default(key: str) -> bool:
    """Roof-framing box a file of this type opens with when it has no saved
    include_roof (the type rule; option a). Save writes include_roof only
    when the box differs from this, so an unchanged re-save adds no bytes."""
    if not EST_B2_ROOF_RULE_ON_OPEN:
        return EST_ROOF_DEFAULT_OLD_FILE
    if key in ('building', 'garage', 'shed'):
        return True
    if key == 'deck':
        return False
    return EST_ROOF_DEFAULT_OLD_FILE


def _est_push_keep_tags(owner, cmd):
    """Push an estimator-page sheet edit without clearing preset tags (CP-UI-001).
    Module-level so tests that call MainWindow methods on a stand-in work."""
    stack = owner._canvas._undo_stack
    keep = getattr(stack, 'keeping_preset_tags', None)
    if keep is None:
        stack.push(cmd)
        return
    with keep():
        stack.push(cmd)


class _GeomSnapCmd(QUndoCommand):
    """Undo one geometry edit. The new state is already applied."""

    def __init__(self, apply_fn, pairs, text='Edit drawing', host=None):
        super().__init__(text)
        self._apply_fn = apply_fn
        self._pairs = pairs
        self._host = host or []    # (opening, state before, state after)
        self._first = True

    def _restore_hosts(self, which: int):
        # Walls re-seat their openings while they change length, and clamp
        # them; put wall_id, offset and pose back exactly as recorded.
        for row in self._host:
            row[0].restore_host_state(row[which])

    def redo(self):
        if self._first:
            self._first = False
            return
        from items import collect_detached
        with collect_detached():
            for item, _before, after in self._pairs:
                self._apply_fn(item, after)
            self._restore_hosts(2)

    def undo(self):
        from items import collect_detached
        with collect_detached():
            for item, before, _after in self._pairs:
                self._apply_fn(item, before)
            self._restore_hosts(1)


def _fmt_wh(w_in, h_in) -> str:
    """Format an opening size as feet-inches, e.g. 3'-0\" × 6'-8\"."""
    def fi(x):
        ft = int(x // 12)
        inch = int(round(x - ft * 12))
        return f'{ft}\'-{inch}"'
    return f'{fi(w_in)} × {fi(h_in)}'


# Common opening sizes offered in the estimator add-dropdowns: (label, w_in, h_in)
_DOOR_SIZES = [
    ("2'-0\" × 6'-8\"  Interior",       24, 80),
    ("2'-6\" × 6'-8\"  Interior",       30, 80),
    ("2'-8\" × 6'-8\"  Entry",          32, 80),
    ("3'-0\" × 6'-8\"  Entry",          36, 80),
    ("6'-0\" × 6'-8\"  Patio / Double", 72, 80),
    ("9'-0\" × 7'-0\"  Garage (1-car)", 108, 84),
    ("16'-0\" × 7'-0\"  Garage (2-car)", 192, 84),
]
_WINDOW_SIZES = [
    ("2'-0\" × 3'-0\"",           24, 36),
    ("3'-0\" × 3'-0\"",           36, 36),
    ("3'-0\" × 4'-0\"",           36, 48),
    ("3'-0\" × 5'-0\"",           36, 60),
    ("4'-0\" × 4'-0\"",           48, 48),
    ("6'-0\" × 4'-0\"  Slider",   72, 48),
]


def _plan_suffix(plan: str) -> str:
    if plan in _FP_LAYOUTS:
        return _FP_LAYOUTS[plan][0]
    if plan in _FP_TWO_STORY:
        return _FP_TWO_STORY[plan][0]
    return ''


def _P_house(w, l, stories, pitch, doors, wins, plan=None):
    suffix = _plan_suffix(plan) if plan else ''
    desc = (f'{suffix} · ' if suffix else '') + (
        f'{w:g}×{l:g} ft · {stories}-story · 2x10 joists, 2x10 rim · '
        f'{pitch}/12 Fink truss · crawl space')
    if plan:
        desc += ' · draws the rooms, doors and windows'
    out = {
        '_type_label': 'House - Two Story' if stories == 2 else 'House - Single Story',
        '_desc': desc,
        '_foundation_label': 'Footer & CMU Block',
        'building_sections': [{'label': 'Main', 'width_ft': w, 'length_ft': l}],
        'crawl_space_ht_in': 30, 'joist_size': '2x10',
        'floor_system': '2x10', 'decking_type': 'plywood', 'wall_insul': 'R-13',
        'stud_size': '2x6' if stories >= 2 else '2x4', 'stud_spacing': 16,
        'ceiling_ht_ft': 9.0 if stories >= 2 else 8.0, 'plate_count': 2,
        'surface_mode': 'walls', 'roof_framing': 'truss', 'truss_type': 'fink',
        'truss_spacing_in': 24, 'roof_pitch': pitch, 'rafter_overhang_ft': 1.5,
        'footing_depth_in': 42,
        'door_specs': [_op(36, 80), _op(32, 80)] + ([_op(72, 80)] if doors >= 3 else []),
        'window_specs': [_op(36, 48, wins)],
        'flooring_type': 'lvp', 'siding_type': 'vinyl', 'roofing_type': 'shingles',
        'ceiling_insul_r': 49, 'waste_pct': 10,
        'includes': dict(substructure=True, decking=True, walls=True, hardware=True,
                         concrete=True, roof=True, roofing=True, drywall=True,
                         insulation=True, flooring=True, doors_windows=True,
                         siding=True, trim=True),
    }
    if plan:
        out['_floorplan'] = plan
    return out


def _P_garage(w, l, wins):
    return {
        '_type_label': 'Garage - Detached',
        '_desc': (f'{w:g}×{l:g} ft · slab-on-grade · {"2x6" if w >= 30 else "2x4"} walls @16" · '
                  f'4/12 Fink truss · overhead + man door + headers'),
        '_foundation_label': 'Concrete Pad (Slab)',
        'building_sections': [{'label': 'Garage', 'width_ft': w, 'length_ft': l}],
        'stud_size': '2x6' if w >= 30 else '2x4', 'stud_spacing': 16,
        'ceiling_ht_ft': 9.0, 'plate_count': 2, 'surface_mode': 'walls',
        'roof_framing': 'truss', 'truss_type': 'fink', 'truss_spacing_in': 24,
        'roof_pitch': 4, 'rafter_overhang_ft': 1.0,
        'door_specs': ([_op(108, 84)] if w <= 16 else
                       [_op(192, 84)] if w <= 26 else
                       [_op(192, 84), _op(108, 84)]) + [_op(36, 80)],
        'window_specs': [_op(36, 36, wins)],
        'siding_type': 'vinyl', 'roofing_type': 'shingles', 'waste_pct': 10,
        'includes': dict(substructure=False, decking=False, walls=True, hardware=True,
                         concrete=True, roof=True, roofing=True, doors_windows=True,
                         siding=True, drywall=False, insulation=False, flooring=False,
                         trim=False),
    }


def _P_pole_barn(w, l, ht):
    # KBC post-frame: 6x6 min column; embed below the frost line (code default).
    embed = round(max(_KY_FROST_IN / 12.0 + 1.0, ht / 5.0 + 2.0), 1)
    col = '6x6' if w <= 40 else '6x8'
    truss_sp = 4 if w <= 40 else 8
    return {
        '_type_label': 'Barn (Pole Barn)',
        '_desc': (f'{w:g}×{l:g}×{ht:g} ft · {col} posts 8\' o.c. · girts 3\' o.c. · '
                  f'embed {embed:g}\' (below {_KY_FROST_IN}" frost) · '
                  f'{truss_sp}\' trusses · overhead door · metal'),
        'building_sections': [{'label': 'Main', 'width_ft': w, 'length_ft': l}],
        'pb_col_size': col, 'pb_col_spacing_ft': 8.0, 'pb_col_embed_ft': embed,
        'pb_col_height_ft': ht, 'pb_girt_spacing_in': 36,
        'door_specs': [_op(144 if w >= 20 else 96, 96), _op(36, 80)],
        'pb_truss_spacing_ft': truss_sp, 'pb_purlin_spacing_in': 24,
        'pb_roof_cladding': 'metal', 'pb_wall_cladding': 'metal',
        'pb_skirt_type': 'pt_skirt', 'pb_floor_type': 'gravel', 'waste_pct': 10,
        'includes': dict(walls=True, hardware=True, concrete=True, roof=True,
                         roofing=True, siding=True, doors_windows=True),
    }


def _P_shed(w, l):
    joist = _clip_joist(min_floor_joist(float(w), 16))   # single-span floor
    return {
        '_type_label': 'Shed',
        '_desc': (f'{w:g}×{l:g} ft · {"6x6" if w > 10 else "4x4"} skids · {joist} floor '
                  f'joists @16" · 4/12 stick roof'),
        '_foundation_label': 'Posts (4x4)' if w <= 10 else 'Posts (6x6)',
        'building_sections': [{'label': 'Shed', 'width_ft': w, 'length_ft': l}],
        'joist_size': joist, 'post_spacing_x_ft': float(min(8, w)),
        'post_spacing_y_ft': 8.0, 'post_height_ft': 2.0,
        'stud_size': '2x4', 'stud_spacing': 16, 'ceiling_ht_ft': 8.0,
        'plate_count': 2, 'surface_mode': 'walls',
        'floor_system': '2x10', 'wall_insul': 'R-13',
        'decking_type': 'plywood', 'roof_framing': 'stick', 'roof_pitch': 4,
        'rafter_spacing': 16, 'rafter_overhang_ft': 1.0,
        'footing_dia_in': 8, 'footing_depth_in': 30,
        'door_specs': [_op(72, 80) if w >= 10 else _op(36, 80)],
        'window_specs': [_op(24, 36, 1)],
        'siding_type': 'wood', 'roofing_type': 'shingles', 'waste_pct': 10,
        'includes': dict(substructure=True, decking=True, walls=True, hardware=True,
                         concrete=True, roof=True, roofing=True, siding=True,
                         doors_windows=True, drywall=False, insulation=False,
                         flooring=False, trim=False),
    }


def _P_deck(w, l):
    # w = projection from ledger (joist span); l = length along the house.
    import math
    joist = _clip_joist(min_deck_joist(float(w), 16))
    # IRC Table R507.3.1 (deck_footing_dia_in), not the older FOOTING_DIA_BY_TRIB.
    trib = (w / 2.0) * 8.0   # trib ≈ half-span × 8' bay
    load = max(float(KY_DEFAULTS.get('deck_live_psf') or 40),
               float(KY_DEFAULTS.get('ground_snow_psf') or 0))
    soil = float(KY_DEFAULTS.get('soil_bearing_psf') or 1500)
    raw = deck_footing_dia_in(trib, load, soil)
    dia = int(math.ceil(raw - 1e-9)) if raw else 16
    return {
        '_type_label': 'Deck',
        '_desc': (f'{w:g}×{l:g} ft · {joist} joists @16" · 6x6 posts · '
                  f'Ø{dia}" piers {42}" deep (below {_KY_FROST_IN}" frost)'),
        '_foundation_label': 'Posts (6x6)',
        'building_sections': [{'label': 'Deck', 'width_ft': w, 'length_ft': l}],
        'joist_size': joist, 'post_spacing_x_ft': 8.0, 'post_spacing_y_ft': 8.0,
        'post_height_ft': 3.0, 'decking_type': 'deck_board', 'deck_board_width': 5.5,
        'surface_mode': 'rails', 'footing_dia_in': dia, 'footing_depth_in': 42,
        'waste_pct': 10,
        'includes': dict(substructure=True, decking=True, walls=True, hardware=True,
                         concrete=True),
    }


def _P_open(kind, w, l):
    labels = {'pergola': 'Pergola', 'carport': 'Carport', 'porch': 'Covered Porch',
              'gazebo': 'Gazebo', 'lean_to': 'Lean-To'}
    roof = {'pergola': 'open', 'carport': 'metal', 'porch': 'shingles',
            'gazebo': 'shingles', 'lean_to': 'metal'}[kind]
    ht = {'pergola': 8.0, 'carport': 9.0, 'porch': 8.0, 'gazebo': 8.0,
          'lean_to': 8.0}[kind]
    p = {
        '_type_label': labels[kind],
        '_desc': (f'{w:g}×{l:g} ft · 6x6 posts 8\' o.c. · (2)2x10 beams · '
                  f'2x8 rafters @16" · {roof} top'),
        'building_sections': [{'label': labels[kind], 'width_ft': w, 'length_ft': l}],
        'os_post_size': '6x6', 'os_post_height_ft': ht, 'os_post_spacing_ft': 8.0,
        'os_beam_size': '2x10', 'os_rafter_size': '2x8', 'os_rafter_spacing_in': 16,
        'os_slat_spacing_in': 6.0, 'os_roof_type': roof, 'waste_pct': 10,
        'includes': dict(hardware=True, concrete=True, roof=True),
    }
    return p


def _P_floorplan(prog, w, l, type_label='House - Single Story', stories=1, pitch=6):
    suffix = _FP_LAYOUTS[prog][0]
    return {
        '_type_label': type_label,
        '_floorplan': prog,
        '_desc': (f'{suffix} · {w:g}×{l:g} ft · auto-draws editable rooms, '
                  f'partitions, doors & windows'),
        '_foundation_label': 'Footer & CMU Block',
        'building_sections': [{'label': 'Main', 'width_ft': w, 'length_ft': l}],
        'crawl_space_ht_in': 30, 'joist_size': '2x10',
        'floor_system': '2x10', 'decking_type': 'plywood', 'wall_insul': 'R-13',
        'stud_size': '2x6' if stories >= 2 else '2x4', 'stud_spacing': 16,
        'ceiling_ht_ft': 9.0 if stories >= 2 else 8.0, 'plate_count': 2,
        'surface_mode': 'walls', 'roof_framing': 'truss', 'truss_type': 'fink',
        'truss_spacing_in': 24, 'roof_pitch': pitch, 'rafter_overhang_ft': 1.5,
        'footing_depth_in': 42, 'flooring_type': 'lvp', 'siding_type': 'vinyl',
        'roofing_type': 'shingles', 'ceiling_insul_r': 49, 'waste_pct': 10,
        'includes': dict(substructure=True, decking=True, walls=True, hardware=True,
                         concrete=True, roof=True, roofing=True, drywall=True,
                         insulation=True, flooring=True, doors_windows=True,
                         siding=True, trim=True),
    }


def _P_room(prog):
    w, l = _fp_footprint(prog)
    suffix = _FP_LAYOUTS[prog][0]
    return {
        '_type_label': 'Workshop',
        '_floorplan': prog,
        '_desc': f'{suffix} · {w:g}×{l:g} ft addition · auto-draws the room, walls & openings',
        '_foundation_label': 'Footer & CMU Block',
        'building_sections': [{'label': suffix, 'width_ft': w, 'length_ft': l}],
        'crawl_space_ht_in': 30, 'joist_size': '2x10',
        'floor_system': '2x10', 'decking_type': 'plywood', 'wall_insul': 'R-13',
        'stud_size': '2x4', 'stud_spacing': 16, 'ceiling_ht_ft': 8.0,
        'plate_count': 2, 'surface_mode': 'walls', 'roof_framing': 'stick',
        'roof_pitch': 4, 'rafter_spacing': 16, 'rafter_overhang_ft': 1.0,
        'footing_depth_in': 42, 'flooring_type': 'lvp', 'siding_type': 'vinyl',
        'roofing_type': 'shingles', 'ceiling_insul_r': 38, 'waste_pct': 10,
        'includes': dict(substructure=True, decking=True, walls=True, hardware=True,
                         concrete=True, roof=True, roofing=True, drywall=True,
                         insulation=True, flooring=True, doors_windows=True,
                         siding=True, trim=True),
    }


def _P_pole_plan(w, l, ht):
    base = _P_pole_barn(w, l, ht)
    base['_floorplan'] = 'pb_shop'
    base['_desc'] = (f'{w:g}×{l:g}×{ht:g} ft · post-frame · auto-draws open bay + '
                     f'shop/office/bath with doors & windows')
    return base


def _P_floorplan_2s(prog, w, l):
    suffix = _FP_TWO_STORY[prog][0]
    return {
        '_type_label': 'House - Two Story',
        '_floorplan': prog,
        '_desc': (f'{suffix} · {w:g}×{l:g} ft · draws BOTH floors (2nd = editable '
                  f'reference); walls & finishes counted ×2'),
        '_foundation_label': 'Footer & CMU Block',
        'building_sections': [{'label': 'Main', 'width_ft': w, 'length_ft': l}],
        'crawl_space_ht_in': 30, 'joist_size': '2x10',
        'floor_system': '2x10', 'decking_type': 'plywood', 'wall_insul': 'R-13',
        'stud_size': '2x6', 'stud_spacing': 16, 'ceiling_ht_ft': 9.0,
        'plate_count': 2, 'surface_mode': 'walls', 'roof_framing': 'truss',
        'truss_type': 'fink', 'truss_spacing_in': 24, 'roof_pitch': 8,
        'rafter_overhang_ft': 1.5, 'footing_depth_in': 42,
        'flooring_type': 'lvp', 'siding_type': 'vinyl', 'roofing_type': 'shingles',
        'ceiling_insul_r': 49, 'waste_pct': 10,
        'includes': dict(substructure=True, decking=True, walls=True, hardware=True,
                         concrete=True, roof=True, roofing=True, drywall=True,
                         insulation=True, flooring=True, doors_windows=True,
                         siding=True, trim=True),
    }


def _P_indent_116():
    """116×50 with a 9 ft front indent and a 56×41 second story, both roofs 4/12."""
    base = _P_house(116, 50, 1, 4, 2, 8)
    base['_type_label'] = 'House - Single Story'
    base['_draw'] = 'indent_116'
    base['ceiling_ht_ft'] = 9.0
    base['rafter_overhang_ft'] = 1.0
    base['stud_size'] = '2x6'
    base['_desc'] = (
        '116×50 ft · front indent 9 ft × 56 ft · second story 56×41 on that '
        'setback, flush to the rear · both roofs 4/12 · ridge along the front, '
        'on the 50 ft centerline · the first-floor roof runs straight across '
        'the 9 ft indent on that same slope · walls 9 ft · overhang 1 ft · '
        'upper peak is 14 ft 4 in above the second floor so the ridges stay '
        'in one line'
    )
    return base



def _norm_preset_label(label: str) -> str:
    return label.replace('×', 'x').replace('—', '-').replace('–', '-').replace('−', '-').casefold()


def _preset(name: str, preset: dict, *aka: str):
    """Combo shows ``name``; ``aka`` keeps old labels findable and in the tooltip."""
    p = dict(preset)
    aliases = [a for a in aka if a]
    if aliases:
        p['_aka'] = aliases
    return (name, p)


_EST_PRESET_GROUPS = [
    ('🏠  Houses', [
        _preset('Front-indent house', _P_indent_116(),
                '116×50 indent, 56×41 upper (4/12)'),
        _preset('Small ranch', _P_house(24, 40, 1, 6, 2, 8, 'ranch_24x40'),
                'Ranch 24×40  (960 sf)'),
        _preset('Mid ranch', _P_house(28, 48, 1, 6, 3, 10, 'ranch_28x48'),
                'Ranch 28×48  (1,344 sf)'),
        _preset('Large ranch', _P_house(32, 54, 1, 6, 3, 12, 'ranch_32x54'),
                'Ranch 32×54  (1,728 sf)'),
        _preset('Two-story house', _P_house(26, 40, 2, 8, 3, 14, 'ts_26x40'),
                '2-Story 26×40  (2,080 sf)'),
        _preset('Large two-story house', _P_house(36, 60, 2, 8, 4, 18, 'ts_36x60'),
                '2-Story 36×60  (4,320 sf)'),
    ]),
    ('🚗  Garages', [
        _preset('1-car garage', _P_garage(14, 24, 1), '1-Car 14×24'),
        _preset('2-car garage', _P_garage(24, 24, 2), '2-Car 24×24'),
        _preset('Deep 2-car garage', _P_garage(24, 30, 2), '2-Car 24×30'),
        _preset('2-car garage with shop', _P_garage(24, 36, 3), '2-Car + Shop 24×36'),
        _preset('3-car garage', _P_garage(30, 40, 3), '3-Car 30×40'),
    ]),
    ('🚜  Pole Barns (KY)', [
        _preset('Small pole barn', _P_pole_barn(24, 24, 10), '24×24×10'),
        _preset('Mid pole barn', _P_pole_barn(30, 40, 12), '30×40×12'),
        _preset('Large pole barn', _P_pole_barn(40, 60, 14), '40×60×14'),
        _preset('Long pole barn', _P_pole_barn(40, 80, 16), '40×80×16'),
        _preset('Narrow pole barn', _P_pole_barn(24, 32, 10), '24×32×10'),
    ]),
    ('🛖  Sheds', [
        _preset('Mini shed', _P_shed(8, 8), '8×8'),
        _preset('Small shed', _P_shed(8, 12), '8×12'),
        _preset('Yard shed', _P_shed(10, 12), '10×12'),
        _preset('Mid shed', _P_shed(10, 16), '10×16'),
        _preset('Large shed', _P_shed(12, 20), '12×20'),
    ]),
    ('🩵  Decks', [
        _preset('Small deck', _P_deck(12, 12), '12×12'),
        _preset('Mid deck', _P_deck(12, 16), '12×16'),
        _preset('Large deck', _P_deck(12, 20), '12×20'),
        _preset('Wide deck', _P_deck(14, 24), '14×24'),
        _preset('Long deck', _P_deck(16, 20), '16×20'),
    ]),
    ('⛱️  Open Structures', [
        _preset('Pergola', _P_open('pergola', 12, 12), 'Pergola 12×12'),
        _preset('Carport', _P_open('carport', 20, 20), 'Carport 20×20'),
        _preset('Covered porch', _P_open('porch', 10, 20), 'Covered Porch 10×20'),
        _preset('Gazebo', _P_open('gazebo', 12, 12), 'Gazebo 12×12'),
        _preset('Lean-to', _P_open('lean_to', 12, 16), 'Lean-To 12×16'),
    ]),
    ('🏡  Floor Plans - 1 Story (auto-draw)', [
        _preset('Studio tiny home', _P_floorplan('studio', 14, 24),
                'Tiny Home - Studio 14×24'),
        _preset('Small 1-bedroom cabin', _P_floorplan('h_1br1ba', 16, 24),
                'Cabin 1BR/1BA - 16×24'),
        _preset('1-bedroom cabin', _P_floorplan('cabin_1br', 20, 28),
                'Cabin 1BR/1BA - 20×28'),
        _preset('2-bedroom, 1-bath house', _P_floorplan('ranch_24x40', 24, 40),
                'House 2BR/1BA - 24×40'),
        _preset('2-bedroom, 2-bath house', _P_floorplan('h_2br2ba', 26, 44),
                'House 2BR/2BA - 26×44'),
        _preset('3-bedroom, 2-bath house', _P_floorplan('ranch_28x48', 28, 48),
                'House 3BR/2BA - 28×48'),
        _preset('Wide 3-bedroom, 2-bath house', _P_floorplan('ranch_32x54', 32, 54),
                'House 3BR/2BA - 32×54'),
        _preset('4-bedroom, 2-bath house', _P_floorplan('ranch_36x60', 36, 60),
                'House 4BR/2BA - 36×60'),
    ]),
    ('🏢  Floor Plans - 2 Story (auto-draw)', [
        _preset('3-bedroom two-story house', _P_floorplan_2s('ts_26x40', 26, 40),
                'House 3BR/2.5BA - 26×40'),
        _preset('Wide 3-bedroom two-story house', _P_floorplan_2s('ts_28x44', 28, 44),
                'House 3BR/2.5BA - 28×44'),
        _preset('4-bedroom two-story house', _P_floorplan_2s('ts_32x44', 32, 44),
                'House 4BR/2.5BA - 32×44'),
        _preset('Wide 4-bedroom two-story house', _P_floorplan_2s('ts_36x48', 36, 48),
                'House 4BR/2.5BA - 36×48'),
    ]),
    ('🚪  Room Templates', [
        _preset('Master suite', _P_room('room_master'), 'Master Suite 16×16'),
        _preset('Bedroom', _P_room('room_bedroom'), 'Bedroom 12×12'),
        _preset('Bathroom', _P_room('room_bath'), 'Bathroom 8×10'),
        _preset('Kitchen', _P_room('room_kitchen'), 'Kitchen 12×14'),
        _preset('Living room', _P_room('room_living'), 'Living Room 16×18'),
        _preset('Office', _P_room('room_office'), 'Office 10×12'),
        _preset('Laundry / Utility', _P_room('room_laundry'), 'Laundry / Utility 8×10'),
        _preset('Dining room', _P_room('room_dining'), 'Dining Room 12×14'),
    ]),
    ('🚜  Pole Barn Floor Plans', [
        _preset('Mid pole barn with shop', _P_pole_plan(30, 40, 12),
                '30×40×12 + Shop/Office'),
        _preset('Large pole barn with shop', _P_pole_plan(40, 60, 14),
                '40×60×14 + Shop/Office'),
    ]),
]

# Owner test drawings (owner t886u, 2026-12-06): the four drawings drawn in
# the drawing board (home, pole barn, shed, deck) as one preset group.
try:
    from drawing_library import preset_groups as _library_preset_groups
    _EST_PRESET_GROUPS.extend(_library_preset_groups())
except Exception:  # a broken library never blocks the app's own presets
    logging.getLogger(__name__).exception('drawing library presets not loaded')

# ── Scale & paper options ─────────────────────────────────────────────────────
# ratio = scene_inches_per_paper_physical_inch
# (At 1/4"=1ft: 1 drawing-inch represents 4 real feet = 48 real inches → ratio 48)

_SCALE_OPTIONS = [
    ("1\"  = 1'   (1:12)",    12),
    ("1/2\" = 1'   (1:24)",   24),
    ("3/8\" = 1'   (1:32)",   32),
    ("1/4\" = 1'   (1:48)",   48),   # default
    ("3/16\" = 1'  (1:64)",   64),
    ("1/8\" = 1'   (1:96)",   96),
    ("1/16\" = 1'  (1:192)", 192),
]

_PAPER_SIZES = [
    ("Letter  8.5\" × 11\"",   8.5,  11.0),
    ("Legal   8.5\" × 14\"",   8.5,  14.0),
    ("Tabloid 11\" × 17\"",   11.0,  17.0),
    ("Arch B  12\" × 18\"",   12.0,  18.0),
    ("Arch C  18\" × 24\"",   18.0,  24.0),
    ("Arch D  24\" × 36\"",   24.0,  36.0),
    ("Arch E  36\" × 48\"",   36.0,  48.0),
]

# ── Tool registry ─────────────────────────────────────────────────────────────

_TOOLS = [
    (TOOL_SELECT,    '🖱️ Select', 'S'),
    (TOOL_ROOM,      '🏠 Room',   'M'),
    (TOOL_DECK,      '🪵 Deck',   ''),
    (TOOL_ROOF,      '🔺 Roof',   'O'),
    (TOOL_WALL,      '🧱 Wall',   'W'),
    (TOOL_DOOR,      '🚪 Door',   'D'),
    (TOOL_WINDOW,    '🪟 Window', 'N'),
    (TOOL_DIMENSION, '📏 Dim',    'E'),
    (TOOL_POST,      '🪵 Post',   'P'),
    (TOOL_JOIST,     '📐 Joists', 'J'),
    (TOOL_SHAPE,     '⬜ Shape',  'F'),
    (TOOL_LINE,      '✏️ Line',   'L'),
    (TOOL_TEXT,      '🔤 Text',   'T'),
]

# ── Presets ───────────────────────────────────────────────────────────────────

_PRESETS = {
    'Doors': [
        ("2'-0\"  (24\")", TOOL_DOOR,  {'door_width': 24}),
        ("2'-6\"  (30\")", TOOL_DOOR,  {'door_width': 30}),
        ("2'-8\"  (32\")", TOOL_DOOR,  {'door_width': 32}),
        ("3'-0\"  (36\")", TOOL_DOOR,  {'door_width': 36}),
        ("3'-6\"  (42\")", TOOL_DOOR,  {'door_width': 42}),
        ("6'-0\"  Double", TOOL_DOOR,  {'door_width': 72}),
    ],
    'Windows': [
        ("24\"  (2'-0\")", TOOL_WINDOW, {}),
        ("30\"  (2'-6\")", TOOL_WINDOW, {}),
        ("36\"  (3'-0\")", TOOL_WINDOW, {}),
        ("48\"  (4'-0\")", TOOL_WINDOW, {}),
        ("60\"  (5'-0\")", TOOL_WINDOW, {}),
        ("72\"  (6'-0\")", TOOL_WINDOW, {}),
    ],
    'Posts': [
        ('4×4  (3.5")',  TOOL_POST, {'post_size': 3.5}),
        ('6×6  (5.5")',  TOOL_POST, {'post_size': 5.5}),
        ('8×8  (7.5")',  TOOL_POST, {'post_size': 7.5}),
    ],
    'Joists': [
        ('12"  o.c.  H',   TOOL_JOIST, {'spacing': 12,   'direction': 'h'}),
        ('16"  o.c.  H',   TOOL_JOIST, {'spacing': 16,   'direction': 'h'}),
        ('19.2"  o.c.  H', TOOL_JOIST, {'spacing': 19.2, 'direction': 'h'}),
        ('24"  o.c.  H',   TOOL_JOIST, {'spacing': 24,   'direction': 'h'}),
        ('16"  o.c.  V',   TOOL_JOIST, {'spacing': 16,   'direction': 'v'}),
        ('24"  o.c.  V',   TOOL_JOIST, {'spacing': 24,   'direction': 'v'}),
    ],
}

_SNAP_IN     = [3, 6, 12, 24]
_DOOR_W_IN   = [24, 30, 32, 36, 42, 72, 120, 108, 192]   # + 9 / 16 ft garage (hillside walk)
# Hillside walk want 2: Garage overhead door presets (label, width, height in inches).
GARAGE_DOOR_PRESETS = (("16'-0\" \u00d7 7'-0\"  (2-car)", 192, 84),
                       ("9'-0\" \u00d7 7'-0\"  (1-car)", 108, 84))
_CASED_W_IN  = [24, 30, 32, 36, 48, 60, 72, 96]
_WIN_W_IN    = [24, 30, 36, 48, 60, 72]
_JOIST_SP_IN = [12, 16, 19.2, 24]
_POST_SIZES  = [3.5, 5.5, 7.5]
_ROOF_PITCHES = [3, 4, 5, 6, 7, 8, 9, 10, 12]

_TOOL_HINTS = {
    TOOL_SELECT:    'Select: click an item, or drag on empty space to box-select. '
                    'Middle-drag or Space+drag pans. Esc cancels.',
    TOOL_PAN:       'Pan: drag the sheet. Scroll zooms.',
    TOOL_DECK:      'Deck: drag a rectangle. Kind Deck; set height, joists, decking and attachment in Properties.',
    TOOL_ROOM:      'Room: drag a rectangle. Elevation sets the floor. Esc cancels.',
    TOOL_ROOF:      'Roof: drag each piece. Set the plate, peak, and ridge on Elevation. Esc cancels.',
    TOOL_WALL:      'Wall: drag a line. Ends snap to other wall ends; hold Shift to keep it '
                    'level or plumb. Elevation sets the base and the height. Esc cancels.',
    TOOL_DOOR:      'Door: click on a wall (within 3 ft). Esc cancels.',
    TOOL_WINDOW:    'Window: click on a wall (within 3 ft). The width is the size for this tool. Esc cancels.',
    TOOL_DIMENSION: 'Dimension: drag the measurement. Esc cancels.',
    TOOL_POST:      'Post: click to place. Esc cancels.',
    TOOL_JOIST:     'Joists: drag a rectangle. Esc cancels.',
    TOOL_SHAPE:     'Shape: drag a rectangle or an ellipse. Esc cancels.',
    TOOL_LINE:      'Line: drag a line. Esc cancels.',
    TOOL_TEXT:      'Text: click, then type the label. Esc cancels.',
    TOOL_FIXTURE:   'Fixture: click to place the symbol you picked. Esc cancels.',
}
_HINT = _TOOL_HINTS[TOOL_SELECT]

# ── Ribbon styling ────────────────────────────────────────────────────────────

_RIBBON_CSS = """
QWidget#ribbon_root {
    background: #111111;
    border-bottom: 2px solid #000000;
}
QWidget#tab_row {
    background: #050505;
    border-bottom: 1px solid #1a1a1a;
}
QPushButton#tab_btn {
    background: transparent;
    border: none;
    border-right: 1px solid #222;
    padding: 3px 18px;
    font-size: 9pt;
    font-family: 'Segoe UI';
    color: #888888;
    min-height: 22px;
}
QPushButton#tab_btn:checked {
    background: #111111;
    border-top: 3px solid #c85a14;
    border-bottom: none;
    font-weight: bold;
    color: #ff8833;
}
QPushButton#tab_btn:hover:!checked { background: #1a1a1a; }
QToolButton#rbtn {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 2px 8px;
    font-size: 8.5pt;
    font-family: 'Segoe UI';
    color: #dddddd;
    min-width: 38px;
}
QToolButton#rbtn:hover        { background: #222; border: 1px solid #444; }
QToolButton#rbtn:pressed      { background: #1a1a1a; border: 1px solid #555; }
QToolButton#rbtn:checked      { background: #2a1a0e; border: 1px solid #c85a14; font-weight: bold; }
QLabel#grp_lbl {
    color: #666666; font-size: 7pt; font-family: 'Segoe UI';
}
"""

# ── Ribbon helpers ────────────────────────────────────────────────────────────

def _run_pick_dialog(dlg):
    """Modal run of a Style… pick list (a seam headless tests replace)."""
    return dlg.exec()


def _pick_list_item(parent, title: str, label: str, labels, current: int = 0):
    """Lake house walk N2: Style… choices (door type, window type, roof style) as a
    plain list in the dialog, one click per row, instead of a drop-down whose popup
    opens shifted to the current row (Bifold picked in the popup came back Double).
    Returns (text, ok) like QInputDialog.getItem."""
    labels = [str(x) for x in labels]
    dlg = QInputDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setLabelText(label)
    dlg.setOption(QInputDialog.InputDialogOption.UseListViewForComboBoxItems, True)
    dlg.setComboBoxEditable(False)
    dlg.setComboBoxItems(labels)
    if labels:
        dlg.setTextValue(labels[current if 0 <= current < len(labels) else 0])
    ok = _run_pick_dialog(dlg) == QDialog.DialogCode.Accepted
    text = dlg.textValue()
    dlg.deleteLater()
    return text, bool(ok and text in labels)


def _rbtn(text: str, tip: str = '', checkable: bool = False) -> QToolButton:
    b = QToolButton()
    b.setText(text)
    b.setObjectName('rbtn')
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setMinimumWidth(42)
    # CP-UI-015: never squeeze below the label (no "…w" fragments); the
    # ribbon page scrolls sideways instead when the window is narrow.
    b.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
    return b


def _sep() -> QFrame:
    f = QFrame()
    f.setFrameShape(QFrame.Shape.VLine)
    f.setStyleSheet('color: #333333; margin: 4px 2px;')   # CP-UI-058
    f.setFixedWidth(5)
    return f


def _grp(label: str, *widgets) -> QWidget:
    """Named group: widgets in a row with a label below."""
    w   = QWidget()
    lay = QVBoxLayout(w)
    lay.setSpacing(2)
    lay.setContentsMargins(4, 2, 4, 1)
    row = QHBoxLayout()
    row.setSpacing(2)
    for ww in widgets:
        row.addWidget(ww)
    lay.addLayout(row)
    lbl = QLabel(label)
    lbl.setObjectName('grp_lbl')
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lay.addWidget(lbl)
    return w


# ─────────────────────────────────────────────────────────────────────────────
# Collapsible section widget (estimator dock)
# ─────────────────────────────────────────────────────────────────────────────

def _label_width_button(btn: QPushButton) -> QPushButton:
    """Stop a push button from stretching across the estimator pane."""
    btn.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return btn


class _CollapsibleSection(QWidget):
    """Estimator section: a label-sized header plus a full-width divider."""

    _HDR_CSS = (
        "QPushButton#sec_hdr {"
        "  background: #1a1a1a; border: 1px solid #3a3a3a;"
        "  border-radius: 3px;"
        "  padding: 3px 12px; text-align: left;"
        "  font-size: 9pt; font-weight: bold; color: #ffffff;"
        "}"
        "QPushButton#sec_hdr:hover {"
        "  background: #2a2a2a; border-color: #c85a14; color: #ff8833;"
        "}"
    )
    _ITEM_CSS = (
        "QPushButton {"
        "  background: transparent; border: none;"
        "  border-bottom: 1px solid #1a1a1a;"
        "  padding: 3px 12px; text-align: left;"
        "  font-size: 8.5pt; color: #dddddd;"
        "}"
        "QPushButton:hover   { background: #222; }"
        "QPushButton:pressed { background: #111; }"
    )

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self._title    = title
        self._expanded = True
        vl = QVBoxLayout(self)
        vl.setSpacing(0)
        vl.setContentsMargins(0, 10, 0, 0)

        hdr_row = QWidget()
        hl = QHBoxLayout(hdr_row)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(10)
        self._hdr = QPushButton(f'▼  {title}')
        self._hdr.setObjectName('sec_hdr')
        self._hdr.setStyleSheet(self._HDR_CSS)
        self._hdr.setCursor(Qt.CursorShape.PointingHandCursor)
        _label_width_button(self._hdr)
        self._hdr.clicked.connect(self._toggle)
        rule = QFrame()
        rule.setObjectName('sec_rule')
        rule.setFixedHeight(2)
        rule.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        rule.setStyleSheet(
            'QFrame#sec_rule { background: #c8c8c8; border: none; }')
        hl.addWidget(self._hdr, 0, Qt.AlignmentFlag.AlignVCenter)
        hl.addWidget(rule, 1, Qt.AlignmentFlag.AlignVCenter)

        self._body = QWidget()
        self._body_lay = QVBoxLayout(self._body)
        self._body_lay.setSpacing(3)
        self._body_lay.setContentsMargins(0, 6, 0, 2)
        vl.addWidget(hdr_row)
        vl.addWidget(self._body)

    def _toggle(self):
        self._expanded = not self._expanded
        self._body.setVisible(self._expanded)
        arrow = '▼' if self._expanded else '▶'
        self._hdr.setText(f'{arrow}  {self._title}')

    def add_item(self, text: str, callback):
        btn = QPushButton(text)
        btn.setStyleSheet(self._ITEM_CSS)
        btn.setFixedHeight(24)
        btn.clicked.connect(callback)
        self._body_lay.addWidget(btn)

    def add_label(self, text: str):
        """Insert a non-clickable category label inside the section body."""
        lbl = QLabel(text)
        lbl.setStyleSheet(
            'QLabel { color: #888; font-size: 7.5pt; font-style: italic;'
            ' padding: 5px 10px 2px 10px; background: transparent; }')
        self._body_lay.addWidget(lbl)

    def add_widget(self, w):
        """Add a form row, combo, or label-sized button to the section body."""
        if isinstance(w, QPushButton):
            _label_width_button(w)
            self._body_lay.addWidget(w, alignment=Qt.AlignmentFlag.AlignLeft)
        else:
            self._body_lay.addWidget(w)

    def set_expanded(self, on: bool):
        """Programmatically expand/collapse the section body."""
        self._expanded = bool(on)
        self._body.setVisible(self._expanded)
        self._hdr.setText(f"{'▼' if self._expanded else '▶'}  {self._title}")


# ─────────────────────────────────────────────────────────────────────────────
# Dock chrome — every floatable panel has Undock / Redock on its title bar
# ─────────────────────────────────────────────────────────────────────────────

class _DockChrome(QWidget):
    """Title bar for a dock: Undock while docked, Redock while floating. No close."""

    _CSS = """
        QWidget#dock_chrome { background: #111; }
        QLabel#dock_chrome_title {
            color: #ff8833; font-weight: bold; font-size: 9pt;
            background: transparent;
        }
        QPushButton#dock_chrome_btn {
            background: #1a1a1a; color: #e6e6e6;
            border: 1px solid #333; border-radius: 3px;
            padding: 2px 10px; font-size: 8pt;
        }
        QPushButton#dock_chrome_btn:hover {
            background: #2a1a0e; border-color: #c85a14; color: #ff8833;
        }
    """

    def __init__(self, dock: QDockWidget, title: str):
        super().__init__(dock)
        self.setObjectName('dock_chrome')
        self.setStyleSheet(self._CSS)
        self._dock = dock
        self._drag_offset = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 3, 4, 3)
        lay.setSpacing(6)
        lbl = QLabel(title)
        lbl.setObjectName('dock_chrome_title')
        self._btn = QPushButton('Undock')
        self._btn.setObjectName('dock_chrome_btn')
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.setToolTip(f'Pop {title} out into its own window')
        self._btn.clicked.connect(self._toggle)
        lay.addWidget(lbl)
        lay.addStretch()
        lay.addWidget(self._btn)
        dock.topLevelChanged.connect(self._on_floating)
        self._on_floating(dock.isFloating())

    def _on_floating(self, floating: bool):
        title = self._dock.windowTitle()
        if floating:
            self._btn.setText('Redock')
            self._btn.setToolTip(f'Snap {title} back into the main window')
            # Changing window flags inside topLevelChanged recreates the
            # native window while setFloating is still on the stack. Do it
            # after this call returns so Undock can finish.
            QTimer.singleShot(0, self._strip_float_close)
        else:
            self._btn.setText('Undock')
            self._btn.setToolTip(f'Pop {title} out into its own window')

    def _strip_float_close(self):
        dock = self._dock
        if not dock.isFloating():
            return
        dock.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        dock.show()

    def _toggle(self):
        dock = self._dock
        if dock.isFloating():
            mw = dock.parent()
            while mw is not None and not isinstance(mw, QMainWindow):
                mw = mw.parent()
            if isinstance(mw, QMainWindow):
                area = getattr(dock, '_home_area',
                               Qt.DockWidgetArea.RightDockWidgetArea)
                mw.addDockWidget(area, dock)
            dock.setFloating(False)
            dock.show()
            dock.raise_()
        else:
            dock.setFloating(True)
            dock.resize(max(dock.width(), 320), max(dock.height(), 520))
            dock.show()
            dock.raise_()

    def mouseDoubleClickEvent(self, event):
        self._toggle()
        event.accept()

    def mousePressEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton
                and self._dock.isFloating()):
            gp = event.globalPosition().toPoint()
            self._drag_offset = gp - self._dock.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self._drag_offset is not None
                and event.buttons() & Qt.MouseButton.LeftButton
                and self._dock.isFloating()):
            self._dock.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class _PanelDock(QDockWidget):
    """Side panel that can float. The title bar has Undock / Redock.
    Closing the floating window snaps the panel back instead of hiding it.
    """

    def __init__(self, title: str, parent, home_area):
        super().__init__(title, parent)
        self._home_area = home_area
        self._docked_max_w = None
        self.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable |
            QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        self.setTitleBarWidget(_DockChrome(self, title))
        self.topLevelChanged.connect(self._on_panel_float_changed)

    def _on_panel_float_changed(self, floating: bool):
        if floating:
            if self._docked_max_w is None and self.maximumWidth() < 16777215:
                self._docked_max_w = self.maximumWidth()
            self.setMaximumWidth(16777215)
        elif self._docked_max_w is not None:
            self.setMaximumWidth(self._docked_max_w)

    def undock(self):
        if not self.isFloating():
            chrome = self.titleBarWidget()
            if chrome is not None and hasattr(chrome, '_toggle'):
                chrome._toggle()
            else:
                self.setFloating(True)

    def redock(self):
        if self.isFloating():
            chrome = self.titleBarWidget()
            if chrome is not None and hasattr(chrome, '_toggle'):
                chrome._toggle()
            else:
                self.setFloating(False)

    def closeEvent(self, event):
        # Native close (Alt+F4 on the floating window, etc.) snaps back.
        chrome = self.titleBarWidget()
        if chrome is not None and hasattr(chrome, '_toggle') and self.isFloating():
            chrome._toggle()
        else:
            self.setFloating(False)
            self.show()
        event.ignore()


class _EstimatorDock(_PanelDock):
    """Estimator panel. Same float / redock behavior as the other docks."""

    def __init__(self, title: str, parent, home_area):
        super().__init__(title, parent, home_area)
        self.setObjectName('estimator_dock')


def _qt_amp(text) -> str:
    """Escape '&' so QAbstractButton / QAction show a literal ampersand."""
    return str(text).replace('&', '&&')


def _est_plain(txt: str) -> str:
    """Drop emoji from a form label. Ampersands become the word 'and'."""
    keep = set("×—–°'\"/()%.,+-")
    chars = [ch for ch in txt if ch in keep or 32 <= ord(ch) < 127]
    return ' '.join(''.join(chars).split()).replace(' & ', ' and ').strip(' :')


def _est_icon(kind: str, color: str = '#d5d5dc', size: int = 20) -> QIcon:
    """Small line icon for the estimator rail and buttons."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color))
    pen.setWidthF(1.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    m = 2.5
    s = float(size - 1)

    def line(*pts):
        p.drawPolyline([QPointF(x, y) for x, y in pts])

    if kind == 'building':
        line((m, s * 0.46), (s / 2, m), (s - m, s * 0.46))
        p.drawRect(QRectF(m + 1.5, s * 0.46, s - 2 * m - 3, s - m - s * 0.46))
    elif kind == 'openings':
        p.drawRect(QRectF(s * 0.28, m, s * 0.44, s - 2 * m))
        p.drawPoint(QPointF(s * 0.58, s * 0.55))
    elif kind == 'foundation':
        for i, y in enumerate((0.28, 0.52, 0.76)):
            inset = i * 1.4
            line((m + inset, s * y), (s - m - inset, s * y))
    elif kind == 'floor':
        p.drawRect(QRectF(m, m, s - 2 * m, s - 2 * m))
        line((m, s / 2), (s - m, s / 2))
        line((s / 2, m), (s / 2, s - m))
    elif kind == 'walls':
        p.drawRect(QRectF(m, m + 2, s * 0.42, s - 2 * m - 2))
        p.drawRect(QRectF(s * 0.52, m + 2, s * 0.42, s - 2 * m - 2))
    elif kind == 'roof':
        line((m, s - m), (s / 2, m), (s - m, s - m), (m, s - m))
    elif kind == 'code':
        line((s / 2, m), (s - m, s * 0.32), (s - m, s * 0.58),
             (s / 2, s - m), (m, s * 0.58), (m, s * 0.32), (s / 2, m))
    elif kind == 'options':
        for i, y in enumerate((0.28, 0.52, 0.76)):
            line((m, s * y), (s - m, s * y))
            knob = m + (4 + i * 4)
            p.drawEllipse(QPointF(knob, s * y), 2.1, 2.1)
    elif kind == 'results':
        for y in (0.28, 0.52, 0.76):
            p.drawEllipse(QPointF(m + 1.5, s * y), 1.3, 1.3)
            line((m + 5, s * y), (s - m, s * y))
    elif kind == 'trash':
        line((m + 1, m + 4), (s - m - 1, m + 4))
        line((s * 0.38, m + 1), (s * 0.62, m + 1))
        p.drawRect(QRectF(m + 3, m + 5, s - 2 * m - 6, s - m - 7))
    else:
        p.drawEllipse(QRectF(m, m, s - 2 * m, s - 2 * m))
    p.end()
    return QIcon(pm)


class _FlowLayout(QLayout):
    """Wraps chips onto as many rows as the width needs."""

    def __init__(self, parent=None, gap: int = 6):
        super().__init__(parent)
        self._items = []
        self._gap = gap

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _arrange(self, rect, test: bool) -> int:
        x, y, line_h = rect.x(), rect.y(), 0
        for item in self._items:
            hint = item.sizeHint()
            w, h = hint.width(), hint.height()
            if x > rect.x() and x + w > rect.right() + 1:
                x = rect.x()
                y += line_h + self._gap
                line_h = 0
            if not test:
                item.setGeometry(QRect(int(x), int(y), int(w), int(h)))
            x += w + self._gap
            line_h = max(line_h, h)
        return (y + line_h) - rect.y()


class _EstGroup(QWidget):
    """A titled block on an estimator page. set_expanded keeps the body shown."""

    def __init__(self, title: str = '', parent=None):
        super().__init__(parent)
        self._expanded = True
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 2)
        lay.setSpacing(6)
        if title:
            heading = QLabel(title)
            heading.setObjectName('est_group_title')
            lay.addWidget(heading)
        self._body = QWidget()
        self._body_lay = QVBoxLayout(self._body)
        self._body_lay.setContentsMargins(0, 0, 0, 0)
        self._body_lay.setSpacing(6)
        lay.addWidget(self._body)

    def add_widget(self, widget):
        self._body_lay.addWidget(widget)

    def set_expanded(self, on: bool):
        self._expanded = True
        self._body.setVisible(True)


_EST_QSS = """
QWidget#est_root { background: #161618; color: #e8e8ea; }
QLabel { color: #e8e8ea; background: transparent; }
QLabel#est_page_title { font-size: 15px; font-weight: 700; color: #f2f2f4; }
QLabel#est_page_sub, QLabel#est_hint, QLabel#est_footprint {
    color: #9a9aa3; font-size: 8.5pt;
}
QLabel#est_group_title {
    color: #ff8833; font-size: 8.5pt; font-weight: 700; padding-top: 4px;
}
QLabel#est_col {
    color: #8e8e98; font-size: 8pt; font-weight: 600;
}
QLabel#est_form_lbl { color: #b7b7c0; font-size: 8.5pt; }
QLabel#est_area { color: #c8c8d0; font-size: 8.5pt; }
QLabel#est_count {
    background: #2a2a30; color: #e8e8ea; border-radius: 8px;
    padding: 0 6px; font-size: 8pt; font-weight: 700;
}
QLabel#est_sched_head { color: #ff8833; font-weight: 700; font-size: 9pt; padding-top: 8px; }
QLabel#est_code_line { color: #8e8e98; font-size: 8pt; }
QLabel#est_job {
    color: #f2f2f4; font-size: 9.5pt; font-weight: 600; padding: 0 0 2px 0;
}
QWidget#est_preset_bar, QWidget#est_footer {
    background: #141416; border-bottom: 1px solid #2e2e33;
}
QWidget#est_footer { border-bottom: none; border-top: 1px solid #2e2e33; }
QWidget#est_rail { background: #121214; border-right: 1px solid #2e2e33; }
QToolButton#est_rail_btn {
    background: transparent; color: #a8a8b0; border: none;
    border-left: 3px solid transparent; border-radius: 0;
    padding: 4px 2px 5px 2px; font-size: 8pt;
}
QToolButton#est_rail_btn:hover { background: #1c1c20; color: #e8e8ea; }
QToolButton#est_rail_btn:checked {
    background: #24180f; color: #ff8833; border-left: 3px solid #ff8833;
}
QWidget#est_room_row, QWidget#est_open_row {
    background: #1c1c1f; border: 1px solid #2a2a30; border-radius: 6px;
}
QWidget#est_room_row[active="true"] {
    background: #2a1c12; border: 1px solid #ff8833;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: #121214; color: #f2f2f4; border: 1px solid #3a3a42;
    border-radius: 5px; padding: 3px 6px; min-height: 20px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #ff8833;
}
QComboBox QAbstractItemView {
    background: #1c1c1f; color: #f2f2f4; selection-background-color: #3a2416;
}
QCheckBox { color: #e8e8ea; spacing: 6px; }
QPushButton#est_link {
    background: transparent; color: #c8c8d0; border: none;
    text-align: right; padding: 2px 4px;
}
QPushButton#est_link:hover { color: #ff8833; }
QPushButton#est_footer_btn, QPushButton#est_secondary {
    background: #1c1c1f; color: #e8e8ea; border: 1px solid #3a3a42;
    border-radius: 7px; padding: 6px 10px; font-weight: 600;
}
QPushButton#est_footer_btn:hover, QPushButton#est_secondary:hover {
    border-color: #ff8833; color: #ff8833;
}
QPushButton#est_load, QPushButton#est_add {
    background: #1c1c1f; color: #f2f2f4; border: 1px solid #3a3a42;
    border-radius: 7px; padding: 5px 12px; font-weight: 600;
}
QPushButton#est_load:hover, QPushButton#est_add:hover { border-color: #ff8833; }
QToolButton#est_calc {
    background: #ff8833; color: #1a1008; border: none; border-radius: 7px;
    padding: 7px 14px; font-weight: 700;
}
QToolButton#est_calc:hover { background: #ff9a4d; }
QToolButton#est_calc::menu-button {
    background: #e87422; border: none; border-top-right-radius: 7px;
    border-bottom-right-radius: 7px; width: 22px;
}
QPushButton#est_chip {
    background: #1c1c1f; color: #c8c8d0; border: 1px solid #3a3a42;
    border-radius: 12px; padding: 3px 10px;
}
QPushButton#est_chip:checked {
    background: #ff8833; color: #1a1008; border-color: #ff8833; font-weight: 700;
}
QPushButton#est_seg, QPushButton#est_seg:checked {
    border-radius: 6px; padding: 4px 12px; font-weight: 600;
}
QPushButton#est_seg { background: #1c1c1f; color: #c8c8d0; border: 1px solid #3a3a42; }
QPushButton#est_seg:checked { background: #2c2c32; color: #f2f2f4; border-color: #5a5a64; }
QToolButton#est_trash {
    background: transparent; border: none; border-radius: 4px; padding: 2px;
}
QToolButton#est_trash:hover { background: #3a1518; }
QTableWidget {
    background: #161618; color: #e8e8ea; gridline-color: #2a2a30;
    border: 1px solid #2e2e33; border-radius: 6px;
}
QHeaderView::section {
    background: #1c1c1f; color: #9a9aa3; border: none;
    border-bottom: 1px solid #2e2e33; padding: 4px 6px; font-weight: 600;
}
QStackedWidget#est_stack, QScrollArea#est_page,
QWidget#est_page_body, QWidget#est_page_view {
    background: #161618; border: none;
}
QScrollBar:vertical { background: #161618; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #3a3a42; border-radius: 4px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: #161618; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: #3a3a42; border-radius: 4px; min-width: 24px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
"""


class _ViewportResizeFilter(QObject):
    """Keeps the empty-sheet card centered in the drawing view."""

    def __init__(self, owner):
        super().__init__(owner)
        self._owner = owner

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize:
            self._owner._place_sheet_start()
        return False


class _TabCommitFilter(QObject):
    """Hillside walk want 5: Tab (and Shift+Tab) in a Properties text field commits
    the typed value the way Enter does, then moves focus as usual."""

    def eventFilter(self, obj, event):
        if (event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab)
                and isinstance(obj, QLineEdit) and obj.isModified()):
            obj.setModified(False)
            obj.editingFinished.emit()
        return False


class _PropUndoFilter(QObject):
    """Colonial walk bug 11: Ctrl+Z / Ctrl+Y in a Properties number box (Angle, sizes,
    heights) undoes / redoes the plan instead of being swallowed by the text box. A value
    typed but not yet committed is committed first, so Ctrl+Z then takes it back."""

    def __init__(self, owner):
        super().__init__(owner)
        self._owner = owner

    @staticmethod
    def _which(event):
        try:
            if event.matches(QKeySequence.StandardKey.Undo):
                return 'undo'
            if event.matches(QKeySequence.StandardKey.Redo):
                return 'redo'
        except Exception:
            return None
        return None

    def eventFilter(self, obj, event):
        t = event.type()
        if t not in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            return False
        if not isinstance(obj, QLineEdit):
            return False
        which = self._which(event)
        if which is None:
            return False
        if t == QEvent.Type.ShortcutOverride:
            event.accept()                # keep the key: handled on the KeyPress below
            return True
        from PySide6.QtWidgets import QAbstractSpinBox as _QASB
        committed = obj.isModified()
        if committed:
            obj.setModified(False)
            sb = obj.parent() if isinstance(obj.parent(), _QASB) else None
            if sb is not None:
                sb.interpretText()
                sb.editingFinished.emit()
            else:
                obj.editingFinished.emit()
        if committed:
            # Some commits are queued (QTimer 0): undo after them, in order.
            QTimer.singleShot(0, lambda w=which: self._owner._prop_plan_undo(w))
        else:
            self._owner._prop_plan_undo(which)
        return True


class _RoomFocusFilter(QObject):
    """Selects the drawn room when its size row is edited."""

    def __init__(self, owner):
        super().__init__(owner)
        self._owner = owner

    def watch(self, widget, row):
        widget._est_row = row
        widget.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.FocusIn:
            row = getattr(obj, '_est_row', None)
            if row is not None:
                self._owner._est_focus_room_row(row)
        return False


# ─────────────────────────────────────────────────────────────────────────────
# Feet and inches editor. The sheet is stored in inches.
# ─────────────────────────────────────────────────────────────────────────────

# Cape Cod walk want 2: a bare number typed in a length field is feet (22 -> 22'),
# the way builders say lengths; View > "Bare numbers are inches" switches back.
# 22", 22 in, 10' 6, 10 6 and fractions are read as before.
_BARE_NUM_RE = re.compile(r'^\s*\d+(?:\.\d*)?\s*$|^\s*\.\d+\s*$')


def bare_length_unit() -> str:
    try:
        v = str(QSettings().value('units/bare_length', 'ft') or 'ft')
    except Exception:
        v = 'ft'
    return 'in' if v == 'in' else 'ft'


def parse_user_length_in(text, allow_zero=False):
    """Inches for a length typed in a field: a bare number is feet unless the
    setting says inches; anything else as rulers.parse_length_in."""
    from rulers import parse_length_in
    s = (text or '').strip()
    if _BARE_NUM_RE.match(s) and bare_length_unit() == 'ft':
        try:
            v = float(s) * 12.0
        except ValueError:
            return None
        if v < 0 or (v == 0 and not allow_zero):
            return None
        return v
    return parse_length_in(s, allow_zero=allow_zero)


class _FeetBox(QLineEdit):
    """Shows a length as feet and inches. value() is inches."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._last = 0.0
        self.setText('0"')
        self.setFixedWidth(108)
        self._zero_text = ''
        # CP-UI-007: runs before any outside editingFinished slot, so a bad
        # entry is flagged and put back before the value is read.
        self.editingFinished.connect(self._check_entry)

    def set_zero_text(self, text: str):
        """Show e.g. 'Auto' instead of 0" where 0 means automatic (CP-UI-039)."""
        self._zero_text = str(text or '')
        if self._zero_text:
            self.setPlaceholderText(self._zero_text)
        if abs(self._last) < 1e-9:
            self.setValue(0.0)

    def _parse(self, text):
        from rulers import parse_length_in
        text = (text or '').strip()
        if text in ('', '-'):
            return 0.0
        if self._zero_text and text.lower() == self._zero_text.lower():
            return 0.0
        if text.lower() == 'auto':          # Colonial walk bug 2: Auto is typed as 0
            return 0.0
        sign = -1.0 if text.startswith('-') else 1.0
        body = text[1:].strip() if sign < 0 else text
        if getattr(self, '_bare_inches', False) and _BARE_NUM_RE.match(body):
            # Colonial walk bug 3: a field measured in inches (window sill): 30 is 30 in.
            try:
                return sign * float(body)
            except ValueError:
                return None
        parsed = parse_user_length_in(body, allow_zero=True)
        return None if parsed is None else sign * parsed

    def set_limits(self, min_in=None, max_in=None, what=''):
        """Allowed range in inches (None = open). An entry outside it is refused
        with a message and the field goes back to the stored value."""
        self._min_in = min_in
        self._max_in = max_in
        self._what = str(what or 'This value')

    def _range_problem(self, parsed):
        from items import _ft
        lo = getattr(self, '_min_in', None)
        hi = getattr(self, '_max_in', None)
        if parsed is None:
            return ''
        if lo is not None and parsed < lo - 1e-9:
            return f'{self._what} cannot be below {_ft(lo / 12.0)}.'
        if hi is not None and parsed > hi + 1e-9:
            return f'{self._what} cannot be more than {_ft(hi / 12.0)}.'
        return ''

    def _check_entry(self):
        from rulers import mark_length_field
        text = self.text().strip()
        parsed = self._parse(text)
        problem = self._range_problem(parsed)
        ok = parsed is not None and not problem
        if not ok:
            self.setValue(self._last)
        mark_length_field(self, ok, text, problem)
        if problem:
            st = getattr(self.window(), '_status', None)
            if st is not None:
                try:
                    st.showMessage(problem + ' The old value was kept.', 8000)
                except Exception:
                    pass

    def value(self) -> float:
        parsed = self._parse(self.text())
        if parsed is None:
            return self._last
        self._last = parsed
        return self._last

    def setValue(self, inches: float):
        from items import _ft
        self._last = float(inches)
        shown = _ft(self._last / 12.0)
        if self._zero_text and abs(self._last) < 1e-9:
            shown = self._zero_text
        if self.text() != shown:
            self.blockSignals(True)
            self.setText(shown)
            self.blockSignals(False)
            if self.property('_cp_bad'):      # a new value clears the red flag
                from rulers import mark_length_field
                mark_length_field(self, True)


# ─────────────────────────────────────────────────────────────────────────────
# Main Window
# ─────────────────────────────────────────────────────────────────────────────



def _win32_styles(hwnd, style=None, exstyle=None, frame=False):
    """Read or write GWL_STYLE / GWL_EXSTYLE without recreating the HWND.

    Qt setWindowFlags() destroys the native window (and the QQuickWidget
    swapchain with it). Stealth <-> visible must be done in place.
    """
    if sys.platform != 'win32':
        return 0, 0
    import ctypes
    user32 = ctypes.windll.user32
    GWL_STYLE, GWL_EXSTYLE = -16, -20
    def _get(idx):
        try:
            return user32.GetWindowLongPtrW(int(hwnd), idx)
        except Exception:
            return user32.GetWindowLongW(int(hwnd), idx)
    def _set(idx, val):
        try:
            user32.SetWindowLongPtrW(int(hwnd), idx, val)
        except Exception:
            user32.SetWindowLongW(int(hwnd), idx, val)
    st = _get(GWL_STYLE) if style is None else style
    ex = _get(GWL_EXSTYLE) if exstyle is None else exstyle
    if style is not None:
        _set(GWL_STYLE, style)
    if exstyle is not None:
        _set(GWL_EXSTYLE, exstyle)
    if frame or style is not None or exstyle is not None:
        SWP_NOMOVE, SWP_NOSIZE, SWP_NOZORDER = 0x0002, 0x0001, 0x0004
        SWP_NOACTIVATE, SWP_FRAMECHANGED, SWP_SHOWWINDOW = 0x0010, 0x0020, 0x0040
        flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED
        if frame:
            flags |= SWP_SHOWWINDOW
        else:
            flags |= SWP_NOACTIVATE
        user32.SetWindowPos(int(hwnd), 0, 0, 0, 0, 0, flags)
    return st, ex


def _native_hwnd(widget):
    """Top-level HWND for a Qt widget (64-bit safe)."""
    try:
        wh = widget.windowHandle()
        if wh is not None:
            return int(wh.winId())
    except Exception:
        pass
    return int(widget.winId())


def _pin_window_beneath(main, dlg):
    """Place the tucked 3D window immediately below the main window.

    A Windows owned window is always above its owner, so the 3D dialog is
    constructed with parent=None and then pinned here.
    """
    if sys.platform != 'win32':
        return
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    if not getattr(user32.SetWindowPos, '_denncad_typed', False):
        user32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.SetWindowPos._denncad_typed = True
    SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE = 0x0010, 0x0002, 0x0001
    try:
        user32.SetWindowPos(_native_hwnd(dlg), _native_hwnd(main), 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
    except Exception:
        pass


def _pin_window_bottom(hwnd, main_hwnd=None):
    # Back-compat wrapper; prefer _pin_window_beneath(main, dlg).
    if sys.platform != 'win32':
        return
    import ctypes
    user32 = ctypes.windll.user32
    SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE = 0x0010, 0x0002, 0x0001
    insert = int(main_hwnd) if main_hwnd else 1  # HWND_BOTTOM fallback
    try:
        user32.SetWindowPos(int(hwnd), insert, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
    except Exception:
        pass


# In-place style bits for stealth (no taskbar / Alt+Tab) vs a normal 3D window.
_WS_CAPTION = 0x00C00000
_WS_THICKFRAME = 0x00040000
_WS_SYSMENU = 0x00080000
_WS_MINIMIZEBOX = 0x00020000
_WS_MAXIMIZEBOX = 0x00010000
_WS_EX_APPWINDOW = 0x00040000
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_NOACTIVATE = 0x08000000
_WS_EX_LAYERED = 0x00080000
_WS_EX_TRANSPARENT = 0x00000020


def _stealth_window_styles(hwnd):
    st, ex = _win32_styles(hwnd)
    st = st | _WS_CAPTION | _WS_THICKFRAME | _WS_SYSMENU
    ex = (ex | _WS_EX_TOOLWINDOW | _WS_EX_NOACTIVATE | _WS_EX_TRANSPARENT) & ~_WS_EX_APPWINDOW
    _win32_styles(hwnd, style=st, exstyle=ex, frame=False)


def _visible_window_styles(hwnd):
    st, ex = _win32_styles(hwnd)
    st = st | _WS_CAPTION | _WS_THICKFRAME | _WS_SYSMENU | _WS_MINIMIZEBOX | _WS_MAXIMIZEBOX
    ex = (ex & ~_WS_EX_TOOLWINDOW & ~_WS_EX_NOACTIVATE & ~_WS_EX_TRANSPARENT) | _WS_EX_APPWINDOW
    _win32_styles(hwnd, style=st, exstyle=ex, frame=True)


def _place_3d_inside_main(main, dlg, width=1180, height=820):
    """Park the (usually opacity-0) 3D window fully inside the main window."""
    try:
        tl = main.mapToGlobal(main.rect().topLeft())
        cr = main.rect()
        x = int(tl.x()) + 16
        y = int(tl.y()) + 16
        dlg.resize(int(width), int(height))
        dlg.move(x, y)
    except Exception:
        _crash_log.note_swallowed('mainwindow._place_3d_inside_main')
        pass


# Deck surface / cover choices (owner t815u); saved in the estimator block only
# when not the default, so files without them stay byte-identical.
_DECK_OPTS_DEFAULT = {'material': 'wood', 'comp_style': 'grooved', 'comp_color': '',
                      'cover': 'none', 'cover_roofing': 'metal', 'cover_pitch': 2.0}


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle('DennCad  -  Untitled')
        self.setMinimumSize(1100, 700)
        self.resize(1440, 880)

        self._canvas = CADCanvas(self)
        self._canvas._upper_floor_elev_hook = self._upper_floor_elev_on_draw
        self._canvas._after_open_hook = self._after_project_open
        # Colonial walk bug 1: upper floors at Auto follow the room below after every change.
        self._canvas._undo_stack.indexChanged.connect(self._resync_auto_upper_floors)
        self._canvas._undo_stack.indexChanged.connect(self._warn_dormers_on_flat_roof)

        self._build_menu()
        self._build_ribbon()       # sets up _tab_stack, all combos/buttons
        self._build_canvas_area()  # grid + rulers → setCentralWidget
        self._build_presets_dock()
        self._build_properties_dock()
        self._build_estimator_dock()
        self._build_status_bar()
        self._build_house_toolbar()

        # Wire signals
        self._canvas.status_message.connect(self._on_canvas_status)
        self._canvas.selection_changed.connect(self._on_selection_changed)
        self._canvas.status_notice.connect(self._on_canvas_notice)
        self._canvas._undo_stack.indexChanged.connect(self._on_host_notice_stack)
        self._notice_undo_index = None
        self._canvas._undo_stack.indexChanged.connect(
            self._refresh_properties_after_edit)
        self._canvas.scale_changed.connect(self._on_canvas_scale_changed)
        self._canvas.layers_changed.connect(self._refresh_layers_ui)

        # Apply initial page settings (status bar must exist first)
        self._apply_page_defaults()
        for cmb in (
            self._cmb_wall, self._cmb_door, self._cmb_window,
            self._cmb_joist_sp, self._cmb_post, self._cmb_shape_type,
            self._cmb_line_style, self._cmb_text_size, self._cmb_roof_pitch,
        ):
            cmb.currentIndexChanged.connect(self._on_design_size_changed)
        self._apply_tool_chrome()
        self._build_sheet_start()

        # Clipboard & context menu
        self._clipboard: list = []
        self._props_updating: bool = False
        self._edit3d_on = False                 # Edit in 3D switch (session only; default OFF)
        self._deck_opts = dict(_DECK_OPTS_DEFAULT)  # deck surface + cover (saved with the file)
        self._edit3d_fine = False               # 3D drags snap to 1 in instead of the grid step
        self._edit3d_kinds = {'wall', 'opening', 'resize'}   # what a 3D drag may move / resize
        self._canvas.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._canvas.customContextMenuRequested.connect(self._show_canvas_context_menu)

        import store_license
        store_license.refresh()
        store_license.watch()
        # Import Quick 3D here so the first show is not paying import
        # cost. Do not start the tucked 3D dialog in __init__: that would
        # stall the main window before it is on screen and can take input.
        # showEvent queues prewarm after show() returns.
        if os.environ.get('QT_QPA_PLATFORM', '').strip().lower() != 'offscreen':
            try:
                from viewer3d_quick import quick_available
                quick_available()
            except Exception:
                pass

    def _store_ok(self) -> bool:
        import store_license
        return store_license.allow(self)

    # ── Menu ──────────────────────────────────────────────────────────────────

    def _build_menu(self):
        mb = self.menuBar()

        fm = mb.addMenu('&File')
        for lbl, key, slot in [
            ('&New',       QKeySequence.StandardKey.New,    self._act_new),
            ('&Open…',     QKeySequence.StandardKey.Open,   self._act_open),
            ('&Save',      QKeySequence.StandardKey.Save,   self._act_save),
            ('Save &As…',  QKeySequence.StandardKey.SaveAs, self._act_save_as),
        ]:
            a = QAction(lbl, self); a.setShortcut(key)
            a.triggered.connect(slot); fm.addAction(a)
        # CP-UI-029: File > Open Recent (filled when the menu opens).
        self._recent_menu = fm.addMenu('Open &Recent')
        self._recent_menu.aboutToShow.connect(self._fill_recent_menu)
        self._recent_menu.triggered.connect(self._on_recent_menu_triggered)
        fm.addSeparator()
        a = QAction('Export &PNG…', self)
        a.triggered.connect(self._canvas.export_png); fm.addAction(a)
        a = QAction('Export &PDF…', self)
        a.setShortcut('Ctrl+Shift+P')
        a.triggered.connect(self._act_export_pdf); fm.addAction(a)
        fm.addSeparator()
        a = QAction('🖨️  &Print…', self)
        a.setShortcut(QKeySequence.StandardKey.Print)
        a.triggered.connect(self._act_print); fm.addAction(a)
        a = QAction('Print Pre&view…', self)
        a.triggered.connect(self._act_print_preview); fm.addAction(a)
        fm.addSeparator()
        a = QAction('E&xit', self)
        a.setShortcut('Alt+F4'); a.triggered.connect(self.close); fm.addAction(a)

        em = mb.addMenu('&Edit')
        # CP-UI-075: Qt's own actions grey out with nothing to undo and name
        # the step ("Undo Wall finish").
        ua = self._canvas._undo_stack.createUndoAction(self, '&Undo')
        ua.setShortcut(QKeySequence.StandardKey.Undo)
        em.addAction(ua)
        ra = self._canvas._undo_stack.createRedoAction(self, '&Redo')
        ra.setShortcut(QKeySequence.StandardKey.Redo)
        em.addAction(ra)
        self._act_undo, self._act_redo = ua, ra
        em.addSeparator()
        for lbl, key, slot in [
            ('Cu&t',       'Ctrl+X', self._cut_selected),
            ('&Copy',      'Ctrl+C', self._copy_selected),
            ('&Paste',     'Ctrl+V', self._paste_from_clipboard),
            ('D&uplicate', 'Ctrl+D', self._duplicate_selected),
        ]:
            a = QAction(lbl, self); a.setShortcut(key)
            a.triggered.connect(slot); em.addAction(a)
        em.addSeparator()
        # CP-UI-056: Delete and Rotate in the menu.  The keys stay on the
        # canvas (Del, R, Shift+R); the text after the tab only shows them.
        a = QAction('&Delete\tDel', self)
        a.triggered.connect(self._delete_selected); em.addAction(a)
        a = QAction('&Rotate 90\u00b0 clockwise\tR', self)
        a.triggered.connect(lambda: self._canvas._rotate_selection(90)); em.addAction(a)
        a = QAction('Rotate 90\u00b0 &counter-clockwise\tShift+R', self)
        a.triggered.connect(lambda: self._canvas._rotate_selection(-90)); em.addAction(a)
        em.addSeparator()
        a = QAction('Select &All', self)
        a.setShortcut(QKeySequence.StandardKey.SelectAll)
        a.triggered.connect(self._select_all); em.addAction(a)
        em.addSeparator()
        for lbl, key, slot in [
            ('&Group',   'Ctrl+G',       self._group_selected),
            ('&Ungroup', 'Ctrl+Shift+G', self._ungroup_selected),
        ]:
            a = QAction(lbl, self); a.setShortcut(key)
            a.triggered.connect(slot); em.addAction(a)

        vm = mb.addMenu('&View')
        for lbl, key, slot in [
            ('Zoom &In',  QKeySequence.StandardKey.ZoomIn,
             lambda: self._canvas.scale(1.25, 1.25)),
            ('Zoom &Out', QKeySequence.StandardKey.ZoomOut,
             lambda: self._canvas.scale(1 / 1.25, 1 / 1.25)),
            ('Fit &All',  'Ctrl+0', self._canvas.zoom_fit),
        ]:
            a = QAction(lbl, self); a.setShortcut(key)
            a.triggered.connect(slot); vm.addAction(a)
        vm.addSeparator()
        # Port item 2: rooms found from the walls (derived, not saved; off by default).
        self._act_room_dims = QAction('&Room dimensions', self)
        self._act_room_dims.setCheckable(True)
        self._act_room_dims.setChecked(False)
        self._act_room_dims.setToolTip(
            'Show clear-inside area and side lengths of rooms closed by walls.')
        self._act_room_dims.toggled.connect(self._canvas.set_show_room_dims)
        vm.addAction(self._act_room_dims)
        self._act_elements_float = QAction('Undock / Redock &Elements Panel', self)
        self._act_elements_float.setToolTip(
            'Float the left Elements & Roof Sections panel into its own window, or dock it back.')
        self._act_elements_float.triggered.connect(self._toggle_elements_dock_float)
        vm.addAction(self._act_elements_float)
        vm.addSeparator()
        a3d = QAction('🧊  &3D View…', self)
        # Lake house walk findability 3: ZoomIt takes Ctrl+3 on the owner's PC, so F3 is
        # the 3D shortcut (Ctrl+3 still works where it is free).
        a3d.setShortcuts([QKeySequence('F3'), QKeySequence('Ctrl+3')])
        # H-plan walk bug 3: F3 did nothing once the 3D window was minimized (the View menu
        # and Refresh 3D still brought it back). A window shortcut only fires while Qt counts
        # the plan window as the active window, which it did not after the minimize, so F3
        # is an application shortcut: same action, same slot as View > 3D View.
        a3d.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        a3d.setToolTip('Open the 3D view  (F3)')
        self._act_3d_view = a3d
        a3d.triggered.connect(self._act_show_3d)
        vm.addAction(a3d)
        # Renderer: Quick 3D by default; Classic 3D stays selectable.
        # Kept in QSettings, never in the .acad file.
        from PySide6.QtCore import QSettings
        self._act_classic_3d = QAction('Classic 3D renderer', self)
        self._act_classic_3d.setCheckable(True)
        self._act_classic_3d.setChecked(
            str(QSettings().value('view/renderer_3d', 'quick')) == 'classic')
        self._act_classic_3d.setToolTip(
            'Use the older 3D renderer. Off = Quick 3D (realistic, picking); '
            'it falls back to Classic by itself when the GPU cannot run it.')
        self._act_classic_3d.toggled.connect(self._on_classic_3d_toggled)
        vm.addAction(self._act_classic_3d)
        # Cape Cod walk want 2: bare numbers in length fields are feet by default.
        self._act_bare_inches = QAction('Bare numbers are inches (22 = 22")', self)
        self._act_bare_inches.setCheckable(True)
        self._act_bare_inches.setChecked(bare_length_unit() == 'in')
        self._act_bare_inches.setToolTip(
            'Off (default): a plain number typed in a length field is feet (22 = 22\'). '
            'Inches always work with a " mark (22").')
        self._act_bare_inches.toggled.connect(
            lambda on: QSettings().setValue('units/bare_length', 'in' if on else 'ft'))
        vm.addAction(self._act_bare_inches)

        tm = mb.addMenu('&Tools')
        a = QAction('Auto-fill &Posts…', self)
        a.triggered.connect(self._act_auto_posts); tm.addAction(a)
        a = QAction('&Starter house…', self)
        a.triggered.connect(self._act_starter_house); tm.addAction(a)
        a = QAction('Add &floor…', self)
        a.setToolTip('Add a Basement or upper floor and switch to it (hillside walk).')
        a.triggered.connect(lambda _c=False: self._act_add_floor()); tm.addAction(a)
        self._act_add_floor_action = a
        tm.addSeparator()
        a = QAction('Estimate &Materials…', self)
        a.setShortcut('Ctrl+E')
        a.triggered.connect(self._act_calculate_materials); tm.addAction(a)
        a = QAction('Local &prices and code…', self)
        a.triggered.connect(self._act_settings); tm.addAction(a)

        samples = fm.addMenu('Sample &projects')
        for label, filename in (
            ('Garage, 24×24', 'garage.acad'),
            ('Deck, 12×16', 'deck.acad'),
            ('Small house, 24×40', 'house.acad'),
        ):
            act = QAction(label, self)
            act.triggered.connect(lambda _checked=False, name=filename: self._open_sample(name))
            samples.addAction(act)
        presets_menu = fm.addMenu('House &presets')
        self._populate_house_presets_menu(presets_menu)
        self._house_presets_menu = presets_menu
        # File menu was already built. Move the sample and preset menus up, above Exit.
        fm.removeAction(samples.menuAction())
        fm.removeAction(presets_menu.menuAction())
        exit_action = fm.actions()[-1]
        fm.insertMenu(exit_action, samples)
        fm.insertMenu(exit_action, presets_menu)
        fm.insertSeparator(exit_action)

        hm = mb.addMenu('&Help')
        a = QAction('DennCad &Manual', self)
        a.triggered.connect(self._act_open_manual); hm.addAction(a)
        a = QAction('&Keyboard shortcuts', self)
        a.triggered.connect(self._act_shortcuts); hm.addAction(a)
        a = QAction('&Privacy', self)
        a.triggered.connect(self._act_open_privacy); hm.addAction(a)
        hm.addSeparator()
        a = QAction('&About DennCad', self)
        a.triggered.connect(self._act_about); hm.addAction(a)

    # ── Ribbon ────────────────────────────────────────────────────────────────

    def _build_ribbon(self):
        tb = QToolBar('Ribbon', self)
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)

        root = QWidget()
        root.setObjectName('ribbon_root')
        root.setStyleSheet(_RIBBON_CSS)

        vlay = QVBoxLayout(root)
        vlay.setSpacing(0)
        vlay.setContentsMargins(0, 0, 0, 0)

        # ── Tab bar ───────────────────────────────────────────────────────────
        tab_row = QWidget()
        tab_row.setObjectName('tab_row')
        tab_row.setFixedHeight(26)
        tlay = QHBoxLayout(tab_row)
        tlay.setSpacing(0)
        tlay.setContentsMargins(4, 0, 0, 0)

        self._tab_grp   = QButtonGroup(self)
        self._tab_stack = QStackedWidget()

        for idx, name in enumerate(['Home', 'Design', 'Page']):
            btn = QPushButton(name)
            btn.setObjectName('tab_btn')
            btn.setCheckable(True)
            btn.setFixedHeight(26)
            btn.clicked.connect(lambda _, i=idx: self._tab_stack.setCurrentIndex(i))
            self._tab_grp.addButton(btn, idx)
            tlay.addWidget(btn)
        self._tab_grp.button(0).setChecked(True)
        tlay.addStretch()
        vlay.addWidget(tab_row)

        # ── Ribbon content ────────────────────────────────────────────────────
        # CP-UI-015 / W-008: each page sits in a sideways-scrolling strip so a
        # narrow window scrolls the ribbon instead of cutting labels.
        def _strip(page):
            sa = QScrollArea()
            sa.setObjectName('ribbon_strip')
            sa.setWidget(page)
            sa.setWidgetResizable(True)
            sa.setFrameShape(QFrame.Shape.NoFrame)
            sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            sa.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            sa.setStyleSheet(
                'QScrollArea#ribbon_strip { background: transparent; }'
                'QScrollArea#ribbon_strip QScrollBar:horizontal { height: 6px; }')
            return sa
        self._tab_stack.addWidget(_strip(self._build_home_tab()))
        self._tab_stack.addWidget(_strip(self._build_design_tab()))
        self._tab_stack.addWidget(_strip(self._build_page_tab()))
        vlay.addWidget(self._tab_stack)

        TAB_H    = 26
        CONTENT_H = 62   # 56 + room for the thin sideways scroll bar
        root.setFixedHeight(TAB_H + CONTENT_H)
        tb.addWidget(root)
        tb.setFixedHeight(TAB_H + CONTENT_H + 2)
        # CP-UI-015: an explicit minimum width (setMinimumWidth / QSS
        # min-width) beats the Minimum size policy in a layout, so raise each
        # ribbon button's floor to its own label width once the QSS is on.
        for b in root.findChildren(QToolButton, 'rbtn'):
            b.ensurePolished()
            b.setMinimumWidth(max(b.minimumWidth(), b.sizeHint().width()))
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)

    # ── Home tab ──────────────────────────────────────────────────────────────

    def _build_home_tab(self) -> QWidget:
        w   = QWidget()
        lay = QHBoxLayout(w)
        lay.setSpacing(0)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        # File group
        bn = _rbtn('📄 New',       'New project  (Ctrl+N)')
        bo = _rbtn('📂 Open…',     'Open project  (Ctrl+O)')
        bs = _rbtn('💾 Save',      'Save  (Ctrl+S)')
        ba = _rbtn('Save As…',     'Save As…')
        be  = _rbtn('Export PNG…', 'Export drawing to PNG')
        bpdf = _rbtn('Export PDF…','Export drawing to PDF  (Ctrl+Shift+P)')
        bpr = _rbtn('🖨️ Print',    'Print drawing  (Ctrl+P)')
        bpv = _rbtn('Preview',     'Print preview')
        bn.clicked.connect(self._act_new)
        bo.clicked.connect(self._act_open)
        bs.clicked.connect(self._act_save)
        ba.clicked.connect(self._act_save_as)
        be.clicked.connect(self._canvas.export_png)
        bpdf.clicked.connect(self._act_export_pdf)
        bpr.clicked.connect(self._act_print)
        bpv.clicked.connect(self._act_print_preview)
        lay.addWidget(_grp('File', bn, bo, bs, ba, be, bpdf, bpr, bpv))
        lay.addWidget(_sep())

        # View group
        bf  = _rbtn('Fit All',  'Fit all items  (Ctrl+0)')
        bzi = _rbtn('Zoom +',   'Zoom in')
        bzo = _rbtn('Zoom -',   'Zoom out')
        bf.clicked.connect(self._canvas.zoom_fit)
        bzi.clicked.connect(lambda: self._canvas.scale(1.25, 1.25))
        bzo.clicked.connect(lambda: self._canvas.scale(1 / 1.25, 1 / 1.25))
        bgrid = _rbtn('Grid', 'Toggle grid', checkable=True)
        bgrid.setChecked(True)
        self._btn_hgrid = bgrid
        bgrid.toggled.connect(self._set_grid_visible)   # CP-UI-057: one grid state
        bun = _rbtn('Undo', 'Undo  (Ctrl+Z)')
        brd = _rbtn('Redo', 'Redo  (Ctrl+Y)')
        bun.clicked.connect(self._canvas._undo_stack.undo)
        brd.clicked.connect(self._canvas._undo_stack.redo)
        lay.addWidget(_grp('View', bf, bzi, bzo, bgrid))
        lay.addWidget(_grp('History', bun, brd))
        lay.addWidget(_sep())

        # Tools group
        self._tool_btns: dict[str, QToolButton] = {}
        tbgrp = QButtonGroup(self)
        tbgrp.setExclusive(True)
        self._tool_btn_grp = tbgrp
        tool_widgets = []
        for tool, label, key in _TOOLS:
            plain = label.split(' ', 1)[-1]
            b = _rbtn(label, f'{plain}  (key: {key})', checkable=True)   # CP-UI-070
            b.clicked.connect(lambda _, t=tool: self._set_tool(t))
            tbgrp.addButton(b)
            self._tool_btns[tool] = b
            tool_widgets.append(b)
            # Lake house walk findability 2: Garage door and Dormer sit with the main
            # tools (they were only on the House toolbar's 2nd row).
            if tool == TOOL_DOOR:
                tool_widgets.append(self._mk_ribbon_garage_btn())
            elif tool == TOOL_ROOF:
                tool_widgets.append(self._mk_ribbon_dormer_btn())
            sc = QShortcut(QKeySequence(key), self)
            sc.activated.connect(lambda t=tool: self._set_tool(t))
        self._tool_btns[TOOL_SELECT].setChecked(True)
        # CP-UI-056: H picks Pan (Space + drag also pans in Select).
        sc = QShortcut(QKeySequence('H'), self)
        sc.activated.connect(lambda: self._set_tool(TOOL_PAN))
        # Cape Cod walk bug 17: F5 on the plan window refreshes the 3D view, or
        # reopens it after it was closed (the 3D window has its own F5).
        self._sc_refresh_3d = QShortcut(QKeySequence('F5'), self)
        self._sc_refresh_3d.setContext(Qt.ShortcutContext.WindowShortcut)
        self._sc_refresh_3d.activated.connect(self._tb_refresh_3d)
        lay.addWidget(_grp('Tools', *tool_widgets))
        lay.addStretch()
        return w

    # ── Design tab ────────────────────────────────────────────────────────────

    def _build_design_tab(self) -> QWidget:
        w   = QWidget()
        lay = QHBoxLayout(w)
        lay.setSpacing(0)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        # Snap
        self._snap_combo = QComboBox()
        self._snap_combo.addItems(["3\"", "6\"", "12\"  (1')", "24\"  (2')"])
        self._snap_combo.setCurrentIndex(2)
        self._snap_combo.setFixedWidth(112)
        self._snap_combo.currentIndexChanged.connect(self._on_snap_changed)
        lay.addWidget(_grp('Snap Grid', self._snap_combo))
        lay.addWidget(_sep())

        # Wall type
        self._cmb_wall = QComboBox()
        for _k, _v in WALL_TYPES.items():
            self._cmb_wall.addItem(_v[0])
        self._cmb_wall.setCurrentIndex(0)
        self._cmb_wall.setFixedWidth(155)
        self._cmb_wall.currentIndexChanged.connect(self._on_wall_type_changed)
        self._grp_wall = _grp('Wall Type', self._cmb_wall)
        lay.addWidget(self._grp_wall)
        lay.addWidget(_sep())

        # Door width
        self._cmb_opening_kind = QComboBox()
        self._cmb_opening_kind.addItems(['Door', 'Opening - Cased'])
        self._cmb_opening_kind.setFixedWidth(130)
        self._cmb_opening_kind.currentIndexChanged.connect(self._on_opening_kind_changed)
        self._cmb_door = QComboBox()
        self._cmb_door.addItems(["2'-0\"  (24\")", "2'-6\"  (30\")", "2'-8\"  (32\")",
                                  "3'-0\"  (36\")", "3'-6\"  (42\")", "6'-0\"  Dbl",
                                  "10'-0\"  OHD", "9'-0\"  OHD", "16'-0\"  OHD"])
        self._cmb_door.setCurrentIndex(2)   # 2'-8" (32"), Interior default
        self._cmb_door.setFixedWidth(130)
        self._cmb_door.currentIndexChanged.connect(self._on_door_width_changed)
        # Door style (port item 6): picking a style offers its preset size.
        from door_styles import DOOR_STYLES as _DS
        self._cmb_door_style = QComboBox()
        for _k, _lab in _DS.items():
            self._cmb_door_style.addItem(_lab, _k)
        self._cmb_door_style.setFixedWidth(170)
        self._cmb_door_style.setToolTip(
            'Door style. Picking a style sets its usual size; '
            'change the width after if you need another size.')
        self._cmb_door_style.currentIndexChanged.connect(self._on_door_style_changed)
        # Picking the style that is already showing (the first Interior pick)
        # should still offer its size.
        self._cmb_door_style.activated.connect(self._on_door_style_changed)
        # Lake house walk N3: a style the user picks is kept on interior walls too.
        self._cmb_door_style.activated.connect(
            lambda _i: setattr(self._canvas, '_door_style_user', True))
        # Barndo walk bug 6: door type (single / double / slider / pocket / bifold / overhead).
        from door_styles import DOOR_TYPES as _DT
        self._cmb_door_type = QComboBox()
        for _k, _lab in _DT.items():
            self._cmb_door_type.addItem(_lab, _k)
        self._cmb_door_type.setFixedWidth(170)
        self._cmb_door_type.setToolTip(
            'Door type: single hinged, double pair, sliding, pocket, bifold or overhead. '
            'Every type cuts its opening in the wall and builds in 3D.')
        self._cmb_door_type.currentIndexChanged.connect(self._on_door_type_changed)
        self._cmb_cased = QComboBox()
        self._cmb_cased.addItems([
            "2'-0\"  (24\")", "2'-6\"  (30\")", "2'-8\"  (32\")", "3'-0\"  (36\")",
            "4'-0\"  (48\")", "5'-0\"  (60\")", "6'-0\"  (72\")", "8'-0\"  (96\")",
            'Custom',
        ])
        self._cmb_cased.setCurrentIndex(3)
        self._cmb_cased.setFixedWidth(130)
        self._cmb_cased.setVisible(False)
        self._cmb_cased.currentIndexChanged.connect(self._on_cased_width_changed)
        self._spn_cased = QSpinBox()
        self._spn_cased.setRange(24, 96)
        self._spn_cased.setSuffix('"')
        self._spn_cased.setValue(36)
        self._spn_cased.setFixedWidth(72)
        self._spn_cased.setVisible(False)
        self._spn_cased.valueChanged.connect(self._on_cased_custom_changed)
        self._grp_door = _grp(
            'Opening', self._cmb_opening_kind, self._cmb_door_type, self._cmb_door_style, self._cmb_door,
            self._cmb_cased, self._spn_cased)
        lay.addWidget(self._grp_door)
        lay.addWidget(_sep())

        self._cmb_window = QComboBox()
        self._cmb_window.addItems([f'{w}"' for w in _WIN_W_IN])
        self._cmb_window.setCurrentIndex(2)   # 36"
        self._cmb_window.setFixedWidth(90)
        self._cmb_window.currentIndexChanged.connect(self._on_window_width_changed)
        self._grp_window = _grp('Window Width', self._cmb_window)
        lay.addWidget(self._grp_window)
        lay.addWidget(_sep())

        # Joist spacing + direction
        self._cmb_joist_sp = QComboBox()
        self._cmb_joist_sp.addItems(['12"  o.c.', '16"  o.c.', '19.2"  o.c.', '24"  o.c.'])
        self._cmb_joist_sp.setCurrentIndex(1)
        self._cmb_joist_sp.setFixedWidth(115)
        self._cmb_joist_sp.currentIndexChanged.connect(self._on_joist_sp_changed)
        self._grp_joist = _grp('Joist Spacing', self._cmb_joist_sp)

        self._cmb_joist_dir = QComboBox()
        self._cmb_joist_dir.addItems(['Horizontal', 'Vertical'])
        self._cmb_joist_dir.setFixedWidth(100)
        self._cmb_joist_dir.currentIndexChanged.connect(self._on_joist_dir_changed)
        lay.addWidget(self._grp_joist)
        self._grp_joist_dir = _grp('Direction', self._cmb_joist_dir)
        lay.addWidget(self._grp_joist_dir)
        lay.addWidget(_sep())

        # Post size
        self._cmb_post = QComboBox()
        self._cmb_post.addItems(['4×4  (3.5")', '6×6  (5.5")', '8×8  (7.5")', 'Custom…'])
        self._cmb_post.setFixedWidth(120)
        self._cmb_post.currentIndexChanged.connect(self._on_post_size_changed)
        self._grp_post = _grp('Post Size', self._cmb_post)
        lay.addWidget(self._grp_post)
        lay.addWidget(_sep())

        # Shape type
        self._cmb_shape_type = QComboBox()
        self._cmb_shape_type.addItems(['Rectangle', 'Ellipse'])
        self._cmb_shape_type.setFixedWidth(105)
        self._cmb_shape_type.currentIndexChanged.connect(self._on_shape_type_changed)
        self._grp_shape = _grp('Shape Type', self._cmb_shape_type)
        lay.addWidget(self._grp_shape)

        # Line style
        self._cmb_line_style = QComboBox()
        self._cmb_line_style.addItems(['Solid', 'Dashed', 'Dotted'])
        self._cmb_line_style.setFixedWidth(90)
        self._cmb_line_style.currentIndexChanged.connect(self._on_line_style_changed)
        self._grp_line = _grp('Line Style', self._cmb_line_style)
        lay.addWidget(self._grp_line)

        # Text font size
        self._cmb_text_size = QComboBox()
        self._cmb_text_size.addItems(['6pt', '8pt', '10pt', '12pt', '14pt', '18pt', '24pt', '36pt'])
        self._cmb_text_size.setCurrentIndex(3)   # 12pt default
        self._cmb_text_size.setFixedWidth(80)
        self._cmb_text_size.currentIndexChanged.connect(self._on_text_size_changed)
        self._grp_text = _grp('Text Size', self._cmb_text_size)
        lay.addWidget(self._grp_text)
        lay.addWidget(_sep())

        self._cmb_roof_pitch = QComboBox()
        self._cmb_roof_pitch.addItems([f'{n}/12' for n in _ROOF_PITCHES])
        self._cmb_roof_pitch.setCurrentIndex(_ROOF_PITCHES.index(4))
        self._cmb_roof_pitch.setFixedWidth(90)
        self._cmb_roof_pitch.setToolTip(
            'Pitch of the next roof piece. Change a drawn piece in Properties.')
        self._cmb_roof_pitch.currentIndexChanged.connect(self._on_roof_pitch_changed)
        self._elev_plate = _FeetBox()
        self._elev_plate.setFixedWidth(72)
        self._elev_plate.setToolTip(
            'Roof plate, measured from the first floor. 0 follows the walls.')
        self._elev_peak = _FeetBox()
        self._elev_peak.setFixedWidth(72)
        self._elev_peak.setToolTip(
            'Ridge height from the first floor. 0 follows the pitch.')
        self._cmb_ridge = QComboBox()
        self._cmb_ridge.addItems(['Span the width', 'Span the depth'])
        self._cmb_ridge.setFixedWidth(130)
        self._cmb_ridge.setToolTip(
            'Span the depth runs the ridge along the front wall.')
        self._cmb_ridge.currentIndexChanged.connect(self._on_elev_changed)
        self._elev_plate.editingFinished.connect(self._on_elev_changed)
        self._elev_peak.editingFinished.connect(self._on_elev_changed)
        self._grp_roof = _grp(
            'Roof', self._cmb_roof_pitch, self._elev_plate, self._elev_peak,
            self._cmb_ridge)
        lay.addWidget(self._grp_roof)
        lay.addWidget(_sep())

        self._cmb_elev_story = QComboBox()
        from items import STORY_LABELS as _STORY_LABELS
        self._cmb_elev_story.addItems(list(_STORY_LABELS))
        self._cmb_elev_story.setFixedWidth(110)
        self._cmb_elev_story.setToolTip(
            'Floor this room, wall, or roof sits on. Basement is below the 1st floor.')
        self._elev_floor = _FeetBox()
        self._elev_floor.setFixedWidth(72)
        self._elev_floor.setToolTip(
            'Floor elevation, or the base of a wall. 0 is the first floor.')
        self._elev_wall = _FeetBox()
        self._elev_wall.setFixedWidth(72)
        self._elev_wall.setToolTip('Wall height. 0 uses the building ceiling.')
        self._cmb_elev_story.currentIndexChanged.connect(self._on_elev_story_changed)
        self._elev_floor.editingFinished.connect(self._on_elev_changed)
        self._elev_wall.editingFinished.connect(self._on_elev_changed)
        self._grp_elev = _grp(
            'Elevation', self._cmb_elev_story, self._elev_floor, self._elev_wall)
        lay.addWidget(self._grp_elev)
        self._cmb_plan_floor = QComboBox()
        self._cmb_plan_floor.addItem('All floors')
        from items import index_to_story as _idx_to_story
        for i, lab in enumerate(_STORY_LABELS):
            self._cmb_plan_floor.addItem(lab, _idx_to_story(i))
        self._cmb_plan_floor.setFixedWidth(110)
        self._cmb_plan_floor.setToolTip(
            'Floors shown on the plan. All floors keeps every storey visible '
            'and a repeat click cycles a stack; a single floor hides the '
            'others and is preferred at the click point.')
        self._cmb_plan_floor.currentIndexChanged.connect(self._on_plan_floor_changed)
        self._grp_plan_floor = _grp('Show', self._cmb_plan_floor)
        lay.addWidget(self._grp_plan_floor)
        lay.addWidget(_sep())

        # Selection actions
        bsa  = _rbtn('Select All',  'Select all items  (Ctrl+A)')
        bsl  = _rbtn('All Lines',   'Select all lines')
        bdel = _rbtn('Delete',      'Delete the selected items  (Del)')
        bsa.clicked.connect(self._select_all)
        bsl.clicked.connect(self._select_all_lines)
        bdel.clicked.connect(self._delete_selected)
        bgr  = _rbtn('Group',   'Group selected items  (Ctrl+G)')
        bung = _rbtn('Ungroup', 'Ungroup selected group (Ctrl+Shift+G)')
        bgr.clicked.connect(self._group_selected)
        bung.clicked.connect(self._ungroup_selected)
        lay.addWidget(_grp('Selection', bsa, bsl, bdel, bgr, bung))
        lay.addWidget(_sep())

        # Align group — 2×4 grid of compact buttons
        _AM = [
            ('← L',  'Align Left edges',           'left'),
            ('↔ H',  'Center on vertical axis',     'center_h'),
            ('R →',  'Align Right edges',           'right'),
            ('Even ↔', 'Distribute Horizontally (even gaps)', 'dist_h'),
            ('↑ T',  'Align Top edges',             'top'),
            ('↕ V',  'Center on horizontal axis',   'center_v'),
            ('B ↓',  'Align Bottom edges',          'bottom'),
            ('Even ↕', 'Distribute Vertically (even gaps)',   'dist_v'),
        ]
        agw = QWidget()
        agl = QVBoxLayout(agw); agl.setSpacing(2); agl.setContentsMargins(4, 2, 4, 1)
        ar1 = QHBoxLayout(); ar1.setSpacing(2)
        ar2 = QHBoxLayout(); ar2.setSpacing(2)
        for i, (lbl, tip, mode) in enumerate(_AM):
            b = _rbtn(lbl, tip); b.setMinimumWidth(34)
            b.clicked.connect(lambda _, m=mode: self._align_items(m))
            (ar1 if i < 4 else ar2).addWidget(b)
        agl.addLayout(ar1); agl.addLayout(ar2)
        albl = QLabel('Align'); albl.setObjectName('grp_lbl')
        albl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        agl.addWidget(albl)
        lay.addWidget(agw)

        # Active Layer
        self._layer_combo = QComboBox()
        self._layer_combo.setFixedWidth(130)
        self._layer_combo.addItem('Layer 0')
        self._layer_combo.currentIndexChanged.connect(
            lambda idx: self._canvas.set_active_layer(idx))
        lay.addWidget(_grp('Active Layer', self._layer_combo))
        lay.addStretch()
        return w

    # ── Page tab ──────────────────────────────────────────────────────────────

    def _build_page_tab(self) -> QWidget:
        w   = QWidget()
        lay = QHBoxLayout(w)
        lay.setSpacing(0)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        # Paper size
        self._cmb_paper = QComboBox()
        for name, *_ in _PAPER_SIZES:
            self._cmb_paper.addItem(name)
        self._cmb_paper.setFixedWidth(172)
        # Signal connected below after orient buttons exist

        # Orientation
        self._btn_port = _rbtn('Portrait',  'Portrait',  checkable=True)
        self._btn_land = _rbtn('Landscape', 'Landscape', checkable=True)
        self._btn_port.setChecked(True)
        og = QButtonGroup(self)
        og.setExclusive(True)
        og.addButton(self._btn_port)
        og.addButton(self._btn_land)
        self._btn_port.toggled.connect(self._on_orient_changed)

        # Connect paper combo now that orient buttons exist
        self._cmb_paper.currentIndexChanged.connect(self._on_paper_changed)

        lay.addWidget(_grp('Paper Size', self._cmb_paper))
        lay.addWidget(_grp('Orientation', self._btn_port, self._btn_land))
        lay.addWidget(_sep())

        # Drawing scale
        self._cmb_scale = QComboBox()
        for name, _ in _SCALE_OPTIONS:
            self._cmb_scale.addItem(name)
        self._cmb_scale.setFixedWidth(185)
        self._cmb_scale.currentIndexChanged.connect(self._on_scale_changed)
        lay.addWidget(_grp('Drawing Scale', self._cmb_scale))
        lay.addWidget(_sep())

        # Display toggles
        self._btn_rulers = _rbtn('Rulers',       'Show/hide rulers',        checkable=True)
        self._btn_pgrid  = _rbtn('Grid',          'Show/hide grid',          checkable=True)
        self._btn_pbnd   = _rbtn('Page Boundary', 'Show/hide page boundary', checkable=True)
        self._btn_psnap  = _rbtn('Snap',          'Enable/disable snap',     checkable=True)
        for b in (self._btn_rulers, self._btn_pgrid, self._btn_psnap):
            b.setChecked(True)
        self._btn_pbnd.setChecked(False)
        self._btn_rulers.toggled.connect(self._on_rulers_toggled)
        self._btn_pgrid.toggled.connect(self._set_grid_visible)
        self._btn_pbnd.toggled.connect(self._canvas.set_show_page_boundary)
        self._btn_psnap.toggled.connect(self._on_snap_toggle)
        lay.addWidget(_grp('Display',
                           self._btn_rulers, self._btn_pgrid,
                           self._btn_pbnd,   self._btn_psnap))
        lay.addWidget(_sep())
        bprint = _rbtn('🖨️ Print', 'Print drawing  (Ctrl+P)')
        bprev  = _rbtn('Preview',  'Print preview')
        bprint.clicked.connect(self._act_print)
        bprev.clicked.connect(self._act_print_preview)
        lay.addWidget(_grp('Print', bprint, bprev))
        lay.addStretch()
        return w

    # ── Canvas area (rulers + grid layout) ───────────────────────────────────

    def _build_canvas_area(self):
        container = QWidget()
        grid      = QGridLayout(container)
        grid.setSpacing(0)
        grid.setContentsMargins(0, 0, 0, 0)

        self._ruler_corner = QWidget()
        self._ruler_corner.setFixedSize(RULER_W, RULER_W)
        self._ruler_corner.setStyleSheet(
            'background:#0a0a0a;border-right:1px solid #2a2a2a;border-bottom:1px solid #2a2a2a;')

        self._h_ruler = HRuler(self._canvas, container)
        self._v_ruler = VRuler(self._canvas, container)

        grid.addWidget(self._ruler_corner, 0, 0)
        grid.addWidget(self._h_ruler,      0, 1)
        grid.addWidget(self._v_ruler,      1, 0)
        grid.addWidget(self._canvas,       1, 1)
        grid.setRowStretch(1, 1)
        grid.setColumnStretch(1, 1)

        self.setCentralWidget(container)
        self._build_roof_pitch_overlay()

    def _build_roof_pitch_overlay(self):
        """Compact on-drawing pitch & rotate bar anchored near a selected RoofItem."""
        ov = QFrame(self._canvas.viewport())
        ov.setObjectName('roof_pitch_overlay')
        ov.setStyleSheet(
            'QFrame#roof_pitch_overlay { background: rgba(20, 20, 24, 235); '
            'border: 1px solid #c85a14; border-radius: 4px; }'
            'QLabel { color: #f0b050; font-size: 8pt; font-weight: bold; background: transparent; }'
            'QDoubleSpinBox { background: #111; color: #fff; border: 1px solid #555; '
            'border-radius: 3px; padding: 1px 4px; font-size: 8.5pt; }'
            'QPushButton { background: #262626; color: #eee; border: 1px solid #555; '
            'border-radius: 3px; padding: 2px 6px; font-size: 8pt; }'
            'QPushButton:hover { background: #3a2414; border-color: #c85a14; }'
        )
        hl = QHBoxLayout(ov)
        hl.setContentsMargins(6, 3, 6, 3)
        hl.setSpacing(5)
        self._roof_overlay_lbl = QLabel('Roof:')
        self._roof_overlay_pitch = QDoubleSpinBox()
        self._roof_overlay_pitch.setRange(0.0, 24.0)
        self._roof_overlay_pitch.setDecimals(1)
        self._roof_overlay_pitch.setSingleStep(0.5)
        self._roof_overlay_pitch.setSuffix('/12')
        self._roof_overlay_pitch.setKeyboardTracking(False)
        self._roof_overlay_pitch.setFixedWidth(74)
        self._roof_overlay_pitch.setToolTip(
            'Adjust roof section pitch directly on the drawing (synced with Properties).')
        self._roof_overlay_pitch.valueChanged.connect(self._on_overlay_roof_pitch_changed)
        self._roof_overlay_rot = QPushButton('↻ 90°')
        self._roof_overlay_rot.setToolTip('Rotate roof section 90° (shortcut: R)')
        self._roof_overlay_rot.clicked.connect(self._rotate_selected_roof_section)
        hl.addWidget(self._roof_overlay_lbl)
        hl.addWidget(self._roof_overlay_pitch)
        hl.addWidget(self._roof_overlay_rot)
        ov.adjustSize()
        ov.setVisible(False)
        self._roof_pitch_overlay = ov

    def _toggle_elements_dock_float(self):
        dock = getattr(self, '_elements_dock', None)
        if dock is None:
            return
        if dock.isFloating():
            dock.redock()
        else:
            dock.undock()

    # ── Left presets dock ─────────────────────────────────────────────────────

    def _build_presets_dock(self):
        dock = _PanelDock('Elements', self, Qt.DockWidgetArea.LeftDockWidgetArea)
        dock.setObjectName('elements_dock')
        dock.setMinimumWidth(185)
        dock.setMaximumWidth(240)
        dock._docked_max_w = 240
        self._elements_dock = dock

        _CMB_CSS = """
            QComboBox {
                background: #141414;
                color: #e6e6e6;
                border: 1px solid #333;
                border-radius: 3px;
                padding: 4px 8px;
                font-size: 8.5pt;
                font-family: 'Segoe UI';
            }
            QComboBox:hover { border-color: #555; background: #1a1a1a; }
            QComboBox::drop-down { border: none; width: 18px; }
            QComboBox QAbstractItemView {
                background: #111;
                color: #e6e6e6;
                selection-background-color: #c85a14;
                border: 1px solid #333;
                outline: none;
            }
        """
        _LBL_CSS = ('color: #888; font-size: 7.5pt; font-style: italic; '
                    'padding: 0px; margin-top: 8px; background: transparent;')

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            'QScrollArea { border: none; background: #0d0d0d; } '
            'QWidget#presets_body { background: #0d0d0d; }')

        body = QWidget()
        body.setObjectName('presets_body')
        vl = QVBoxLayout(body)
        vl.setSpacing(4)
        vl.setContentsMargins(10, 10, 10, 10)
        vl.setAlignment(Qt.AlignmentFlag.AlignTop)

        def _grp(label: str, items: list, on_activate) -> QComboBox:
            lbl = QLabel(label)
            lbl.setStyleSheet(_LBL_CSS)
            cmb = QComboBox()
            cmb.addItems(items)
            cmb.setStyleSheet(_CMB_CSS)
            cmb.activated.connect(on_activate)
            vl.addWidget(lbl)
            vl.addWidget(cmb)
            return cmb

        # One size control for whichever draw tool is on. The Design tab
        # shows the same choice. Fixtures stay in this panel.
        self._el_size_host = QWidget()
        size_col = QVBoxLayout(self._el_size_host)
        size_col.setContentsMargins(0, 4, 0, 4)
        size_col.setSpacing(4)
        self._el_size_lbl = QLabel('Size')
        self._el_size_lbl.setStyleSheet(_LBL_CSS)
        self._el_size_combo = QComboBox()
        self._el_size_combo.setStyleSheet(_CMB_CSS)
        self._el_size_combo.activated.connect(self._on_elements_size)
        size_col.addWidget(self._el_size_lbl)
        size_col.addWidget(self._el_size_combo)
        self._el_size_host.setVisible(False)
        vl.addWidget(self._el_size_host)

        # ── Roof Sections (Preset Shapes + Optional Snap Toggle) ─────────────
        from roof_sections import ROOF_SECTION_PRESETS
        sep_rf = QFrame()
        sep_rf.setStyleSheet('background: #222; min-height: 2px; max-height: 2px;'
                             ' margin: 4px 0px 2px 0px;')
        vl.addWidget(sep_rf)

        hdr_rf = QLabel('  Roof Sections')
        hdr_rf.setStyleSheet(
            'color: #f0b050; font-size: 9pt; font-weight: bold;'
            ' font-family: "Segoe UI"; padding: 4px 6px 2px 6px;'
            ' background: transparent;'
        )
        vl.addWidget(hdr_rf)

        _RF_BTN_CSS = """
            QPushButton {
                background: #141414; color: #e6e6e6;
                border: 1px solid #333; border-radius: 3px;
                padding: 5px 4px; font-size: 8pt; text-align: center;
            }
            QPushButton:hover   { background: #222; border-color: #c85a14; }
            QPushButton:pressed { background: #111; }
            QPushButton:checked { background: #2a1a0e; border-color: #c85a14;
                                  color: #ffd27d; font-weight: bold; }
        """
        rf_grid = QGridLayout()
        rf_grid.setSpacing(4)
        rf_grid.setContentsMargins(0, 2, 0, 2)
        self._roof_section_btns: dict[str, QPushButton] = {}
        for idx_p, preset in enumerate(ROOF_SECTION_PRESETS):
            btn = QPushButton(preset['short'])
            btn.setCheckable(True)
            btn.setToolTip(preset['tooltip'])
            btn.setStyleSheet(_RF_BTN_CSS)
            key_p = preset['key']
            btn.clicked.connect(lambda _chk=False, k=key_p: self._activate_roof_section_preset(k))
            rf_grid.addWidget(btn, idx_p // 2, idx_p % 2)
            self._roof_section_btns[key_p] = btn
        vl.addLayout(rf_grid)

        self._chk_roof_snap = QCheckBox('Snap roof sections')
        self._chk_roof_snap.setChecked(True)
        self._chk_roof_snap.setToolTip(
            'When ON, roof section edges & corners snap to walls, room edges, '
            'and neighboring roof sections. Turn OFF to place and resize freely.')
        self._chk_roof_snap.setStyleSheet(
            'QCheckBox { color: #ccc; font-size: 8pt; padding: 3px 2px; background: transparent; }')
        self._chk_roof_snap.toggled.connect(self._on_roof_snap_toggled)
        vl.addWidget(self._chk_roof_snap)

        # ── Fixture / Symbol Library ──────────────────────────────────────────
        sep = QFrame()
        sep.setStyleSheet('background: #222; min-height: 2px; max-height: 2px;'
                          ' margin: 6px 0px 2px 0px;')
        vl.addWidget(sep)

        hdr_fix = QLabel('  Fixtures & Symbols')
        hdr_fix.setStyleSheet(
            'color: #cccccc; font-size: 9pt; font-weight: bold;'
            ' font-family: "Segoe UI"; padding: 4px 6px 2px 6px;'
            ' background: transparent;'
        )
        vl.addWidget(hdr_fix)

        self._fixture_panel = FixturePanel()
        vl.addWidget(self._fixture_panel)

        def _on_fixture_selected(key: str):
            from items import is_cased_catalog_key, cased_width_from_catalog
            self._canvas._fixture_type = key
            if is_cased_catalog_key(key):
                self._canvas._opening_kind = 'cased'
                self._canvas._door_width = cased_width_from_catalog(
                    key, self._canvas._door_width)
            else:
                self._canvas._opening_kind = 'door'
            self._set_tool(TOOL_FIXTURE)

        self._fixture_panel.fixture_selected.connect(_on_fixture_selected)

        vl.addStretch()

        # ── Tool shortcuts bar ────────────────────────────────────────────────
        _BTN_CSS = """
            QPushButton {
                background: #141414; color: #e6e6e6;
                border: 1px solid #333; border-radius: 3px;
                padding: 5px 4px; font-size: 8pt;
            }
            QPushButton:hover   { background: #222; border-color: #555; }
            QPushButton:pressed { background: #111; }
            QPushButton:checked { background: #2a1a0e; border-color: #c85a14;
                                  font-weight: bold; }
        """
        tool_row = QHBoxLayout()
        tool_row.setSpacing(4)
        btn_sel = QPushButton('\u2196  Select')
        btn_pan = QPushButton('\u270b  Pan')
        btn_sel.setCheckable(True)
        btn_pan.setCheckable(True)
        btn_sel.setChecked(True)
        for b in (btn_sel, btn_pan):
            b.setStyleSheet(_BTN_CSS)
        def _set_sel():
            btn_sel.setChecked(True); btn_pan.setChecked(False)
            self._set_tool(TOOL_SELECT)
        def _set_pan():
            btn_pan.setChecked(True); btn_sel.setChecked(False)
            self._set_tool(TOOL_PAN)
        btn_sel.clicked.connect(_set_sel)
        btn_pan.clicked.connect(_set_pan)
        tool_row.addWidget(btn_sel)
        tool_row.addWidget(btn_pan)
        vl.addLayout(tool_row)
        self._preset_btn_sel = btn_sel
        self._preset_btn_pan = btn_pan

        scroll.setWidget(body)
        dock.setWidget(scroll)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)

    # ── Properties dock ───────────────────────────────────────────────────────

    def _build_properties_dock(self):
        dock = _PanelDock('Properties', self, Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setMinimumWidth(190)
        dock.setMaximumWidth(260)
        dock.setMinimumHeight(280)

        def _sep_h():
            s = QFrame(); s.setFrameShape(QFrame.Shape.HLine)
            s.setStyleSheet('color:#333333; margin:0;'); return s   # CP-UI-058

        def _sec(text):
            lbl = QLabel(f'<b>{text}</b>')
            lbl.setStyleSheet('color:#ff8833; font-size:8pt; margin-top:4px;')  # CP-UI-074
            return lbl

        def _dbl(lo=-9999.0, hi=9999.0, dec=2, suf=''):
            sb = QDoubleSpinBox(); sb.setRange(lo, hi)
            sb.setDecimals(dec); sb.setSuffix(suf)
            sb.setFixedWidth(108); return sb

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        pw  = QWidget()
        pvl = QVBoxLayout(pw)
        pvl.setContentsMargins(6, 6, 6, 6)
        pvl.setSpacing(4)
        pvl.setAlignment(Qt.AlignmentFlag.AlignTop)

        # — Info label —
        self._prop_info = QLabel('No selection')
        self._prop_info.setWordWrap(True)
        self._prop_info.setFont(QFont('Segoe UI', 9))   # CP-UI-074: the UI font
        pvl.addWidget(self._prop_info)
        pvl.addWidget(_sep_h())

        # — Position —
        self._prop_pos_frame = QFrame()
        pf = QVBoxLayout(self._prop_pos_frame)
        pf.setContentsMargins(0, 0, 0, 0); pf.setSpacing(3)
        pf.addWidget(_sec('Position'))
        pfm = QFormLayout(); pfm.setSpacing(3)
        self._prop_x = _FeetBox()
        self._prop_y = _FeetBox()
        pfm.addRow('X:', self._prop_x)
        pfm.addRow('Y:', self._prop_y)
        # CP-UI-039: walls and lines show their start point (above) and end.
        self._prop_pos_form = pfm
        self._prop_end_lbl = QLabel('')
        pfm.addRow('End:', self._prop_end_lbl)
        pfm.setRowVisible(self._prop_end_lbl, False)
        pf.addLayout(pfm)
        pvl.addWidget(self._prop_pos_frame)

        # — Size —
        self._prop_size_frame = QFrame()
        sf = QVBoxLayout(self._prop_size_frame)
        sf.setContentsMargins(0, 0, 0, 0); sf.setSpacing(3)
        sf.addWidget(_sec('Size'))
        sfm = QFormLayout(); sfm.setSpacing(3)
        self._prop_w = _FeetBox()
        self._prop_h = _FeetBox()
        sfm.addRow('W:', self._prop_w)
        sfm.addRow('H:', self._prop_h)
        sf.addLayout(sfm)
        pvl.addWidget(self._prop_size_frame)

        # — Cased opening —
        self._prop_cased_frame = QFrame()
        cf = QVBoxLayout(self._prop_cased_frame)
        cf.setContentsMargins(0, 0, 0, 0)
        cf.setSpacing(3)
        cf.addWidget(_sec('Cased opening'))
        self._prop_show_header = QCheckBox('Show header')
        self._prop_show_header.setChecked(True)
        cf.addWidget(self._prop_show_header)
        self._prop_cased_thick = QLabel('')
        self._prop_cased_thick.setWordWrap(True)
        cf.addWidget(self._prop_cased_thick)
        pvl.addWidget(self._prop_cased_frame)

        # — Wall host: a door or window that follows its wall (port item 1) —
        self._port_prop_frames = []
        self._prop_host_frame = QFrame()
        hfl = QVBoxLayout(self._prop_host_frame)
        hfl.setContentsMargins(0, 0, 0, 0)
        hfl.setSpacing(3)
        hfl.addWidget(_sec('Wall host'))
        self._prop_host_info = QLabel('')
        self._prop_host_info.setWordWrap(True)
        hfl.addWidget(self._prop_host_info)
        hform = QFormLayout()
        hform.setSpacing(3)
        self._prop_host_offset = _FeetBox()
        self._prop_host_offset.setToolTip(
            'Distance from the start of the wall (or room edge) to the near edge of the '
            'opening. Type a distance to slide it along the wall; dragging works too. '
            'Grayed out when the opening is not on a wall.')
        # Tudor walk bug 6: a box that cannot take an edit looks it (it read as editable).
        self._prop_host_offset.setStyleSheet(
            'QLineEdit:disabled{color:#7a7a7a;background:#2b2b2b;border:1px solid #3a3a3a;}')
        hform.addRow('Offset:', self._prop_host_offset)
        hfl.addLayout(hform)
        self._prop_host_detach = QPushButton('Detach from wall')
        self._prop_host_detach.setToolTip(
            'Stop following the wall. The opening stays where it is.')
        hfl.addWidget(self._prop_host_detach)
        pvl.addWidget(self._prop_host_frame)
        self._port_prop_frames.append(self._prop_host_frame)

        # — Door style / swing / direction (port item 6) —
        from door_styles import DOOR_STYLES as _DS2, SWINGS as _SW, DIRECTIONS as _DR
        self._prop_dstyle_frame = QFrame()
        dsl = QVBoxLayout(self._prop_dstyle_frame)
        dsl.setContentsMargins(0, 0, 0, 0)
        dsl.setSpacing(3)
        dsl.addWidget(_sec('Door style'))
        dsf = QFormLayout()
        dsf.setSpacing(3)
        self._prop_dstyle_form = dsf
        self._prop_dstyle = QComboBox()
        for _k, _lab in _DS2.items():
            self._prop_dstyle.addItem(_lab, _k)
        self._prop_dswing = QComboBox()
        for _k, _lab in _SW.items():
            self._prop_dswing.addItem(_lab, _k)
        self._prop_ddir = QComboBox()
        for _k, _lab in _DR.items():
            self._prop_ddir.addItem(_lab, _k)
        for _c in (self._prop_dstyle, self._prop_dswing, self._prop_ddir):
            _c.setFixedWidth(170)
        self._prop_dstyle.setToolTip('Style only. The door size stays as set.')
        # Barndo walk bug 6: door type in Properties (same list as the Door tool).
        from door_styles import DOOR_TYPES as _DT2
        self._prop_dtype = QComboBox()
        for _k, _lab in _DT2.items():
            self._prop_dtype.addItem(_lab, _k)
        self._prop_dtype.setFixedWidth(170)
        self._prop_dtype.setToolTip('Single, double, sliding, pocket, bifold or overhead.')
        dsf.addRow('Type:', self._prop_dtype)
        self._prop_dswing_lbl = QLabel('Swing:')
        self._prop_ddir_lbl = QLabel('Opens:')
        dsf.addRow('Style:', self._prop_dstyle)
        dsf.addRow(self._prop_dswing_lbl, self._prop_dswing)
        dsf.addRow(self._prop_ddir_lbl, self._prop_ddir)
        # BUG-6f760a3-3: overhead doors can be shown rolled up in 3D (saved in the drawing)
        self._prop_dopen = QSpinBox()
        self._prop_dopen.setRange(0, 100)
        self._prop_dopen.setSuffix(' %')
        self._prop_dopen.setFixedWidth(170)
        self._prop_dopen.setKeyboardTracking(False)
        self._prop_dopen.setToolTip('Overhead doors only: how far the door is rolled up in 3D. '
                                    '0 % closed, 100 % fully open.')
        self._prop_dopen_lbl = QLabel('Open:')
        dsf.addRow(self._prop_dopen_lbl, self._prop_dopen)
        dsl.addLayout(dsf)
        pvl.addWidget(self._prop_dstyle_frame)
        self._port_prop_frames.append(self._prop_dstyle_frame)

        # — Window: type and sill height (Lake house walk N4) —
        from items import WINDOW_TYPES as _WT_P
        self._prop_win_frame = QFrame()
        wnl = QVBoxLayout(self._prop_win_frame)
        wnl.setContentsMargins(0, 0, 0, 0)
        wnl.setSpacing(3)
        wnl.addWidget(_sec('Window'))
        wnf = QFormLayout()
        wnf.setSpacing(3)
        self._prop_wtype = QComboBox()
        for _k, _lab in _WT_P:
            self._prop_wtype.addItem(_lab, _k)
        self._prop_wtype.setToolTip('Window type (the same list as Style…).')
        wnf.addRow('Type:', self._prop_wtype)
        self._prop_wsill = _FeetBox()
        self._prop_wsill.set_zero_text('Auto')
        self._prop_wsill.set_limits(0.0, PROP_MAX_WALL_HEIGHT_IN, 'Sill height')
        # Colonial walk bug 3: sills are said in inches, so a bare 30 is 30 in (2'-6"),
        # never 30 ft; feet still work typed with a foot mark (2' 6").
        self._prop_wsill._bare_inches = True
        self._prop_wsill.setToolTip('Sill height above the floor, in inches (30 = 2\'-6"; '
                                    'type 2\' 6" for feet). Auto puts the head at '
                                    '6\'-8" (or 18 in over the window). The window has to '
                                    'fit under the top of its wall. 3D and the plan use it; '
                                    'it is saved in the drawing.')
        wnf.addRow('Sill:', self._prop_wsill)
        self._prop_wsill_hint = QLabel('')
        self._prop_wsill_hint.setStyleSheet('color:#9a9a9a; font-size:8pt;')
        self._prop_wsill_hint.setWordWrap(True)
        wnf.addRow(self._prop_wsill_hint)
        wnl.addLayout(wnf)
        pvl.addWidget(self._prop_win_frame)
        self._port_prop_frames.append(self._prop_win_frame)
        self._prop_wtype.activated.connect(self._prop_commit_window_type)
        self._prop_wsill.editingFinished.connect(self._prop_commit_window_sill)

        # — Exterior access: stairs / porch / deck / awning (plan, 3D and estimate) —
        from door_access_panel import DoorAccessPanel
        self._prop_dacc_frame = QFrame()
        dal = QVBoxLayout(self._prop_dacc_frame)
        dal.setContentsMargins(0, 0, 0, 0)
        dal.setSpacing(3)
        dal.addWidget(_sec('Exterior access'))
        self._prop_dacc_panel = DoorAccessPanel()
        dal.addWidget(self._prop_dacc_panel)
        pvl.addWidget(self._prop_dacc_frame)
        self._port_prop_frames.append(self._prop_dacc_frame)

        # — Wall finish: thickness / color / cladding (port item 4) —
        from metal_palette import METAL_COLORS as _MC
        self._prop_wfin_frame = QFrame()
        wfl = QVBoxLayout(self._prop_wfin_frame)
        wfl.setContentsMargins(0, 0, 0, 0)
        wfl.setSpacing(3)
        wfl.addWidget(_sec('Wall finish'))
        self._prop_wfin_form = QFormLayout()
        self._prop_wfin_form.setSpacing(3)
        self._prop_wthick = QDoubleSpinBox()
        self._prop_wthick.setRange(1.5, 24.0)
        self._prop_wthick.setSingleStep(0.5)
        self._prop_wthick.setDecimals(1)
        self._prop_wthick.setSuffix('"')
        self._prop_wthick.setSpecialValueText('Wall type')
        self._prop_wthick.setFixedWidth(170)
        self._prop_wthick.setToolTip(
            'Thickness of this wall only. Lowest setting uses the wall type.')
        self._prop_wcolor = QComboBox()
        self._prop_wcolor.addItem('Wall type color', None)
        for _name, _hex in _MC:
            _pm = QPixmap(14, 14)
            _pm.fill(QColor(_hex))
            self._prop_wcolor.addItem(QIcon(_pm), _name, _hex)
        self._prop_wcolor.setFixedWidth(170)
        self._prop_wclad = QComboBox()
        self._prop_wclad.setFixedWidth(170)
        self._fill_cladding_combo()
        self._prop_wfin_form.addRow('Thickness:', self._prop_wthick)
        self._prop_wfin_form.addRow('Color:', self._prop_wcolor)
        self._prop_wfin_form.addRow('Cladding:', self._prop_wclad)
        # Wainscot (port item 5): metal panel or stone veneer along the base.
        from metal_palette import WAINSCOT_TYPES as _WT, STONE_STYLES as _SS
        self._prop_wwain = QComboBox()
        for _k, _lab in _WT.items():
            self._prop_wwain.addItem(_lab, _k)
        self._prop_wwain.setFixedWidth(170)
        self._prop_wwain_h = QDoubleSpinBox()
        self._prop_wwain_h.setRange(6.0, 180.0)
        self._prop_wwain_h.setSingleStep(1.0)
        self._prop_wwain_h.setDecimals(0)
        self._prop_wwain_h.setSuffix('"')
        self._prop_wwain_h.setValue(36.0)
        self._prop_wwain_h.setFixedWidth(170)
        self._prop_wwain_h.setToolTip('Wainscot height from the bottom of the wall.')
        self._prop_wwain_c = QComboBox()
        self._prop_wwain_c.addItem('Same as wall', None)
        for _name, _hex in _MC:
            _pm = QPixmap(14, 14)
            _pm.fill(QColor(_hex))
            self._prop_wwain_c.addItem(QIcon(_pm), _name, _hex)
        self._prop_wwain_c.setFixedWidth(170)
        self._prop_wstone = QComboBox()
        self._prop_wstone.addItem('Not set', None)
        for _k, _lab in _SS.items():
            self._prop_wstone.addItem(_lab, _k)
        self._prop_wstone.setFixedWidth(170)
        self._prop_wwain_h_lbl = QLabel('Wainscot ht:')
        self._prop_wwain_c_lbl = QLabel('Wainscot color:')
        self._prop_wstone_lbl = QLabel('Stone:')
        self._prop_wfin_form.addRow('Wainscot:', self._prop_wwain)
        self._prop_wfin_form.addRow(self._prop_wwain_h_lbl, self._prop_wwain_h)
        self._prop_wfin_form.addRow(self._prop_wwain_c_lbl, self._prop_wwain_c)
        self._prop_wfin_form.addRow(self._prop_wstone_lbl, self._prop_wstone)
        wfl.addLayout(self._prop_wfin_form)
        pvl.addWidget(self._prop_wfin_frame)
        self._port_prop_frames.append(self._prop_wfin_frame)

        # — Joist fill spacing / direction (CP-UI-042) —
        self._prop_joist_frame = QFrame()
        jfl = QVBoxLayout(self._prop_joist_frame)
        jfl.setContentsMargins(0, 0, 0, 0)
        jfl.setSpacing(3)
        jfl.addWidget(_sec('Joists'))
        jform = QFormLayout()
        jform.setSpacing(3)
        self._prop_jspacing = QComboBox()
        for _sp in (12.0, 16.0, 19.2, 24.0):
            self._prop_jspacing.addItem(f'{_sp:g}" on center', _sp)
        self._prop_jdir = QComboBox()
        self._prop_jdir.addItem('Left to right', 'h')
        self._prop_jdir.addItem('Top to bottom', 'v')
        jform.addRow('Spacing:', self._prop_jspacing)
        jform.addRow('Run:', self._prop_jdir)
        jfl.addLayout(jform)
        pvl.addWidget(self._prop_joist_frame)
        self._port_prop_frames.append(self._prop_joist_frame)
        self._prop_jspacing.currentIndexChanged.connect(self._prop_commit_joist)
        self._prop_jdir.currentIndexChanged.connect(self._prop_commit_joist)

        # — Roof pitch (one room, or one drawn roof) —
        self._prop_pitch_frame = QFrame()
        pif = QVBoxLayout(self._prop_pitch_frame)
        pif.setContentsMargins(0, 0, 0, 0); pif.setSpacing(3)
        pif.addWidget(_sec('Roof'))
        pifm = QFormLayout(); pifm.setSpacing(3)
        self._prop_pitch = QComboBox()
        self._prop_pitch.setFixedWidth(148)
        self._prop_pitch.addItem('Same as building')
        for n in range(1, 13):   # CP-UI-041: every pitch 1/12-12/12
            self._prop_pitch.addItem(f'{n}/12')
        self._prop_pitch.setToolTip(
            'Same as building follows the pitch on the estimator.')
        pifm.addRow('Pitch:', self._prop_pitch)
        self._prop_roof_pitch_spin = QDoubleSpinBox()
        self._prop_roof_pitch_spin.setRange(0.0, 24.0)
        self._prop_roof_pitch_spin.setDecimals(1)
        self._prop_roof_pitch_spin.setSingleStep(0.5)
        self._prop_roof_pitch_spin.setSuffix('/12')
        self._prop_roof_pitch_spin.setKeyboardTracking(False)
        self._prop_roof_pitch_spin.setFixedWidth(148)
        self._prop_roof_pitch_spin.setToolTip(
            'Exact pitch for the selected roof section (0-24/12). Synced with on-drawing input.')
        self._prop_roof_pitch_spin.valueChanged.connect(self._on_prop_roof_pitch_spin_changed)
        self._prop_roof_pitch_spin_lbl = QLabel('Exact pitch:')
        pifm.addRow(self._prop_roof_pitch_spin_lbl, self._prop_roof_pitch_spin)
        self._prop_roof_pitch_spin.setVisible(False)
        self._prop_roof_pitch_spin_lbl.setVisible(False)
        # Tudor walk gap: a room's own ridge direction (a cross gable from the Room tool).
        self._prop_room_ridge = QComboBox()
        self._prop_room_ridge.setFixedWidth(148)
        for _lab, _key in (('Auto', None), ('Left-right (E-W)', 'x'), ('Top-bottom (N-S)', 'y')):
            self._prop_room_ridge.addItem(_lab, _key)
        self._prop_room_ridge.setToolTip(
            'Which way this room\'s roof ridge runs. Auto follows the house. A room on an '
            'eave wall set the other way gets its own gable (a cross gable, as on a Tudor) '
            'that runs back into the main roof; a room covering a whole wing turns that '
            'wing\'s ridge.')
        self._prop_room_ridge_lbl = QLabel('Ridge:')
        pifm.addRow(self._prop_room_ridge_lbl, self._prop_room_ridge)
        self._prop_room_ridge.activated.connect(self._prop_commit_ridge)
        # Lake house walk carry-over 4: a flat roof shows no pitch (it read 4/12).
        self._prop_pitch_flat = QLabel('Flat (low slope, no pitch)')
        self._prop_pitch_flat.setStyleSheet('color:#cfcfcf;')
        self._prop_pitch_flat.setToolTip('A flat roof has no pitch. Pick another roof '
                                         'style to set one.')
        self._prop_pitch_flat.setVisible(False)
        pifm.addRow(self._prop_pitch_flat)
        self._prop_pitch_form = pifm
        self._prop_ceiling = QComboBox()
        self._prop_ceiling.setFixedWidth(148)
        self._prop_ceiling.addItems(['Flat', 'Cathedral'])
        self._prop_ceiling.setCurrentText('Flat')
        self._prop_ceiling.setToolTip(
            'Ceiling for this room. Flat is the usual ceiling under an attic. '
            'Cathedral follows the roof slope.')
        self._prop_ceiling_lbl = QLabel('Ceiling:')
        pifm.addRow(self._prop_ceiling_lbl, self._prop_ceiling)
        pif.addLayout(pifm)
        pvl.addWidget(self._prop_pitch_frame)

        # — Elevation (room floor, wall height, roof plate and peak) —
        self._prop_elev_frame = QFrame()
        evl = QVBoxLayout(self._prop_elev_frame)
        evl.setContentsMargins(0, 0, 0, 0)
        evl.setSpacing(3)
        evl.addWidget(_sec('Elevation'))
        evf = QFormLayout()
        evf.setSpacing(3)
        evf.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        # A row that does not fit the panel puts its field under the label instead of
        # pushing the panel wider than the dock (the right side was cut off).
        evf.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self._prop_story = QComboBox()
        self._prop_story.setFixedWidth(148)
        from items import STORY_LABELS as _STORY_LABELS_PROP
        self._prop_story.addItems(list(_STORY_LABELS_PROP))
        self._prop_elev = _FeetBox()
        self._prop_elev_lbl = QLabel('Floor:')
        self._prop_elev_h = _FeetBox()
        self._prop_elev_h_lbl = QLabel('Height:')
        evf.addRow('Story:', self._prop_story)
        evf.addRow(self._prop_elev_lbl, self._prop_elev)
        # Lake house walk N9: an upper floor says what it stands on (Auto follows it).
        self._prop_floor_hint = QLabel('')
        self._prop_floor_hint.setWordWrap(True)
        self._prop_floor_hint.setStyleSheet('color:#9a9a9a; font-size:8pt;')
        self._prop_floor_hint.setVisible(False)
        evf.addRow(self._prop_floor_hint)
        self._prop_deck_height = QLineEdit()
        self._prop_deck_height.setFixedWidth(108)
        self._prop_deck_height.setPlaceholderText(_DECK_HEIGHT_HINT)
        self._prop_deck_height.setToolTip(
            'Walking-surface height above grade for a deck or porch. '
            + _DECK_HEIGHT_HINT + '. Leave blank if unknown.')
        self._prop_deck_height_lbl = QLabel('Deck height:')
        evf.addRow(self._prop_deck_height_lbl, self._prop_deck_height)
        # Deck feature: Kind and deck options
        self._prop_kind = QComboBox()
        self._prop_kind.addItems(['Room', 'Deck', 'Porch', 'Patio', 'Garage'])
        self._prop_kind.setToolTip('Room, Deck, Porch, Patio or Garage. Garage is an enclosed, '
                                   'unheated room on a 4 in slab with garage walls '
                                   f'({GARAGE_DEFAULT_FT} ft default) and an overhead door.')
        self._prop_kind_lbl = QLabel('Kind:')
        evf.addRow(self._prop_kind_lbl, self._prop_kind)
        self._prop_deck_opts = {}
        for _key, _lbl, _vals in (
                ('joist_dir', 'Joists:', ['auto', 'x', 'y']),
                ('joist_spacing', 'Spacing:', ['16', '12', '24']),
                ('decking', 'Decking:', ['5/4 wood', '2x', 'composite']),
                ('decking_dir', 'Boards:', ['perp', 'diagonal']),
                ('attachment', 'Attach:', ['auto', 'attached', 'freestanding']),
                # Hillside walk want 1 (the stair side rule is unchanged).
                ('rail_material', 'Railing:', ['vinyl', 'wood', 'composite', 'aluminum', 'cable']),
                ('stairs_to_grade', 'Stairs:', ['auto', 'none'])):
            _c = QComboBox()
            _c.addItems(_vals)
            # Cape Cod walk want 4: short labels and combos that shrink to the panel, so
            # Railing and Stairs show at the default Properties width.
            _c.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            _c.setMinimumContentsLength(6)
            _c.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            _c.setToolTip({'joist_dir': 'Joist direction', 'joist_spacing': 'Joist spacing (in)',
                           'decking_dir': 'Decking direction', 'attachment': 'Ledger attachment',
                           'rail_material': 'Railing material',
                           'stairs_to_grade': 'Stairs to grade'}.get(_key, _lbl.rstrip(':')))
            _l = QLabel(_lbl)
            evf.addRow(_l, _c)
            self._prop_deck_opts[_key] = (_l, _c)
            _c.activated.connect(lambda _i, k=_key: self._prop_commit_deck_opt(k))
        self._prop_kind.activated.connect(lambda _i: self._prop_commit_kind())
        # Deck cover (awning / pergola): the same setting as the 3D right-click menu.
        import deck_cover as _dcv
        self._prop_deck_cover = QComboBox()
        for _lab, _st, _rf in _dcv.CHOICES:
            self._prop_deck_cover.addItem(_lab)
        self._prop_deck_cover.setToolTip(
            'Awning or pergola over decks drawn against the house. Same setting as the '
            '3D right-click Deck cover menu; listed in the estimate.')
        # Cape Cod walk want 4: the long cover names made this the widest field and
        # pushed Railing / Stairs past the right edge of the panel.
        self._prop_deck_cover.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._prop_deck_cover.setMinimumContentsLength(8)
        self._prop_deck_cover.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._prop_deck_cover_lbl = QLabel('Cover:')
        evf.addRow(self._prop_deck_cover_lbl, self._prop_deck_cover)
        self._prop_deck_cover.activated.connect(self._prop_commit_deck_cover)
        # Room wall height preset (the Height field below holds the number)
        self._prop_room_preset = QComboBox()
        self._prop_room_preset.addItem('Custom / as typed', None)
        self._prop_room_preset.addItem('House walls (Auto)', 0.0)
        for _ft_ in GARAGE_HEIGHTS_FT:
            self._prop_room_preset.addItem(
                f'Garage {_ft_} ft' + ('  (default)' if _ft_ == GARAGE_DEFAULT_FT else ''),
                float(_ft_ * 12))
        self._prop_room_preset.setToolTip(
            f'Wall height for this room. Garage sets {GARAGE_HEIGHTS_FT[0]}-{GARAGE_HEIGHTS_FT[-1]} ft '
            f'walls ({GARAGE_DEFAULT_FT} ft default); the '
            '3D walls and the take-off follow the room, no Wall tool needed.')
        self._prop_room_preset_lbl = QLabel('Walls:')
        evf.addRow(self._prop_room_preset_lbl, self._prop_room_preset)
        self._prop_room_preset.activated.connect(lambda _i: self._prop_commit_room_preset())
        evl.addLayout(evf)
        self._prop_h_row = QWidget()
        hform = QFormLayout(self._prop_h_row)
        hform.setContentsMargins(0, 0, 0, 0)
        hform.setSpacing(3)
        hform.addRow(self._prop_elev_h_lbl, self._prop_elev_h)
        evl.addWidget(self._prop_h_row)
        self._prop_ridge_row = QWidget()
        rform = QFormLayout(self._prop_ridge_row)
        rform.setContentsMargins(0, 0, 0, 0)
        rform.setSpacing(3)
        self._prop_ridge = QComboBox()
        self._prop_ridge.setFixedWidth(148)
        self._prop_ridge.addItems(['Span the width', 'Span the depth'])
        self._prop_ridge.setToolTip(
            'Span the depth runs the ridge along the front wall.')
        self._prop_ridge_at = _FeetBox()
        self._prop_ridge_at.setToolTip(
            'Distance from the front eave to the ridge. 0 keeps the ridge '
            'centered. Past the far edge, the slope keeps going to that ridge.')
        self._prop_overhang = _FeetBox()
        self._prop_overhang.setToolTip('Eave overhang. 0 uses the building overhang.')
        # CP-UI-039: say what 0 means instead of showing 0".
        self._prop_elev_h.set_zero_text('Auto')
        self._prop_ridge_at.set_zero_text('Centered')
        self._prop_overhang.set_zero_text('Auto')
        # S3: sane limits; an entry outside them is refused and the stored value comes back.
        self._prop_overhang.set_limits(0.0, PROP_MAX_OVERHANG_IN, 'Roof overhang')
        self._prop_elev.set_limits(0.0, PROP_MAX_ELEV_IN, 'Base / floor / plate height')
        self._prop_elev_h.set_limits(0.0, PROP_MAX_WALL_HEIGHT_IN, 'Height')
        self._prop_ridge_at.set_limits(0.0, None, 'Ridge position')
        self._prop_w.set_limits(0.0, PROP_MAX_SIZE_IN, 'Size')
        self._prop_h.set_limits(0.0, PROP_MAX_SIZE_IN, 'Size')
        self._prop_x.set_limits(-PROP_MAX_POS_IN, PROP_MAX_POS_IN, 'Position')
        self._prop_y.set_limits(-PROP_MAX_POS_IN, PROP_MAX_POS_IN, 'Position')
        # Cape Cod walk bug 10 / want 1: this piece's roof style, and want 5: dormer.
        self._prop_roof_style = QComboBox()
        self._prop_roof_style.setFixedWidth(148)
        self._prop_roof_style.addItem('Same as building', '')
        for _k, _l in ROOF_STYLE_CHOICES:
            self._prop_roof_style.addItem(_l.split(' (')[0], _k)
        self._prop_roof_style.addItem('Valley Triangle', 'valley_triangle')
        self._prop_roof_style.addItem('Dutch Gable', 'dutch_gable')
        self._prop_roof_style.setToolTip(
            'Roof style of this piece. Same as building follows the Building '
            'properties / House toolbar Roof style.')
        self._prop_roof_dormer = QCheckBox('Dormer')
        self._prop_roof_dormer.setToolTip(
            'Build this piece as a gable dormer (front wall with a window, cheeks and its '
            'own little roof) on the roof under it.')
        rform.addRow('Roof:', self._prop_roof_style)
        rform.addRow('', self._prop_roof_dormer)
        rform.addRow('Ridge:', self._prop_ridge)
        rform.addRow('Ridge at:', self._prop_ridge_at)
        rform.addRow('Overhang:', self._prop_overhang)
        _rf_act_row = QHBoxLayout()
        _rf_act_row.setSpacing(4)
        self._prop_roof_rotate_btn = QPushButton('↻ Rotate 90°')
        self._prop_roof_rotate_btn.setToolTip('Rotate roof section 90° (shortcut: R)')
        self._prop_roof_rotate_btn.clicked.connect(self._rotate_selected_roof_section)
        self._prop_roof_delete_btn = QPushButton('Delete')
        self._prop_roof_delete_btn.setToolTip('Delete selected roof section (shortcut: Del)')
        self._prop_roof_delete_btn.clicked.connect(self._canvas.delete_selected)
        _rf_act_row.addWidget(self._prop_roof_rotate_btn)
        _rf_act_row.addWidget(self._prop_roof_delete_btn)
        rform.addRow('', _rf_act_row)
        evl.addWidget(self._prop_ridge_row)
        pvl.addWidget(self._prop_elev_frame)

        # — Rotation —
        self._prop_rotation_frame = QFrame()
        rotf = QVBoxLayout(self._prop_rotation_frame)
        rotf.setContentsMargins(0, 0, 0, 0); rotf.setSpacing(3)
        rotf.addWidget(_sec('Rotation'))
        rotfm = QFormLayout(); rotfm.setSpacing(3)
        self._prop_rotation = _dbl(lo=-360.0, hi=360.0, dec=1, suf='°')
        self._prop_rotation.setSingleStep(15.0)
        rotfm.addRow('Angle:', self._prop_rotation)
        rotf.addLayout(rotfm)
        pvl.addWidget(self._prop_rotation_frame)

        # — Line length —
        self._prop_line_frame = QFrame()
        lf = QVBoxLayout(self._prop_line_frame)
        lf.setContentsMargins(0, 0, 0, 0); lf.setSpacing(3)
        lf.addWidget(_sec('Line'))
        lfm = QFormLayout(); lfm.setSpacing(3)
        self._prop_line_length = QLineEdit()
        self._prop_line_length.setFixedWidth(108)
        self._prop_line_length.setPlaceholderText("e.g. 10' 6\"")
        lfm.addRow('Length:', self._prop_line_length)
        lf.addLayout(lfm)
        pvl.addWidget(self._prop_line_frame)

        # — Wall bearing —
        self._prop_bearing_frame = QFrame()
        bf = QVBoxLayout(self._prop_bearing_frame)
        bf.setContentsMargins(0, 0, 0, 0); bf.setSpacing(3)
        bf.addWidget(_sec('Wall'))
        self._prop_bearing = QCheckBox('Load-bearing')
        self._prop_bearing.setTristate(True)
        self._prop_bearing.setToolTip(
            'Partial = let the estimator decide from the plan. '
            'Checked = bearing. Unchecked = non-bearing.')
        bf.addWidget(self._prop_bearing)
        pvl.addWidget(self._prop_bearing_frame)

        # — Text —
        self._prop_text_frame = QFrame()
        tf = QVBoxLayout(self._prop_text_frame)
        tf.setContentsMargins(0, 0, 0, 0); tf.setSpacing(3)
        tf.addWidget(_sec('Text'))
        tfm = QFormLayout(); tfm.setSpacing(3)
        self._prop_text_edit = QLineEdit()
        self._prop_font_size = _dbl(lo=4, hi=200, dec=0, suf=' pt')
        tfm.addRow('Content:',   self._prop_text_edit)
        tfm.addRow('Font size:', self._prop_font_size)
        tf.addLayout(tfm)
        pvl.addWidget(self._prop_text_frame)

        pvl.addWidget(_sep_h())
        self._btn_style = QPushButton('Style…')
        self._btn_style.setToolTip('Change color / style (Shape, Line, Text)')
        self._btn_style.clicked.connect(self._act_style_dialog)
        pvl.addWidget(self._btn_style)
        self._btn_lock = QPushButton('Lock')
        self._btn_lock.setToolTip('Lock selected items so they cannot be moved')
        self._btn_lock.clicked.connect(self._prop_commit_lock)
        pvl.addWidget(self._btn_lock)
        # Hillside walk (want 3): Building picks with nothing selected - siding (same
        # pick as the 3D window), stone accent and walkout lot; saved with the plan.
        from viewer3d import SIDING_STYLES as _VSS, WALKOUT_CHOICES as _WOC
        self._prop_bldg_frame = QFrame()
        bfl = QVBoxLayout(self._prop_bldg_frame)
        bfl.setContentsMargins(0, 0, 0, 0); bfl.setSpacing(3)
        bfl.addWidget(_sec('Building'))
        bfm = QFormLayout(); bfm.setSpacing(3)
        self._prop_bldg_form = bfm
        self._prop_bldg_siding = QComboBox()
        for _st in _VSS:
            self._prop_bldg_siding.addItem(_st['label'], _st['id'])
        self._prop_bldg_siding.setToolTip(
            'Outside wall siding for the whole building. Same pick as the 3D window '
            'Siding list; an estimator siding with this look is used for the takeoff.')
        self._prop_bldg_stone = QComboBox()
        for _k, _l in STONE_ACCENTS:
            self._prop_bldg_stone.addItem(_l, _k)
        self._prop_bldg_stone.setToolTip(
            'Stone wainscot is the Materials wainscot in stone veneer (priced). '
            'Lower-level stone dresses exposed basement / walkout walls in 3D.')
        self._prop_bldg_walkout = QComboBox()
        for _k, _l in _WOC:
            self._prop_bldg_walkout.addItem(_l, _k)
        self._prop_bldg_walkout.setToolTip(
            'Sloped lot for drawn basement rooms: the grade falls to the basement '
            'floor on this side so the walkout walls show in 3D. None = level lot.')
        self._prop_bldg_roof = QComboBox()
        for _k, _l in ROOF_STYLE_CHOICES:
            self._prop_bldg_roof.addItem(_l, _k)
        self._prop_bldg_roof.setToolTip(
            'Roof style for the whole building, saved with the plan. Gable and Hip also '
            'set the Materials roof style; Shed and Flat are low-slope roofs; L and T '
            'plans get a roof per wing.')
        self._prop_bldg_roof.activated.connect(
            lambda i: (self._set_plan_roof_style(self._prop_bldg_roof.itemData(i)),
                       self._clear_piece_roof_styles()))
        from viewer3d import ROOF_MATERIAL_CHOICES as _RMC
        self._prop_bldg_roof_mat = QComboBox()
        for _k, _l in _RMC:
            self._prop_bldg_roof_mat.addItem(_l, _k)
        self._prop_bldg_roof_mat.setToolTip(
            'Roof material for main, garage, wing and dormer roofs. Saved with the plan.')
        self._prop_bldg_roof_mat.activated.connect(
            lambda i: self._set_plan_roof_material(self._prop_bldg_roof_mat.itemData(i)))
        bfm.addRow('Roof style:', self._prop_bldg_roof)
        bfm.addRow('Roof material:', self._prop_bldg_roof_mat)
        bfm.addRow('Siding:', self._prop_bldg_siding)
        bfm.addRow('Stone accent:', self._prop_bldg_stone)
        bfm.addRow('Walkout:', self._prop_bldg_walkout)
        # A-frame walk bug 8: a window wall (glass gable end) on the front or both gables.
        from viewer3d import GLASS_GABLE_CHOICES as _GGC
        self._prop_bldg_glass = QComboBox()
        for _k, _l in _GGC:
            self._prop_bldg_glass.addItem(_l, _k)
        self._prop_bldg_glass.setToolTip(
            'Window wall: the gable triangle over the walls is glass with mullions (an '
            'A-frame or gable roof). Front gable is the gable facing the front (a front cross '
            'gable too); when the front is a long eave wall it is the gable end nearest the '
            'entry door. Both gables are the two ends of the main roof.')
        self._prop_bldg_glass.activated.connect(
            lambda i: self._set_plan_glass_gable(self._prop_bldg_glass.itemData(i)))
        bfm.addRow('Glass gable:', self._prop_bldg_glass)
        bfl.addLayout(bfm)
        pvl.addWidget(self._prop_bldg_frame)
        self._prop_bldg_frame.setVisible(False)
        self._prop_bldg_siding.activated.connect(
            lambda i: self._siding_from_3d(self._prop_bldg_siding.itemData(i)))
        self._prop_bldg_stone.activated.connect(
            lambda i: self._set_plan_stone_accent(self._prop_bldg_stone.itemData(i)))
        self._prop_bldg_walkout.activated.connect(
            lambda i: self._set_plan_walkout(self._prop_bldg_walkout.itemData(i)))
        pvl.addStretch()
        # CP-UI-066: every Properties form uses one label column width, so
        # the fields line up from section to section.
        _plabels = []
        for _f in pw.findChildren(QFormLayout):
            for _r in range(_f.rowCount()):
                _li = _f.itemAt(_r, QFormLayout.ItemRole.LabelRole)
                if _li is not None and _li.widget() is not None:
                    _plabels.append(_li.widget())
        if _plabels:
            _lw = min(120, max(l.sizeHint().width() for l in _plabels))
            for l in _plabels:
                l.setMinimumWidth(_lw)
        # Cape Cod walk want 4: fields keep their width as a cap but shrink with the panel,
        # so no field (deck Railing / Stairs) runs past the right edge at the default
        # Properties width (the panel never scrolls sideways).
        # Barndo walk bug 9: spin boxes too (the overhead door's Open % box was fixed at
        # 170 px and cut the Door style rows off at the default width), and every form
        # puts a field under its label when the row still cannot fit.
        from PySide6.QtWidgets import QAbstractSpinBox as _QASB
        for _fl in pw.findChildren(QFormLayout):
            _fl.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        for _w in pw.findChildren(QWidget):
            if not isinstance(_w, (QComboBox, QLineEdit, _QASB)):
                continue
            fw = _w.maximumWidth() if _w.minimumWidth() == _w.maximumWidth() else 0
            if isinstance(_w, QComboBox):
                _w.setSizeAdjustPolicy(
                    QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                _w.setMinimumContentsLength(min(_w.minimumContentsLength() or 6, 6))
            if 0 < fw < 1000:
                _w.setMinimumWidth(min(fw, 72))
                _w.setMaximumWidth(fw)
                _w.setSizePolicy(QSizePolicy.Policy.Expanding, _w.sizePolicy().verticalPolicy())

        # Lake house walk carry-over 2: the Door style rows put each field under its
        # label at the full panel width, so "Overhead garage door" (and the long type /
        # swing names) are never cut to "Overhead garag…" at the default width.
        self._prop_dstyle_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        for _c in (self._prop_dtype, self._prop_dstyle, self._prop_dswing, self._prop_ddir,
                   self._prop_dopen):
            _c.setMinimumWidth(0)
            _c.setMaximumWidth(16777215)
            _c.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            if isinstance(_c, QComboBox):
                _c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        scroll.setWidget(pw)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # CP-UI-021: Tab skips the frame
        self._prop_tab_commit = _TabCommitFilter(self)
        for _le in pw.findChildren(QLineEdit):
            _le.installEventFilter(self._prop_tab_commit)
        # Colonial walk bug 11: Ctrl+Z / Ctrl+Y in a number box is the plan's undo / redo.
        from PySide6.QtWidgets import QAbstractSpinBox as _QASB_U
        self._prop_undo_filter = _PropUndoFilter(self)
        for _le in pw.findChildren(QLineEdit):
            if isinstance(_le, _FeetBox) or isinstance(_le.parent(), _QASB_U):
                _le.installEventFilter(self._prop_undo_filter)
        tabs = QTabWidget()
        tabs.addTab(scroll, 'Properties')
        tabs.addTab(self._build_layers_page(), 'Layers')
        dock.setWidget(tabs)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self._properties_dock = dock

        # Wire commit signals
        self._prop_x.editingFinished.connect(self._prop_commit_xy)
        self._prop_y.editingFinished.connect(self._prop_commit_xy)
        self._prop_w.editingFinished.connect(self._prop_commit_wh)
        self._prop_h.editingFinished.connect(self._prop_commit_wh)
        self._prop_text_edit.editingFinished.connect(self._prop_commit_text)
        self._prop_font_size.editingFinished.connect(self._prop_commit_font)
        self._prop_line_length.editingFinished.connect(self._prop_commit_line_length)
        self._prop_rotation.editingFinished.connect(self._prop_commit_rotation)
        self._prop_pitch.currentIndexChanged.connect(self._prop_commit_pitch)
        self._prop_ceiling.currentIndexChanged.connect(self._prop_commit_ceiling)
        self._prop_story.currentIndexChanged.connect(self._prop_commit_elev)
        self._prop_elev.editingFinished.connect(self._prop_commit_elev)
        self._prop_elev_h.editingFinished.connect(self._prop_commit_elev)
        self._prop_deck_height.editingFinished.connect(self._prop_commit_deck_height)
        self._prop_ridge.currentIndexChanged.connect(self._prop_commit_elev)
        self._prop_roof_style.activated.connect(
            lambda i: self._set_roof_piece_attr(
                self._prop_selected_roofs(), 'roof_style',
                self._prop_roof_style.itemData(i) or '', 'Roof style'))
        self._prop_roof_dormer.clicked.connect(
            lambda on: self._set_roof_piece_attr(
                self._prop_selected_roofs(), 'dormer', bool(on), 'Dormer'))
        self._prop_ridge_at.editingFinished.connect(self._prop_commit_elev)
        self._prop_overhang.editingFinished.connect(self._prop_commit_elev)
        self._prop_show_header.toggled.connect(self._prop_commit_cased_header)
        self._prop_host_offset.editingFinished.connect(self._prop_commit_host_offset)
        self._prop_host_detach.clicked.connect(self._prop_host_detach_clicked)
        self._prop_dstyle.currentIndexChanged.connect(self._prop_commit_door_style)
        self._prop_dtype.currentIndexChanged.connect(self._prop_commit_door_type)
        self._prop_dswing.currentIndexChanged.connect(self._prop_commit_door_style)
        self._prop_ddir.currentIndexChanged.connect(self._prop_commit_door_style)
        self._prop_dopen.valueChanged.connect(self._prop_commit_door_open)
        self._prop_dacc_panel.changed.connect(self._prop_commit_door_access)
        self._prop_dacc_panel.action.connect(self._prop_door_access_button)
        self._canvas.door_access_requested.connect(self._door_access_action)
        self._prop_wthick.valueChanged.connect(self._prop_commit_wall_finish)
        self._prop_wcolor.currentIndexChanged.connect(self._prop_commit_wall_finish)
        self._prop_wclad.currentIndexChanged.connect(self._prop_commit_wall_finish)
        self._prop_wwain.currentIndexChanged.connect(self._prop_commit_wall_finish)
        self._prop_wwain_h.valueChanged.connect(self._prop_commit_wall_finish)
        self._prop_wwain_c.currentIndexChanged.connect(self._prop_commit_wall_finish)
        self._prop_wstone.currentIndexChanged.connect(self._prop_commit_wall_finish)
        self._prop_bearing.stateChanged.connect(self._prop_commit_bearing)

        # Initially hidden
        self._prop_pos_frame.setVisible(False)
        self._prop_size_frame.setVisible(False)
        self._prop_cased_frame.setVisible(False)
        self._hide_port_frames()
        self._prop_pitch_frame.setVisible(False)
        self._prop_elev_frame.setVisible(False)
        self._prop_text_frame.setVisible(False)
        self._prop_line_frame.setVisible(False)
        self._prop_bearing_frame.setVisible(False)
        self._prop_rotation_frame.setVisible(False)

    def _build_layers_page(self):
        """Layers share the Properties dock. Show, Lock, Add, and Rename."""
        w  = QWidget()
        vl = QVBoxLayout(w)
        vl.setContentsMargins(4, 4, 4, 4)
        vl.setSpacing(4)

        hbar = QHBoxLayout()
        hbar.setSpacing(4)
        self._btn_add_layer = QPushButton('Add')
        self._btn_ren_layer = QPushButton('Rename')
        self._btn_del_layer = QPushButton('Remove')
        self._btn_add_layer.setToolTip('Add a layer')
        self._btn_ren_layer.setToolTip('Rename the selected layer')
        self._btn_del_layer.setToolTip(
            'Remove the selected layer. Items on it move to Layer 0.')
        for b in (self._btn_add_layer, self._btn_ren_layer, self._btn_del_layer):
            b.setMinimumHeight(24)
        hbar.addWidget(self._btn_add_layer)
        hbar.addWidget(self._btn_ren_layer)
        hbar.addWidget(self._btn_del_layer)
        vl.addLayout(hbar)

        self._layer_tbl = QTableWidget(0, 3)
        self._layer_tbl.setHorizontalHeaderLabels(['Show', 'Lock', 'Name'])
        hh = self._layer_tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._layer_tbl.setColumnWidth(0, 52)
        self._layer_tbl.setColumnWidth(1, 48)
        self._layer_tbl.verticalHeader().hide()
        self._layer_tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._layer_tbl.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._layer_tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        vl.addWidget(self._layer_tbl)

        self._btn_add_layer.clicked.connect(self._act_add_layer)
        self._btn_del_layer.clicked.connect(self._act_del_layer)
        self._btn_ren_layer.clicked.connect(self._act_ren_layer)
        self._layer_tbl.currentCellChanged.connect(
            lambda row, col, prow, pcol: self._on_layer_row_changed(row))
        self._layer_tbl.itemChanged.connect(self._on_layer_item_changed)
        self._layer_tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._layer_tbl.customContextMenuRequested.connect(self._show_layers_context_menu)
        return w

    # ── Estimator dock ────────────────────────────────────────────────────────

    def _build_estimator_dock(self):
        from PySide6.QtWidgets import QCheckBox, QSpinBox, QSizePolicy
        dock = _EstimatorDock(
            'Estimator', self, Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setMinimumWidth(380)   # CP-UI-035: was 480; more canvas on laptops
        self._est_ready   = False   # gate auto-recalc until the dock is built
        self._est_loading = False   # True while a preset is being applied
        self._est_syncing = False   # True while drawing and panel copy each other
        self._est_settings_dirty = False  # Materials options changed since last save
        self._house_colors = {'siding_color': None, 'trim_color': None}  # t929u
        self._plan_bldg = dict(_PLAN_BLDG_DEFAULT)   # hillside walk: building picks
        self._est_rebuilding = False  # True while section rows are being replaced
        self._est_pending_section = None
        self._est_section_timer = QTimer(self)
        self._est_section_timer.setSingleShot(True)
        self._est_section_timer.setInterval(180)

        self._est_row_focus = _RoomFocusFilter(self)

        def _row(label_txt, widget, ww=280, wrap=False):
            row = QWidget()
            row.setObjectName('est_form_row')
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 1, 0, 1)
            hl.setSpacing(8)
            lb = QLabel(_est_plain(label_txt))
            lb.setObjectName('est_form_lbl')
            lb.setFixedWidth(104)
            if wrap:
                lb.setWordWrap(True)
            hl.addWidget(lb)
            widget.setMinimumHeight(26)
            widget.setSizePolicy(QSizePolicy.Policy.Expanding,
                                 QSizePolicy.Policy.Fixed)
            widget.setMaximumWidth(16777215)
            hl.addWidget(widget, 1)
            return row

        def _dsb(val, lo=0.0, hi=9999.0, step=0.5, dec=1, suffix=''):
            sb = QDoubleSpinBox()
            sb.setRange(lo, hi); sb.setValue(val)
            sb.setSingleStep(step); sb.setDecimals(dec)
            if suffix: sb.setSuffix(suffix)
            return sb

        def _combo(items, current=''):
            cb = QComboBox()
            cb.addItems(items)
            # Size from a short sample so a long preset name does not
            # force the dock wider than the page.
            cb.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(16)
            if current in items:
                cb.setCurrentText(current)
            return cb

        def _combo_data(pairs, current_data=None):
            cb = QComboBox()
            cb.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(16)
            for label, data in pairs:
                cb.addItem(label, data)
            if current_data is not None:
                idx = cb.findData(current_data)
                if idx >= 0:
                    cb.setCurrentIndex(idx)
            return cb

        def _chk(txt, checked=True):
            cb = QCheckBox(_est_plain(txt))
            cb.setChecked(checked)
            return cb

        def _section(title, expanded=False):
            return _EstGroup(_est_plain(title) if title else '')

        # Preset controls stay in the bar above every page.
        self._est_presets_on = QCheckBox('Presets')
        self._est_presets_on.setChecked(True)
        self._est_presets_on.setToolTip(
            'Turn presets on to load a ready-made building.\n'
            'Turn them off to work from the drawing and the sizes you enter.')
        self._est_presets_on.toggled.connect(self._est_set_presets_enabled)
        self._est_preset_cat = QComboBox()
        self._est_preset_cat.addItems([g[0] for g in _EST_PRESET_GROUPS])
        self._est_preset_cat.setToolTip('Choose a category of ready-made presets.')
        self._est_preset_sel = QComboBox()
        self._est_preset_sel.setToolTip('Pick a preset - its specs appear just below.')
        self._est_preset_desc = QLabel('')
        self._est_preset_desc.setWordWrap(True)
        self._est_preset_load_btn = QPushButton('Load')
        self._est_preset_load_btn.setObjectName('est_load')
        self._est_preset_load_btn.setToolTip(
            'Apply this preset, draw it on the canvas, and build the materials list.')
        self._est_preset_desc.setObjectName('est_hint')
        self._est_autodraw_plan = _chk('Draw on load', True)
        self._est_autodraw_plan.setToolTip(
            'When on, Load draws the selected building on the canvas and frames it.\n'
            'House and floor-plan presets draw the rooms.\n'
            'Turn off to load the settings without drawing.')
        self._est_preset_cat.currentIndexChanged.connect(self._est_on_preset_cat_changed)
        self._est_preset_sel.currentIndexChanged.connect(self._est_on_preset_sel_changed)
        self._est_preset_load_btn.clicked.connect(self._est_load_selected_preset)

        # Building type selector — drives which pages and rows are visible.
        self._est_bldg_type = _combo(_PROJECT_TYPE_LABELS, 'House - Single Story')
        _install_combo_text_aliases(self._est_bldg_type)
        self._est_type_row = _row('Project type', self._est_bldg_type)

        self._est_detect_btn = QPushButton('Detect from drawing')
        self._est_detect_btn.setObjectName('est_link')
        self._est_detect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._est_detect_btn.setToolTip(
            'Read the drawing again and fill the size rows below.\n'
            'After a preset is loaded this happens on its own: edit the\n'
            'plan, or edit width and length here, and both sides update together.')
        self._est_detect_btn.clicked.connect(self._est_detect_sections)

        self._est_sections_rows: list[dict] = []
        self._est_sections_vl = QVBoxLayout()
        self._est_sections_vl.setSpacing(4)
        self._est_sections_vl.setContentsMargins(0, 0, 0, 0)
        self._est_sections_wrap = QWidget()
        self._est_sections_wrap.setLayout(self._est_sections_vl)

        self._est_add_section_btn = QPushButton('Add room')
        self._est_add_section_btn.setObjectName('est_add')
        self._est_add_section_btn.setToolTip(
            'Add a size row. When a plan is already on the sheet, this draws\n'
            'another shell beside it.')
        self._est_add_section_btn.clicked.connect(self._est_on_add_section)

        # Seed with one default section
        self._est_add_section_row('Main', 20.0, 30.0)

        self._est_bldg_type.currentTextChanged.connect(self._est_on_type_changed)

        # Populate the preset list for the initial category.
        self._est_on_preset_cat_changed(0)

        # 🚪 Doors & Windows — real sizes drive headers + framing
        self._est_sec_dwin = _section('Schedule')
        self._est_door_size = QComboBox()
        self._est_door_size.addItems([s[0] for s in _DOOR_SIZES])
        self._est_door_size.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._est_door_size.setMinimumContentsLength(12)
        self._est_door_size.setCurrentIndex(3)          # 3'-0" entry
        self._est_door_size.setToolTip('Pick a door size, then click Add door.')
        door_add_btn = QPushButton('Add door')
        door_add_btn.setObjectName('est_add')
        door_add_btn.setToolTip('Add this door to the schedule. It is drawn on the plan.')
        door_add_btn.clicked.connect(self._est_add_door_from_combo)
        self._est_win_size = QComboBox()
        self._est_win_size.addItems([s[0] for s in _WINDOW_SIZES])
        self._est_win_size.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._est_win_size.setMinimumContentsLength(12)
        self._est_win_size.setCurrentIndex(2)           # 3'-0" × 4'-0"
        self._est_win_size.setToolTip('Pick a window size, then click Add window.')
        win_add_btn = QPushButton('Add window')
        win_add_btn.setObjectName('est_add')
        win_add_btn.setToolTip('Add this window to the schedule. It is drawn on the plan.')
        win_add_btn.clicked.connect(self._est_add_window_from_combo)
        door_line = QWidget()
        door_lay = QHBoxLayout(door_line)
        door_lay.setContentsMargins(0, 0, 0, 0)
        door_lay.setSpacing(8)
        door_lay.addWidget(self._est_door_size, 1)
        door_lay.addWidget(door_add_btn)
        win_line = QWidget()
        win_lay = QHBoxLayout(win_line)
        win_lay.setContentsMargins(0, 0, 0, 0)
        win_lay.setSpacing(8)
        win_lay.addWidget(self._est_win_size, 1)
        win_lay.addWidget(win_add_btn)
        self._est_sec_dwin.add_widget(door_line)
        self._est_sec_dwin.add_widget(win_line)
        self._est_openings_rows: list[dict] = []
        self._est_door_head = QLabel('Doors')
        self._est_door_head.setObjectName('est_sched_head')
        self._est_win_head = QLabel('Windows')
        self._est_win_head.setObjectName('est_sched_head')
        self._est_doors_vl = QVBoxLayout()
        self._est_doors_vl.setSpacing(4)
        self._est_doors_vl.setContentsMargins(0, 0, 0, 0)
        self._est_windows_vl = QVBoxLayout()
        self._est_windows_vl.setSpacing(4)
        self._est_windows_vl.setContentsMargins(0, 0, 0, 0)
        door_box = QWidget()
        door_box.setLayout(self._est_doors_vl)
        win_box = QWidget()
        win_box.setLayout(self._est_windows_vl)
        self._est_sec_dwin.add_widget(self._est_door_head)
        self._est_sec_dwin.add_widget(door_box)
        self._est_sec_dwin.add_widget(self._est_win_head)
        self._est_sec_dwin.add_widget(win_box)
        # Seed a sensible default schedule (≈ 2 doors / 4 windows).
        # Openings stay empty until a preset loads or the operator adds one.

        self._est_sec_substructure = _section('🏗️  Substructure')
        self._est_foundation = _combo(
            ['Posts (4x4)', 'Posts (6x6)', 'Footer & CMU Block',
             'Concrete Pad (Slab)', 'Poured Concrete Wall'],
            _EST_FOUNDATION_LABELS[_EST_FOUNDATION_WHEN_MISSING])   # B4-6: new projects set the house default
        self._est_post_sx   = _dsb(8.0, 1, 50, 0.5, 1, ' ft')
        self._est_post_sy   = _dsb(8.0, 1, 50, 0.5, 1, ' ft')
        self._est_post_ht   = _dsb(3.0, 1, 30, 0.5, 1, ' ft')
        self._est_crawl_ht  = _dsb(30.0, 18, 72, 6, 0, '"')
        self._est_joist_sz  = _combo(['2x6','2x8','2x10','2x12'], '2x10')
        self._est_floor_system = _combo_data([
            ('2x10 joists + 2x10 rim', '2x10'),
            ('2x10 joists @ 12" o.c. + 2x10 rim', '2x10_12'),
            ('2x12 joists + 2x12 rim', '2x12'),
            ('2x12 joists @ 12" o.c. + 2x12 rim', '2x12_12'),
            ('TJI / I-joist + 1-3/4" OSB rim', 'tji'),
            ('Engineered floor truss + 1-3/4" OSB rim', 'floor_truss'),
        ], '2x10')
        self._est_floor_system.setToolTip(
            'Crawlspace and upper floors. A 2x10 floor gets a 2x10 rim joist. '
            'A TJI or open-web floor truss gets a 1-3/4" OSB band board '
            'and 2x6 squash (smash) blocks at each bearing on the sill. '
            'A span over 8 ft still gets the cantilever.')
        self._est_fdn_row      = _row('🏗️  Foundation:',   self._est_foundation)
        self._est_concrete_supply = _combo_data([
            ('Auto', 'auto'),
            ('Ready-mix', 'ready_mix'),
            ('Bags', 'bags'),
        ], 'auto')
        self._est_concrete_supply.setToolTip(
            'Concrete: Auto / Ready-mix / Bags')
        self._est_truss_source = _combo_data([
            ('Manufactured', 'bought'),
            ('Site-built', 'site_built'),
        ], 'bought')
        self._est_truss_source.setToolTip(
            'Trusses: Manufactured / Site-built')
        self._est_concrete_supply_row = _row('🪣  Concrete:', self._est_concrete_supply)
        self._est_truss_source_row = _row('🔺  Trusses:', self._est_truss_source)
        self._est_wind_speed = QSpinBox()
        self._est_wind_speed.setRange(WIND_SPEED_MIN, WIND_SPEED_MAX)
        self._est_wind_speed.setValue(WIND_SPEED_DEFAULT)
        self._est_wind_speed.setSingleStep(5)
        self._est_wind_speed.setSuffix(' mph')
        self._est_wind_speed.setToolTip(WIND_TIP)
        self._est_wind_exposure = _combo_data([
            ('B', 'B'),
            ('C', 'C'),
            ('D', 'D'),
        ], WIND_EXPOSURE_DEFAULT)
        self._est_wind_exposure.setToolTip(WIND_TIP)
        self._est_lumber_species = _combo_data([
            ('SP #2', 'SP'),
            ('DF-L #2', 'DF-L'),
            ('HF #2', 'HF'),
            ('SPF #2', 'SPF'),
        ], LUMBER_SPECIES_DEFAULT)
        self._est_lumber_species.setToolTip(
            'Framing lumber species and grade used by the code checks.')
        self._est_wind_speed_row = _row('💨  Design wind:', self._est_wind_speed)
        self._est_wind_exposure_row = _row('💨  Wind exposure:', self._est_wind_exposure)
        self._est_ground_snow = QSpinBox()
        self._est_ground_snow.setRange(GROUND_SNOW_MIN, GROUND_SNOW_MAX)
        self._est_ground_snow.setValue(GROUND_SNOW_DEFAULT)
        self._est_ground_snow.setSingleStep(5)
        self._est_ground_snow.setSuffix(' psf')
        self._est_ground_snow.setToolTip(GROUND_SNOW_TIP)
        self._est_ground_snow_row = _row(
            'Ground snow load (psf):', self._est_ground_snow, wrap=True)
        self._est_ground_snow_lbl = self._est_ground_snow_row.findChild(
            QLabel, 'est_form_lbl')
        self._est_ground_snow_lbl.setToolTip(GROUND_SNOW_TIP)
        self._est_lumber_species_row = _row('🪵  Lumber species:', self._est_lumber_species)
        self._est_crawl_row    = _row('⬇️  Crawl space:',  self._est_crawl_ht)
        self._est_post_sx_row  = _row('↔️  Post space X:', self._est_post_sx)
        self._est_post_sy_row  = _row('↕️  Post space Y:', self._est_post_sy)
        self._est_post_ht_row  = _row('📏  Post height:',  self._est_post_ht)
        self._est_joist_sz_row = _row('🪵  Joist size:',    self._est_joist_sz)
        self._est_floor_system_row = _row('🪵  Floor system:', self._est_floor_system)
        self._est_sec_substructure.add_widget(self._est_fdn_row)
        self._est_sec_substructure.add_widget(self._est_concrete_supply_row)
        self._est_sec_substructure.add_widget(self._est_truss_source_row)
        self._est_sec_substructure.add_widget(self._est_wind_speed_row)
        self._est_sec_substructure.add_widget(self._est_wind_exposure_row)
        self._est_sec_substructure.add_widget(self._est_ground_snow_row)
        self._est_sec_substructure.add_widget(self._est_lumber_species_row)
        self._est_sec_substructure.add_widget(self._est_post_sx_row)
        self._est_sec_substructure.add_widget(self._est_post_sy_row)
        self._est_sec_substructure.add_widget(self._est_post_ht_row)
        self._est_sec_substructure.add_widget(self._est_crawl_row)
        self._est_sec_substructure.add_widget(self._est_joist_sz_row)
        self._est_sec_substructure.add_widget(self._est_floor_system_row)

        # ── Pole Barn settings (KY Ag/Commercial, IBC 2018 / KBC) ────────────
        self._est_sec_pb = _section('🏚️  Pole Barn  (KY)')
        # Column: buried timber or embedded steel — 6x6 min per KBC
        self._est_pb_col_size  = _combo(['6x6','6x8','8x8','8x10','W6x9 steel'],
                                        '6x6')
        # Column spacing: 8, 10, 12 ft typical; KBC allows up to 12 ft
        self._est_pb_col_sp    = _dsb(10.0, 6, 20, 2, 0, ' ft')
        # Column embedment depth (DEFAULT_FROST_DEPTH_IN floor; rule-of-thumb = building ht/5 + 2 ft)
        self._est_pb_col_embed = _dsb(4.0, 2, 8, 0.5, 1, ' ft')
        # Column height above grade
        self._est_pb_col_ht    = _dsb(12.0, 8, 30, 1, 0, ' ft')
        # Girt (horizontal siding nailer) spacing
        self._est_pb_girt_sp   = _combo(['24" o.c.', '36" o.c.', '48" o.c.', '60" o.c.'], '36" o.c.')
        # Truss/rafter spacing
        self._est_pb_truss_sp  = _combo(['4 ft', '8 ft', '10 ft', '12 ft'], '4 ft')
        # Purlin spacing (roof nailer)
        self._est_pb_purlin_sp = _combo(['24" o.c.', '36" o.c.'], '24" o.c.')
        # Roofing type for pole barn
        self._est_pb_roof_type = _combo(['Metal panels', 'Shingles'], 'Metal panels')
        # Siding type for pole barn
        self._est_pb_siding    = _combo(['Metal panels', 'Board & batten', 'LP SmartSide'],
                                        'Metal panels')
        # Per-building painted-metal colors (3D only; not used in takeoff).
        from metal_palette import (
            METAL_COLORS, DEFAULT_ROOF_COLOR, DEFAULT_WALL_COLOR, DEFAULT_TRIM_COLOR,
        )
        _color_pairs = list(METAL_COLORS)
        self._est_pb_roof_color = _combo_data(_color_pairs, DEFAULT_ROOF_COLOR)
        self._est_pb_wall_color = _combo_data(_color_pairs, DEFAULT_WALL_COLOR)
        self._est_pb_trim_color = _combo_data(_color_pairs, DEFAULT_TRIM_COLOR)
        self._est_pb_wainscot = _chk('Wainscot (two-tone metal)', False)
        self._est_pb_wainscot_ht = _dsb(3.0, 3, 6, 0.5, 1, ' ft')
        self._est_pb_wainscot_color = _combo_data(_color_pairs, DEFAULT_ROOF_COLOR)
        self._est_pb_roof_color.setToolTip(
            'Roof panel color for this building. Colors vary per structure.')
        self._est_pb_wall_color.setToolTip(
            'Wall panel color for this building. Colors vary per structure.')
        self._est_pb_trim_color.setToolTip(
            'Corner, rake, fascia, J-mold, rat guard, and wainscot-break trim color.')
        self._est_pb_wainscot.setToolTip(
            'Lower wall sheets in a second metal color, 3 to 6 ft high, with '
            'transition trim at the break. Off by default.')
        self._est_pb_wainscot_ht.setToolTip(
            'Wainscot height from grade. 3 ft default; 3 to 6 ft.')
        self._est_pb_wainscot_color.setToolTip(
            'Color of the lower wainscot metal panels. Independent of the wall color.')
        self._est_pb_wainscot.toggled.connect(self._est_sync_pb_wainscot_rows)
        # B3 GC 12:00: R905.1.2 exempts only detached, unconditioned barns.
        self._est_pb_attached_heated = _chk('Attached or heated', False)
        self._est_pb_attached_heated.setToolTip(
            'On when this pole barn is attached to a house or heated. With the '
            'ice barrier on and a shingle roof, it lists the ice barrier from '
            'the eave to 24 in inside the wall line (2024 IRC R905.1.2). Off by '
            'default: a detached, unheated barn is exempt.')
        # Concrete apron / skirt board
        self._est_pb_skirt     = _combo(['Pressure-treated skirt board',
                                         'Concrete grade beam', 'None'],
                                        'Pressure-treated skirt board')
        # Concrete floor slab (optional)
        self._est_pb_slab      = _combo(['Full concrete floor', 'Gravel floor', 'None'],
                                        'Gravel floor')
        self._est_pb_col_size_row  = _row('🪵  Column size:',    self._est_pb_col_size)
        self._est_pb_col_sp_row    = _row('↔️  Column spacing:', self._est_pb_col_sp)
        self._est_pb_col_embed_row = _row('⬇️  Embed depth:',    self._est_pb_col_embed)
        self._est_pb_col_ht_row    = _row('📏  Column height:',  self._est_pb_col_ht)
        self._est_pb_girt_sp_row   = _row('➖  Girt spacing:',   self._est_pb_girt_sp)
        self._est_pb_truss_sp_row  = _row('🔺  Truss spacing:',  self._est_pb_truss_sp)
        self._est_pb_purlin_sp_row = _row('➖  Purlin spacing:', self._est_pb_purlin_sp)
        self._est_pb_roof_row      = _row('🏠  Roof cladding:',  self._est_pb_roof_type)
        self._est_pb_siding_row    = _row('🧱  Wall cladding:',  self._est_pb_siding)
        self._est_pb_roof_color_row = _row('🎨  Roof color:',    self._est_pb_roof_color)
        self._est_pb_wall_color_row = _row('🎨  Wall color:',    self._est_pb_wall_color)
        self._est_pb_trim_color_row = _row('🎨  Trim color:',    self._est_pb_trim_color)
        self._est_pb_wainscot_row = _row('🎨  Wainscot:',       self._est_pb_wainscot)
        self._est_pb_attached_heated_row = _row('🔥  Attached / heated:',
                                                self._est_pb_attached_heated)
        self._est_pb_wainscot_ht_row = _row('📏  Wainscot height:', self._est_pb_wainscot_ht)
        self._est_pb_wainscot_color_row = _row('🎨  Wainscot color:', self._est_pb_wainscot_color)
        self._est_pb_skirt_row     = _row('🔲  Perimeter:',      self._est_pb_skirt)
        self._est_pb_slab_row      = _row('🪨  Floor:',          self._est_pb_slab)
        # Band board, hole diameter, and bags/hole: empty/0 = per supplier/PE.
        self._est_pb_band_size = QComboBox()
        self._est_pb_band_size.addItem('Per supplier/PE', '')
        for sz in ('2x8', '2x10', '2x12', '2x14'):
            self._est_pb_band_size.addItem(sz, sz)
        self._est_pb_band_size.setCurrentIndex(0)
        self._est_pb_band_size.setToolTip(
            'Skirt/band board size. Leave at Per supplier/PE unless the drawing specifies one.')
        self._est_pb_hole_dia = _dsb(0.0, 0, 36, 1, 1, ' in')
        self._est_pb_hole_dia.setSpecialValueText('Per supplier')   # CP-UI-069
        self._est_pb_hole_dia.setToolTip(
            'Auger hole diameter in inches. 0 means per supplier/PE.')
        self._est_pb_bags = _dsb(0.0, 0, 40, 1, 1, '')
        self._est_pb_bags.setSpecialValueText('Per supplier')       # CP-UI-069
        self._est_pb_bags.setToolTip(
            'Concrete bags per hole. 0 means per supplier/PE.')
        self._est_pb_band_row = _row('🪵  Band board:', self._est_pb_band_size)
        self._est_pb_hole_row = _row('⭕  Hole diameter:', self._est_pb_hole_dia)
        self._est_pb_bags_row = _row('🎒  Bags per hole:', self._est_pb_bags)
        for r in (self._est_pb_col_size_row, self._est_pb_col_sp_row,
                  self._est_pb_col_embed_row, self._est_pb_col_ht_row,
                  self._est_pb_girt_sp_row,   self._est_pb_truss_sp_row,
                  self._est_pb_purlin_sp_row, self._est_pb_roof_row,
                  self._est_pb_siding_row,    self._est_pb_roof_color_row,
                  self._est_pb_wall_color_row,self._est_pb_trim_color_row,
                  self._est_pb_wainscot_row,  self._est_pb_wainscot_ht_row,
                  self._est_pb_wainscot_color_row,
                  self._est_pb_attached_heated_row,
                  self._est_pb_skirt_row,
                  self._est_pb_slab_row,      self._est_pb_band_row,
                  self._est_pb_hole_row,      self._est_pb_bags_row):
            self._est_sec_pb.add_widget(r)
        self._est_sync_pb_wainscot_rows()

        # ── Open Structure settings (pergola / carport / gazebo / porch) ─────
        self._est_sec_os = _section('🏛️  Open Structure')
        self._est_os_post_size = _combo(['4x4', '6x6', '6x8', '8x8'], '6x6')
        self._est_os_post_ht   = _dsb(8.0, 6, 20, 0.5, 1, ' ft')
        self._est_os_post_sp   = _dsb(8.0, 4, 20, 1, 1, ' ft')
        self._est_os_beam      = _combo(['2x8', '2x10', '2x12'], '2x10')
        self._est_os_rafter    = _combo(['2x6', '2x8', '2x10'], '2x8')
        self._est_os_rafter_sp = _combo(['12" o.c.', '16" o.c.', '24" o.c.'], '16" o.c.')
        self._est_os_slat_sp   = _dsb(6.0, 2, 24, 1, 0, '"')
        self._est_os_roof      = _combo(['Open (slats)', 'Metal', 'Shingles',
                                         'Polycarbonate'], 'Open (slats)')
        self._est_os_post_size_row = _row('🪵  Post size:',    self._est_os_post_size)
        self._est_os_post_ht_row   = _row('📏  Post height:',  self._est_os_post_ht)
        self._est_os_post_sp_row   = _row('↔️  Post spacing:', self._est_os_post_sp)
        self._est_os_beam_row      = _row('🪵  Beam size:',    self._est_os_beam)
        self._est_os_rafter_row    = _row('🪵  Rafter size:',  self._est_os_rafter)
        self._est_os_rafter_sp_row = _row('↔️  Rafter space:', self._est_os_rafter_sp)
        self._est_os_slat_sp_row   = _row('➖  Slat spacing:', self._est_os_slat_sp)
        self._est_os_roof_row      = _row('🏠  Roof/top:',     self._est_os_roof)
        for r in (self._est_os_post_size_row, self._est_os_post_ht_row,
                  self._est_os_post_sp_row, self._est_os_beam_row,
                  self._est_os_rafter_row, self._est_os_rafter_sp_row,
                  self._est_os_slat_sp_row, self._est_os_roof_row):
            self._est_sec_os.add_widget(r)

        self._est_sec_decking = _section('🪵  Decking / Subfloor')
        self._est_deck_type  = _combo(['Deck boards','Plywood / OSB'], 'Deck boards')
        self._est_brd_width  = _dsb(5.5, 1, 12, 0.25, 2, '"')
        self._est_deck_type_row = _row('🪵  Surface type:', self._est_deck_type)
        self._est_brd_width_row = _row('📏  Board width:',  self._est_brd_width)
        self._est_sec_decking.add_widget(self._est_deck_type_row)
        self._est_sec_decking.add_widget(self._est_brd_width_row)

        self._est_sec_walls = _section('🧱  Wall / Rail Framing')
        self._est_surface_mode = _combo(list(_SURFACE_MODE_LABEL.values()), 'Walls')
        self._est_surface_mode.setToolTip(
            'Rails: a 2x4 on edge, cut tight between the posts, with the top of\n'
            'the board at 7" and at 36" above the deck. A 2x6 or 2x8 lies flat\n'
            'on the upper rail and breaks at a post center or a corner.\n'
            'Balusters are 2x2 pre-cut spindles at 4" or 5.5" on center.\n'
            'Plain Rails uses the 4" spacing.')
        self._est_rail_cap = _combo(['2x6 laid flat', '2x8 laid flat'], '2x6 laid flat')
        self._est_rail_cap.setToolTip(
            'Cap rail laid flat on the 36" 2x4. Ends break at the center of a\n'
            'post, or at a corner post.')
        self._est_stud_sp      = _combo(['16" o.c.','24" o.c.'], '16" o.c.')
        self._est_stud_sz      = _combo(['2x4','2x6'], '2x4')
        self._est_ceil_ht      = _dsb(8.0, 6, 20, 0.5, 1, ' ft')
        self._est_plates       = _combo(['Single (1)','Double (2)'], 'Double (2)')
        self._est_wall_insul   = _combo(['R-13', 'R-15'], 'R-13')
        self._est_wall_insul.setToolTip(
            'Exterior-wall batts. R-13 or high-density R-15 in a 2x4 cavity. '
            'Interior partitions are not insulated in this takeoff.')
        self._est_wall_mode_row  = _row('🔀  Mode:',          self._est_surface_mode)
        self._est_rail_cap_row   = _row('🪵  Cap rail:',      self._est_rail_cap)
        self._est_stud_sp_row   = _row('↔️  Stud spacing:',  self._est_stud_sp)
        self._est_stud_sz_row   = _row('🪵  Stud size:',     self._est_stud_sz)
        self._est_ceil_ht_row   = _row('⬆️  Ceiling ht:',    self._est_ceil_ht)
        self._est_plates_row    = _row('📑  Top plates:',    self._est_plates)
        self._est_wall_insul_row = _row('🧥  Wall insul:',   self._est_wall_insul)
        self._est_sec_walls.add_widget(self._est_wall_mode_row)
        self._est_sec_walls.add_widget(self._est_rail_cap_row)
        self._est_sec_walls.add_widget(self._est_stud_sp_row)
        self._est_surface_mode.currentTextChanged.connect(self._est_apply_wall_mode_rows)
        self._est_rail_cap_row.setVisible(False)
        self._est_sec_walls.add_widget(self._est_stud_sz_row)
        self._est_sec_walls.add_widget(self._est_ceil_ht_row)
        self._est_sec_walls.add_widget(self._est_plates_row)
        self._est_sec_walls.add_widget(self._est_wall_insul_row)

        self._est_sec_concrete = _section('🪨  Concrete & Footings')
        self._est_ftg_dia   = _combo(
            ['8"','10"','12"','14"','16"','18"','20"','22"','24"',
             '26"','28"','30"','32"','34"','36"','40"'], '12"')
        self._est_ftg_depth = _dsb(42, 12, 96, 6, 0, '"')
        self._est_ftg_dia_row   = _row('⭕  Footing dia:',   self._est_ftg_dia)
        self._est_ftg_depth_row = _row('⬇️  Footing depth:', self._est_ftg_depth)
        self._est_sec_concrete.add_widget(self._est_ftg_dia_row)
        self._est_sec_concrete.add_widget(self._est_ftg_depth_row)

        self._est_sec_roof = _section('🏠  Roof Framing')
        self._est_roof_system = _combo(['Trusses', 'Stick built'],
                                       'Trusses')
        self._est_roof_system.currentTextChanged.connect(self._est_on_roof_system_changed)
        self._est_truss_type = _combo(
            ['Fink (common)', 'King Post', 'Queen Post', 'Howe', 'Double Fink (WW)',
             'Scissor (vaulted)', 'Attic (room-in-attic)', 'Mono (single-slope)',
             'Gambrel (barn)', 'Hip'], 'Fink (common)')
        self._est_truss_sp = _combo(_TRUSS_SPACING_CHOICES, '24" o.c.')
        self._est_truss_sp.setToolTip(
            'Truss spacing on center. 48 in is 4 ft, the wide spacing a truss '
            'can be designed for.')
        self._est_pitch     = _combo(['3/12','4/12','5/12','6/12','8/12','12/12'], '4/12')
        self._est_rafter_overhang = QSpinBox()
        self._est_rafter_overhang.setRange(12, 96)
        # New drawings and the Roof page open at 1.5 ft (18 in), the
        # estimator default. 18 in is not a 1/2/3 ft preset, so the
        # combo shows Custom.
        self._est_rafter_overhang.setValue(RAFTER_OVERHANG_UI_INIT_IN)
        self._est_rafter_overhang.setSuffix('"')
        self._est_rafter_overhang.setToolTip(
            'Eave / soffit overhang in inches (manual eave_in). '
            'Presets: 1 ft, 2 ft, or 3 ft.')
        self._est_overhang_preset = QComboBox()
        self._est_overhang_preset.addItems(['1 ft', '2 ft', '3 ft', 'Custom'])
        self._est_overhang_preset.setCurrentText('Custom')
        self._est_overhang_preset.setToolTip(
            '1, 2 or 3 ft soffit, or Custom for a manual eave length.')
        self._est_rafter_sp = _combo(['12" o.c.','16" o.c.','19.2" o.c.','24" o.c.'], '16" o.c.')
        self._est_stick_style = _combo(['Gable', 'Hip'], 'Gable')
        self._est_stick_style.setToolTip(
            'Stick-built roof shape. Independent of the truss type, so a '
            'leftover Hip truss setting cannot turn a gable stick roof '
            'into a hip.')
        self._est_roof_system_row = _row('🏗️  Roof system:',   self._est_roof_system)
        self._est_truss_type_row  = _row('🔺  Truss type:',     self._est_truss_type)
        self._est_stick_style_row = _row('🏠  Stick roof:',    self._est_stick_style)
        self._est_truss_sp_row    = _row('🔺  Truss spacing:',  self._est_truss_sp)
        self._est_pitch_row    = _row('📐  Roof pitch:',     self._est_pitch)
        _oh_wrap = QWidget()
        _oh_lay = QHBoxLayout(_oh_wrap)
        _oh_lay.setContentsMargins(0, 0, 0, 0)
        _oh_lay.setSpacing(6)
        _oh_lay.addWidget(self._est_overhang_preset)
        _oh_lay.addWidget(self._est_rafter_overhang)
        self._est_overhang_row = _row('➡️  Eave overhang:',  _oh_wrap)
        self._est_overhang_preset.currentTextChanged.connect(self._est_on_overhang_preset)
        self._est_rafter_overhang.valueChanged.connect(
            lambda *_: self._est_sync_overhang_preset())
        self._est_rafter_row   = _row('🪵  Rafter spacing:', self._est_rafter_sp)
        self._est_cathedral = _chk('Cathedral ceiling (no ceiling joists)', False)
        self._est_cathedral.setToolTip(
            'Stick-built vaulted / cathedral roof: no ceiling joists or '
            'rafter ties. The ridge is listed as an engineered LVL; size '
            'by the LVL supplier or a licensed PE (IRC R802.3).')
        self._est_cathedral_row = _row('🏠  Cathedral:', self._est_cathedral)
        self._est_sec_roof.add_widget(self._est_roof_system_row)
        self._est_sec_roof.add_widget(self._est_truss_type_row)
        self._est_sec_roof.add_widget(self._est_stick_style_row)
        self._est_sec_roof.add_widget(self._est_truss_sp_row)
        self._est_sec_roof.add_widget(self._est_pitch_row)
        self._est_sec_roof.add_widget(self._est_overhang_row)
        self._est_sec_roof.add_widget(self._est_rafter_row)
        self._est_sec_roof.add_widget(self._est_cathedral_row)
        self._est_on_roof_system_changed(self._est_roof_system.currentText())

        self._est_sec_ky = _section('📘  Code: 2024 IRC')
        self._est_ky_snow  = _combo(['20 psf (central KY)','25 psf','30 psf'],
                                    '20 psf (central KY)')
        self._est_ky_soil  = _combo(['1500 psf (default)','2000 psf','3000 psf'],
                                    '1500 psf (default)')
        # B3 GC 14:53: 24 in minimum / default (owner); drop 12/18.
        self._est_ky_frost = _combo(['24" (minimum, default)', '30"',
                                     '36"', '42"'],
                                    '24" (minimum, default)')
        self._est_sec_ky.add_widget(_row('❄️  Ground snow:', self._est_ky_snow))
        self._est_sec_ky.add_widget(_row('🌍  Soil bearing:', self._est_ky_soil))
        self._est_sec_ky.add_widget(_row('❄️  Frost depth:',  self._est_ky_frost))
        self._sync_code_combos()

        self._est_sec_general = _section('⚙️  General')
        self._est_waste     = _dsb(10, 0, 50, 5, 0, '%')
        self._est_stock     = _combo(['8,10,12,16 ft','8,10,12,14,16 ft',
                                      '8,10,12,14,16,18,20 ft'],
                                     '8,10,12,14,16 ft')  # B3 GC 11:32 default
        self._est_sec_general.add_widget(_row('♻️  Waste factor:',  self._est_waste))
        self._est_sec_general.add_widget(_row('📦  Stock lengths:', self._est_stock))
        self._est_prefer_2ply_beams = _chk(
            'Prefer 2-ply beams (more posts)', False)
        self._est_prefer_2ply_beams.setToolTip(
            'Prefer 2-ply beams even when that means more posts. '
            'Default is off.')
        self._est_sec_general.add_widget(self._est_prefer_2ply_beams)

        self._est_sec_include = _section('Include')
        self._est_chk_substructure  = _chk('🪵  Substructure (joists/posts)', True)
        self._est_chk_decking       = _chk('🪵  Decking / subfloor',        True)
        self._est_chk_walls         = _chk('🧱  Wall / rail framing',       True)
        self._est_chk_hardware      = _chk('🔩  Structural hardware',       True)
        self._est_chk_concrete      = _chk('🪨  Concrete & footings',       True)
        self._est_chk_drywall       = _chk('🧱  Drywall (hang/tape/mud)',   True)
        self._est_chk_insulation    = _chk('🧥  Insulation (walls + attic)', True)
        self._est_chk_flooring      = _chk('🪵  Flooring',                  True)
        self._est_chk_doors_windows = _chk('🚪  Doors & windows',           True)
        self._est_chk_siding        = _chk('🏠  Exterior siding',           True)
        self._est_chk_roof          = _chk('🔺  Roof framing',              True)   # B4-13
        self._est_chk_roofing       = _chk('🏠  Roofing materials',         False)
        self._est_chk_roof_extras   = _chk('🌬️  Roof vents + ice & water shield', False)
        self._est_chk_roof_extras.setToolTip(
            'Roof vents and ice & water shield. Off for a house until the '
            'vent and ice-barrier rules are settled; on for a garage or shed.')
        self._est_chk_trim          = _chk('🖼️  Interior trim',             False)
        self._est_chk_finish        = _chk('🎨  Finish & paint',            False)
        self._est_chk_electrical    = _chk('⚡  Electrical rough-in',       False)
        self._est_chk_plumbing      = _chk('🚿  Plumbing rough-in',         False)
        self._est_chk_hvac          = _chk('❄️  HVAC rough-in',             False)
        self._est_chk_fixtures      = _chk('🚽  Fixtures (drawn items)',     True)
        include_host = QWidget()
        include_lay = _FlowLayout(include_host, 8)
        include_lay.setContentsMargins(0, 0, 0, 0)
        _include_checks = (
            self._est_chk_substructure, self._est_chk_decking,
            self._est_chk_walls, self._est_chk_hardware,
            self._est_chk_concrete,
            self._est_chk_drywall, self._est_chk_insulation,
            self._est_chk_flooring, self._est_chk_doors_windows,
            self._est_chk_siding, self._est_chk_roof,
            self._est_chk_roofing, self._est_chk_roof_extras,
            self._est_chk_trim, self._est_chk_finish, self._est_chk_electrical,
            self._est_chk_plumbing, self._est_chk_hvac,
            self._est_chk_fixtures)
        for chk in _include_checks:
            include_lay.addWidget(chk)
        self._est_sec_include.add_widget(include_host)

        self._est_sec_mat_types = _section('🎨  Material Types')
        self._est_flooring_type = _combo(['LVP', 'Tile', 'Carpet', 'Hardwood'], 'LVP')
        self._est_siding_type = _combo_data(
            [(_plain_hyphens(c['label']), c['id']) for c in SIDING_CHOICES], 'vinyl_lap4')
        for i, choice in enumerate(SIDING_CHOICES):
            self._est_siding_type.setItemData(
                i, choice['tip'], Qt.ItemDataRole.ToolTipRole)
        self._est_roofing_type = _combo(['Shingles', 'Metal'], 'Shingles')
        # One roof and one wall material for every project type (owner call
        # via CQ). The type-specific combos above/below stay as hidden state
        # and follow these, so the 3D spec and presets keep working.
        self._est_mat_syncing = False
        self._est_mat_default = None
        self._est_sec_material = _section('🎨  Roof & wall material')
        self._est_roof_material = _combo(['Shingles', 'Metal'], 'Shingles')
        self._est_roof_material.setToolTip(
            'Roof material for this project. Metal roof panels, ridge cap, '
            'closures and trim appear only when Metal is chosen; a shingled '
            'roof never gets metal trim. A barn or carport starts on Metal; '
            'you can change it on any project type.')
        self._est_wall_material = _combo(['Siding', 'Metal panels'], 'Siding')
        self._est_wall_material.setToolTip(
            'Wall material for this project. Metal panels give metal wall '
            'panels and trim instead of siding. A barn starts on Metal '
            'panels; you can change it on any project type.')
        self._est_roof_material_row = _row('🔺  Roof material:', self._est_roof_material)
        self._est_wall_material_row = _row('🧱  Wall material:', self._est_wall_material)
        self._est_sec_material.add_widget(self._est_roof_material_row)
        self._est_sec_material.add_widget(self._est_wall_material_row)
        self._est_ceiling_insul = _combo([
            'Batt R-30', 'Batt R-38', 'Batt R-49',
            'Blow-in cellulose (R-30)', 'Blow-in fiberglass (R-30)',
        ], 'Batt R-30')
        self._est_ceiling_insul.setToolTip(
            'Attic or roof-joist insulation. Batts are R-30, R-38, or R-49. '
            'Blow-in cellulose is about 37 bags per 1,000 sqft at R-30 '
            '(about 8.3 in settled). Blow-in fiberglass is about 15 bags '
            'per 1,000 sqft at R-30 (about 10.75 in). Coverage does not '
            'deduct the framing.')
        self._est_flooring_type_row  = _row('🪵  Flooring:',    self._est_flooring_type)
        self._est_siding_type_row    = _row('🏠  Siding:',      self._est_siding_type)
        # Per-structure wainscot (houses, sheds, garages; owner t795u). Off by
        # default. Material and color names come from wainscot_catalog (maker
        # and supply-house pages); pole barns have their own metal wainscot.
        import wainscot_catalog as _wc
        self._est_wain_on = _chk('Wainscot', False)
        self._est_wain_ht = _dsb(_wc.DEFAULT_HEIGHT_FT, _wc.MIN_HEIGHT_FT,
                                 _wc.MAX_HEIGHT_FT, 0.5, 1, ' ft')
        self._est_wain_mat = _combo_data(_wc.material_choices(), _wc.DEFAULT_MATERIAL)
        self._est_wain_color = QComboBox()
        self._est_wain_on.setToolTip(
            'Lower-wall band on the outside, 3 to 6 ft high, in a second '
            'material with a cap / transition trim. Takes its area off the '
            'main siding. Off by default. Pole barns use their own metal wainscot.')
        self._est_wain_ht.setToolTip('Wainscot height from grade. 3 ft default; 3 to 6 ft.')
        self._est_wain_mat.setToolTip(
            'Common exterior wainscot materials. Coverage and units follow the '
            'maker or supply-house product page.')
        self._est_wain_color.setToolTip(
            'Colors as the maker or supply house names them for this material. '
            'The swatch is an approximation for the 3D view.')
        self._est_wain_fill_colors()
        self._est_wain_mat.currentIndexChanged.connect(self._est_on_wain_material)
        self._est_wain_on.toggled.connect(self._est_sync_wain_rows)
        self._est_wain_row = _row('🧱  Wainscot:', self._est_wain_on)
        self._est_wain_ht_row = _row('📏  Wainscot height:', self._est_wain_ht)
        self._est_wain_mat_row = _row('🧱  Wainscot material:', self._est_wain_mat)
        self._est_wain_color_row = _row('🎨  Wainscot color:', self._est_wain_color)
        # Which walls get it (owner t809u): every outside wall by default; a wall can be left
        # out from its right-click menu or here (selected walls only).
        self._est_wain_scope = _combo_data([('All exterior walls', 'all'),
                                            ('Selected walls only', 'selected')], 'all')
        self._est_wain_scope.setToolTip(
            'Which outside walls carry the wainscot. All exterior walls is the default.\n'
            'Select walls on the plan, then pick Selected walls only (or right-click a wall).')
        self._est_wain_scope.activated.connect(self._est_on_wain_scope)
        self._est_wain_scope_row = _row('🧱  Wainscot walls:', self._est_wain_scope)
        self._est_sync_wain_rows()
        self._est_roofing_type_row   = _row('🔺  Roofing:',     self._est_roofing_type)
        self._est_ceiling_insul_row  = _row('🧥  Ceiling insul:', self._est_ceiling_insul)
        self._est_drywall_wall = _combo_data([
            ('Auto', 0.0), ('1/2"', 0.5), ('5/8"', 0.625),
        ], 0.0)
        self._est_drywall_ceiling = _combo_data([
            ('Auto', 0.0), ('1/2"', 0.5), ('5/8"', 0.625),
        ], 0.0)
        dw_tip = (
            'Auto follows the rule: 1/2" on walls; ceilings 5/8" when the '
            'framing is 24" o.c., 1/2" when it is 16" o.c. Pick 1/2" or '
            '5/8" to override that thickness. Old drawings with no saved '
            'field stay Auto.')
        self._est_drywall_wall.setToolTip(dw_tip)
        self._est_drywall_ceiling.setToolTip(dw_tip)
        self._est_drywall_wall_row = _row('🧱  Drywall walls:', self._est_drywall_wall)
        self._est_drywall_ceiling_row = _row('🧱  Drywall ceiling:', self._est_drywall_ceiling)
        self._est_sec_mat_types.add_widget(self._est_flooring_type_row)
        self._est_sec_mat_types.add_widget(self._est_siding_type_row)
        self._est_sec_mat_types.add_widget(self._est_wain_row)
        self._est_sec_mat_types.add_widget(self._est_wain_ht_row)
        self._est_sec_mat_types.add_widget(self._est_wain_mat_row)
        self._est_sec_mat_types.add_widget(self._est_wain_color_row)
        self._est_sec_mat_types.add_widget(self._est_wain_scope_row)
        self._est_sec_mat_types.add_widget(self._est_roofing_type_row)
        self._est_sec_mat_types.add_widget(self._est_ceiling_insul_row)
        self._est_sec_mat_types.add_widget(self._est_drywall_wall_row)
        self._est_sec_mat_types.add_widget(self._est_drywall_ceiling_row)

        # Scope stays the source of truth. The footer menu drives it.
        self._est_scope = _combo(['Full project', 'Selection only'], 'Full project')
        self._est_scope.setParent(self)   # hidden state combo: owned by the window, not a stray top-level
        self._est_scope.hide()

        self._est_cat_combo = QComboBox()
        self._est_cat_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._est_cat_combo.currentTextChanged.connect(self._est_filter_results)
        self._est_cat_combo.setParent(self)   # hidden state combo: owned by the window (QB-15x14)
        self._est_cat_combo.hide()

        self._est_table = QTableWidget(0, 4)
        self._est_table.setHorizontalHeaderLabels(['Description', 'Qty', 'Unit', 'Notes'])
        self._est_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch)
        for _col in (1, 2):
            self._est_table.horizontalHeader().setSectionResizeMode(
                _col, QHeaderView.ResizeMode.ResizeToContents)
        self._est_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Stretch)
        self._est_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._est_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._est_table.verticalHeader().hide()
        self._est_table.setMinimumHeight(180)
        self._est_table.setMinimumWidth(0)
        self._est_table.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self._est_table.setSizeAdjustPolicy(
            QAbstractScrollArea.SizeAdjustPolicy.AdjustIgnored)
        self._est_table.setWordWrap(False)
        self._est_table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._est_table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._est_table.horizontalHeader().setMinimumSectionSize(44)

        self._code_table = QTableWidget(0, 4)
        self._code_table.setHorizontalHeaderLabels(
            ['Element', 'Required', 'Provided', 'Status'])
        for _col in (0, 1, 2):
            self._code_table.horizontalHeader().setSectionResizeMode(
                _col, QHeaderView.ResizeMode.Stretch)
        self._code_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.ResizeToContents)
        self._code_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._code_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._code_table.verticalHeader().hide()
        self._code_table.setMinimumHeight(140)
        self._code_table.setMinimumWidth(0)
        self._code_table.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self._code_table.setSizeAdjustPolicy(
            QAbstractScrollArea.SizeAdjustPolicy.AdjustIgnored)
        self._code_table.setWordWrap(True)
        self._code_table.setTextElideMode(Qt.TextElideMode.ElideNone)
        self._code_table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._code_table.horizontalHeader().setMinimumSectionSize(44)

        self._est_mount_shell(dock)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.resizeDocks([dock], [480], Qt.Orientation.Horizontal)
        self._estimator_dock = dock
        # Tabify so Properties is not crushed under the Estimator at short
        # window heights (FAIL 1). Raise Properties as the default tab.
        if getattr(self, '_properties_dock', None) is not None:
            self.tabifyDockWidget(self._properties_dock, dock)
            self._properties_dock.raise_()
        self._estimator_report = None
        self._code_report = None
        self._est_section_timer.timeout.connect(self._est_flush_section_edits)
        self._est_wire_live_sync()
        self._est_install_settings_io()
        self._est_on_type_changed(self._est_bldg_type.currentText())
        self._est_ready = True
        self._est_refresh_room_summary()
        self._est_refresh_opening_heads()
        self._est_refresh_job_blurb()
        self._canvas._undo_stack.indexChanged.connect(self._est_on_drawing_changed)

    def _est_scroll_page(self, title: str, subtitle: str):
        """One estimator page: a title, a subtitle, and a body layout."""
        scroll = QScrollArea()
        scroll.setObjectName('est_page')
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName('est_page_body')
        scroll.viewport().setObjectName('est_page_view')
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(12, 12, 12, 16)
        lay.setSpacing(8)
        heading = QLabel(title)
        heading.setObjectName('est_page_title')
        sub = QLabel(subtitle)
        sub.setObjectName('est_page_sub')
        sub.setWordWrap(True)
        lay.addWidget(heading)
        lay.addWidget(sub)
        scroll.setWidget(inner)
        return scroll, lay

    def _est_mount_shell(self, dock):
        """Preset bar, icon rail, one page at a time, and a fixed footer."""
        root = QWidget()
        root.setObjectName('est_root')
        root.setStyleSheet(_EST_QSS)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        bar = QWidget()
        bar.setObjectName('est_preset_bar')
        bar_lay = QVBoxLayout(bar)
        bar_lay.setContentsMargins(10, 8, 10, 8)
        bar_lay.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        self._est_preset_lbl = QLabel('Preset')
        self._est_preset_lbl.setObjectName('est_form_lbl')
        # CP-UI-063: one label ("Preset:") on the checkbox, not two.
        self._est_preset_lbl.setVisible(False)
        self._est_presets_on.setText('Preset:')
        code_lbl = QLabel('2024 IRC')
        code_lbl.setObjectName('est_code_line')
        self._est_preset_cat.setMinimumWidth(108)
        self._est_preset_sel.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        top.addWidget(self._est_presets_on)
        top.addWidget(self._est_preset_lbl)
        top.addWidget(self._est_preset_cat)
        top.addWidget(self._est_preset_sel, 1)
        top.addWidget(self._est_preset_load_btn)
        top.addWidget(self._est_autodraw_plan)
        bar_lay.addLayout(top)
        note = QHBoxLayout()
        note.addWidget(self._est_preset_desc, 1)
        note.addWidget(code_lbl)
        bar_lay.addLayout(note)
        outer.addWidget(bar)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        rail = QWidget()
        rail.setObjectName('est_rail')
        rail.setFixedWidth(84)
        rail_lay = QVBoxLayout(rail)
        rail_lay.setContentsMargins(0, 6, 0, 6)
        rail_lay.setSpacing(0)
        self._est_rail_group = QButtonGroup(self)
        self._est_rail_group.setExclusive(True)
        self._est_rail_btns = {}
        self._est_page_index = {}
        self._est_stack = QStackedWidget()
        self._est_stack.setObjectName('est_stack')

        pages = [
            ('building', 'Building', 'building',
             'Type and room sizes. Synced with the drawing.'),
            ('openings', 'Openings', 'openings',
             'Each opening gets a header and framing.'),
            ('foundation', 'Foundation', 'foundation',
             'Posts, crawl space, footings, and specialty frames.'),
            ('floor', 'Sub-floor', 'floor',
             'Advantech 4×8 T&G on a house. Deck boards on a deck.'),
            ('walls', 'Walls', 'walls',
             'Studs, plates, and ceiling height.'),
            ('roof', 'Roof', 'roof',
             'Pitch, overhang, rafters, or trusses.'),
            ('code', 'Code', 'code',
             '2024 IRC defaults used by the code check.'),
            ('options', 'Options', 'options',
             'Waste, stock lengths, trades, and finishes.'),
            ('results', 'Results', 'results',
             'Materials list and the code check.'),
        ]
        for key, label, icon, _sub in pages:
            btn = QToolButton()
            btn.setObjectName('est_rail_btn')
            btn.setText(label)
            btn.setIcon(_est_icon(icon))
            btn.setIconSize(QSize(18, 18))
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            btn.setCheckable(True)
            btn.setFixedSize(84, 58)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.toggled.connect(
                lambda on, b=btn, k=icon: b.setIcon(
                    _est_icon(k, '#ff8833' if on else '#c8c8d0')))
            self._est_rail_group.addButton(btn)
            self._est_rail_btns[key] = btn
            rail_lay.addWidget(btn)
        rail_lay.addStretch(1)
        body.addWidget(rail)

        def _page(key):
            title, _icon, subtitle = next(
                (lbl, ic, sub) for k, lbl, ic, sub in pages if k == key)
            scroll, lay = self._est_scroll_page(title, subtitle)
            self._est_page_index[key] = self._est_stack.count()
            self._est_stack.addWidget(scroll)
            self._est_rail_btns[key].clicked.connect(
                lambda _c=False, i=self._est_page_index[key]: self._est_stack.setCurrentIndex(i))
            return lay

        building = _page('building')
        self._est_footprint_lbl = QLabel('Size comes from the rooms below.')
        self._est_footprint_lbl.setObjectName('est_footprint')
        self._est_footprint_lbl.setWordWrap(True)
        self._est_room_count = QLabel('0')
        self._est_room_count.setObjectName('est_count')
        rooms_line = QHBoxLayout()
        rooms_lbl = QLabel('ROOMS')
        rooms_lbl.setObjectName('est_col')
        rooms_line.addWidget(rooms_lbl)
        rooms_line.addWidget(self._est_room_count)
        rooms_line.addStretch(1)
        rooms_line.addWidget(self._est_detect_btn)
        cols = QHBoxLayout()
        cols.setContentsMargins(8, 0, 8, 0)
        cols.setSpacing(6)
        for text, stretch in (('Name', 2), ('Width', 0), ('Length', 0), ('Area', 0)):
            lab = QLabel(text)
            lab.setObjectName('est_col')
            if text == 'Name':
                cols.addWidget(lab, stretch)
            elif text == 'Area':
                lab.setFixedWidth(52)
                lab.setAlignment(Qt.AlignmentFlag.AlignRight)
                cols.addWidget(lab)
            else:
                lab.setFixedWidth(78)
                cols.addWidget(lab)
        cols.addSpacing(26)
        self._est_room_total = QLabel('Total  0 sf')
        self._est_room_total.setObjectName('est_hint')
        add_line = QHBoxLayout()
        add_line.addWidget(self._est_add_section_btn)
        add_line.addStretch(1)
        add_line.addWidget(self._est_room_total)
        building.addWidget(self._est_type_row)
        building.addWidget(self._est_footprint_lbl)
        building.addLayout(rooms_line)
        building.addLayout(cols)
        building.addWidget(self._est_sections_wrap)
        building.addLayout(add_line)
        building.addStretch(1)

        openings = _page('openings')
        openings.addWidget(self._est_sec_dwin)
        note = QLabel('Schedule edits redraw the openings on the plan, '
                      'and drawn openings show up here.')
        note.setObjectName('est_hint')
        note.setWordWrap(True)
        openings.addWidget(note)
        openings.addStretch(1)

        foundation = _page('foundation')
        for group in (self._est_sec_substructure, self._est_sec_concrete,
                      self._est_sec_pb, self._est_sec_os):
            foundation.addWidget(group)
        foundation.addStretch(1)

        floor = _page('floor')
        floor.addWidget(self._est_sec_decking)
        floor.addStretch(1)

        walls = _page('walls')
        walls.addWidget(self._est_sec_walls)
        walls.addStretch(1)

        roof = _page('roof')
        roof.addWidget(self._est_sec_roof)
        roof.addStretch(1)

        code = _page('code')
        code.addWidget(self._est_sec_ky)
        code.addStretch(1)

        options = _page('options')
        options.addWidget(self._est_sec_general)
        options.addWidget(self._est_sec_include)
        options.addWidget(self._est_sec_material)
        options.addWidget(self._est_sec_mat_types)
        options.addStretch(1)

        results = _page('results')
        seg = QHBoxLayout()
        self._est_seg_materials = QPushButton('Materials')
        self._est_seg_code = QPushButton('Code check')
        for btn in (self._est_seg_materials, self._est_seg_code):
            btn.setObjectName('est_seg')
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._est_seg_materials.setChecked(True)
        self._est_seg_group = QButtonGroup(self)
        self._est_seg_group.setExclusive(True)
        self._est_seg_group.addButton(self._est_seg_materials)
        self._est_seg_group.addButton(self._est_seg_code)
        self._est_seg_materials.clicked.connect(
            lambda: self._est_show_results_view('materials'))
        self._est_seg_code.clicked.connect(
            lambda: self._est_show_results_view('code'))
        seg.addWidget(self._est_seg_materials)
        seg.addWidget(self._est_seg_code)
        seg.addStretch(1)
        results.addLayout(seg)

        self._est_find = QLineEdit()
        self._est_find.setPlaceholderText('Filter items...')
        self._est_find.textChanged.connect(
            lambda _t: self._est_filter_results(self._est_current_category()))
        self._est_chip_host = QWidget()
        self._est_chip_lay = _FlowLayout(self._est_chip_host, 6)
        self._est_chip_lay.setContentsMargins(0, 0, 0, 0)
        self._est_chip_group = QButtonGroup(self)
        self._est_chip_group.setExclusive(True)
        mat_page = QWidget()
        mat_lay = QVBoxLayout(mat_page)
        mat_lay.setContentsMargins(0, 0, 0, 0)
        mat_lay.setSpacing(8)
        self._est_job = QLabel('')
        self._est_job.setObjectName('est_job')
        self._est_job.setWordWrap(True)
        self._est_job_text = ''
        mat_lay.addWidget(self._est_job)
        from app_defaults import DISCLAIMER
        self._est_disclaimer = QLabel(DISCLAIMER)
        self._est_disclaimer.setWordWrap(True)
        self._est_disclaimer.setObjectName('est_disclaimer')
        mat_lay.addWidget(self._est_disclaimer)
        mat_lay.addWidget(self._est_find)
        # Cap chip overflow so it cannot shove the table and footer off
        # screen at 1280x720 (FAIL 5).
        self._est_chip_scroll = QScrollArea()
        self._est_chip_scroll.setObjectName('est_chip_scroll')
        self._est_chip_scroll.setWidgetResizable(True)
        self._est_chip_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._est_chip_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._est_chip_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._est_chip_scroll.setWidget(self._est_chip_host)
        self._est_chip_scroll.setMaximumHeight(80)
        self._est_chip_scroll.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        mat_lay.addWidget(self._est_chip_scroll)
        self._est_warnings = QLabel('')
        self._est_warnings.setObjectName('est_warnings')
        self._est_warnings.setWordWrap(True)
        self._est_warnings.setStyleSheet('color: #e0a040;')
        self._est_warnings.hide()
        mat_lay.addWidget(self._est_warnings)
        self._est_table.setMinimumHeight(80)
        list_page = QWidget()
        list_lay = QVBoxLayout(list_page)
        list_lay.setContentsMargins(0, 0, 0, 0)
        list_lay.setSpacing(0)
        self._est_list_view = QPlainTextEdit()
        self._est_list_view.setReadOnly(True)
        self._est_list_view.setObjectName('est_list_view')
        self._est_list_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        list_font = QFont(self._est_list_view.font())
        list_font.setStyleHint(QFont.StyleHint.Monospace)
        list_font.setFamily('Consolas')
        self._est_list_view.setFont(list_font)
        list_lay.addWidget(self._est_list_view, 1)
        detailed_page = QWidget()
        det_lay = QVBoxLayout(detailed_page)
        det_lay.setContentsMargins(0, 0, 0, 0)
        det_lay.setSpacing(8)
        det_lay.addWidget(self._est_chip_scroll)
        det_lay.addWidget(self._est_table, 1)
        self._est_mat_tabs = QTabWidget()
        self._est_mat_tabs.setObjectName('est_mat_tabs')
        self._est_mat_tabs.addTab(list_page, 'List')
        self._est_mat_tabs.addTab(detailed_page, 'Detailed')
        mat_lay.addWidget(self._est_mat_tabs, 1)
        export_row = QHBoxLayout()
        copy_btn = QPushButton('Copy list')
        exp_btn = QPushButton('Export list')
        print_btn = QPushButton('Print list')
        det_exp_btn = QPushButton('Export detailed CSV')
        for b in (copy_btn, exp_btn, print_btn, det_exp_btn):
            b.setObjectName('est_secondary')
        copy_btn.clicked.connect(self._est_copy_clipboard)
        exp_btn.clicked.connect(self._est_export_list)
        print_btn.clicked.connect(self._est_print_list)
        det_exp_btn.clicked.connect(self._est_export_csv)
        export_row.addStretch(1)
        export_row.addWidget(copy_btn)
        export_row.addWidget(exp_btn)
        export_row.addWidget(print_btn)
        export_row.addWidget(det_exp_btn)
        mat_lay.addLayout(export_row)
        self._est_copy_btn = copy_btn
        self._est_export_list_btn = exp_btn
        self._est_print_list_btn = print_btn
        self._est_export_csv_btn = det_exp_btn

        code_page = QWidget()
        code_lay = QVBoxLayout(code_page)
        code_lay.setContentsMargins(0, 0, 0, 0)
        code_lay.setSpacing(8)
        from app_defaults import DISCLAIMER as _CODE_DISCLAIMER
        code_note = QLabel(_CODE_DISCLAIMER)
        code_note.setWordWrap(True)
        code_lay.addWidget(code_note)
        self._code_table.setMinimumHeight(80)
        code_lay.addWidget(self._code_table, 1)
        code_btn_host = QWidget()
        code_btns = _FlowLayout(code_btn_host, 8)
        code_btns.setContentsMargins(0, 0, 0, 0)
        auto_draw_btn = QPushButton('Auto-draw missing')
        code_export_btn = QPushButton('Export code CSV')
        for b in (auto_draw_btn, code_export_btn):
            b.setObjectName('est_secondary')
        auto_draw_btn.clicked.connect(self._act_auto_draw_missing)
        code_export_btn.clicked.connect(self._est_export_code_csv)
        code_btns.addWidget(auto_draw_btn)
        code_btns.addWidget(code_export_btn)
        code_lay.addWidget(code_btn_host)
        self._est_auto_draw_btn = auto_draw_btn
        self._est_export_code_csv_btn = code_export_btn
        self._code_btn_host = code_btn_host

        def _wrap_results_page(page, name):
            sc = QScrollArea()
            sc.setObjectName(name)
            sc.setWidgetResizable(True)
            sc.setFrameShape(QFrame.Shape.NoFrame)
            sc.setHorizontalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            sc.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            page.setMinimumHeight(260)
            sc.setWidget(page)
            return sc

        self._est_mat_scroll = _wrap_results_page(mat_page, 'est_mat_scroll')
        self._est_code_scroll = _wrap_results_page(code_page, 'est_code_scroll')

        self._est_results_stack = QStackedWidget()
        self._est_results_stack.setMinimumWidth(0)
        self._est_results_stack.setMinimumHeight(200)
        self._est_results_stack.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self._est_results_stack.addWidget(self._est_mat_scroll)
        self._est_results_stack.addWidget(self._est_code_scroll)
        results.addWidget(self._est_results_stack, 1)

        body.addWidget(self._est_stack, 1)
        outer.addLayout(body, 1)

        footer = QWidget()
        footer.setObjectName('est_footer')
        foot = QHBoxLayout(footer)
        foot.setContentsMargins(10, 8, 10, 8)
        foot.setSpacing(8)
        code_btn = QPushButton('Code Check')
        code_btn.setObjectName('est_footer_btn')
        code_btn.setIcon(_est_icon('code', '#d5d5dc', 16))
        code_btn.setToolTip('Check this plan against the 2024 IRC defaults.')
        code_btn.clicked.connect(self._est_click_code)
        view3d_btn = QPushButton('View 3D')
        view3d_btn.setObjectName('est_footer_btn')
        view3d_btn.setToolTip(
            'Open a shaded 3D model of this drawing: walls, openings, roof, '
            'foundation, and fixtures.')
        view3d_btn.clicked.connect(self._act_show_3d)
        calc_btn = QToolButton()
        calc_btn.setObjectName('est_calc')
        calc_btn.setText('Calculate Materials')
        calc_btn.setIcon(_est_icon('results', '#1a1008', 16))
        calc_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        calc_btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        calc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        calc_btn.setToolTip(
            'Build the materials list from the current drawing and these settings.\n'
            'The arrow chooses Full project or Selection only.')
        calc_btn.clicked.connect(self._est_click_calculate)
        scope_menu = QMenu(calc_btn)
        self._est_scope_full = scope_menu.addAction('Full project')
        self._est_scope_sel = scope_menu.addAction('Selection only')
        self._est_scope_full.setCheckable(True)
        self._est_scope_sel.setCheckable(True)
        self._est_scope_full.setChecked(True)
        self._est_scope_full.triggered.connect(
            lambda: self._est_set_scope('Full project'))
        self._est_scope_sel.triggered.connect(
            lambda: self._est_set_scope('Selection only'))
        calc_btn.setMenu(scope_menu)
        foot.addWidget(code_btn)
        foot.addWidget(view3d_btn)
        foot.addStretch(1)
        foot.addWidget(calc_btn)
        outer.addWidget(footer)

        self._est_rail_btns['building'].setChecked(True)
        self._est_stack.setCurrentIndex(0)
        dock.setWidget(root)

    def _est_set_scope(self, which: str):
        self._est_scope.setCurrentText(which)
        self._est_scope_full.setChecked(which == 'Full project')
        self._est_scope_sel.setChecked(which == 'Selection only')

    def _est_show_page(self, key: str):
        btn = self._est_rail_btns.get(key)
        if btn is None or not btn.isVisible():
            key = 'building'
            btn = self._est_rail_btns['building']
        btn.setChecked(True)
        self._est_stack.setCurrentIndex(self._est_page_index[key])

    def _est_show_results_view(self, which: str):
        code = which == 'code'
        self._est_results_stack.setCurrentIndex(1 if code else 0)
        self._est_seg_code.setChecked(code)
        self._est_seg_materials.setChecked(not code)

    def _est_click_calculate(self):
        self._act_calculate_materials()
        self._est_show_results_view('materials')
        self._est_show_page('results')

    def _est_click_code(self):
        self._run_code_check(show_summary=True)
        self._est_show_results_view('code')
        self._est_show_page('results')

    def _est_refresh_rail(self):
        """Hide a rail button when that page has nothing to show for this type."""
        if not hasattr(self, '_est_rail_btns'):
            return
        # isHidden() is the flag setVisible() writes. isVisible() is also
        # false while the page sits behind another page in the stack.
        show = {
            'building': True,
            'openings': not self._est_sec_dwin.isHidden(),
            'foundation': any(not g.isHidden() for g in (
                self._est_sec_substructure, self._est_sec_concrete,
                self._est_sec_pb, self._est_sec_os)),
            'floor': not self._est_sec_decking.isHidden(),
            'walls': not self._est_sec_walls.isHidden(),
            'roof': not self._est_sec_roof.isHidden(),
            'code': True,
            'options': True,
            'results': True,
        }
        for key, on in show.items():
            self._est_rail_btns[key].setVisible(on)
        current = self._est_stack.currentIndex()
        current_key = next(
            (k for k, i in self._est_page_index.items() if i == current), 'building')
        if not show.get(current_key, True):
            self._est_show_page('building')

    def _est_refresh_room_summary(self):
        if not hasattr(self, '_est_room_count'):
            return
        rows = self._est_sections_rows
        total = sum(float(r['w'].value()) * float(r['l'].value()) for r in rows)
        self._est_room_count.setText(str(len(rows)))
        self._est_room_total.setText(f'Total  {total:,.0f} sf')
        boxes = []
        for row in rows:
            room = self._est_room_by_id(row.get('source_id'))
            if room is None:
                continue
            d = room.to_dict()
            boxes.append(QRectF(d['x'], d['y'], d['w'], d['h']))
        if boxes:
            union = boxes[0]
            for box in boxes[1:]:
                union = union.united(box)
            w_ft = union.width() / 12.0
            l_ft = union.height() / 12.0
            self._est_footprint_lbl.setText(
                f'{w_ft:.0f} × {l_ft:.0f} ft   ·   {total:,.0f} sf from the rooms')
        elif rows:
            self._est_footprint_lbl.setText(
                f'{total:,.0f} sf from the size rows. Nothing is drawn yet.')
        else:
            self._est_footprint_lbl.setText('Add a room or load a preset.')

    def _est_refresh_opening_heads(self):
        if not hasattr(self, '_est_door_head'):
            return
        doors = [r for r in self._est_openings_rows if r['type'] == 'door']
        wins = [r for r in self._est_openings_rows if r['type'] == 'window']
        dq = sum(int(r['qty'].value()) for r in doors)
        wq = sum(int(r['qty'].value()) for r in wins)
        self._est_door_head.setText(f'Doors   ·   {dq}')
        self._est_win_head.setText(f'Windows   ·   {wq}')
        self._est_door_head.setVisible(bool(doors))
        self._est_win_head.setVisible(bool(wins))

    def _est_focus_room_row(self, row):
        """Selecting a size field also selects that room on the sheet."""
        if self._est_rebuilding or self._est_syncing or self._est_loading:
            return
        self._est_mark_row(row)
        room = self._est_room_by_id(row.get('source_id'))
        if room is None:
            return
        selected = self._canvas.scene().selectedItems()
        if selected == [room]:
            return
        self._canvas.scene().clearSelection()
        room.setSelected(True)

    def _est_mark_row(self, active):
        for row in self._est_sections_rows:
            on = row is active
            row['widget'].setProperty('active', 'true' if on else 'false')
            row['widget'].style().unpolish(row['widget'])
            row['widget'].style().polish(row['widget'])

    def _est_mark_selected_rooms(self, items):
        if not getattr(self, '_est_sections_rows', None):
            return
        from items import RoomItem
        chosen = None
        for item in items or []:
            if isinstance(item, RoomItem):
                for row in self._est_sections_rows:
                    if row.get('source_id') and row['source_id'] == getattr(item, 'item_id', None):
                        chosen = row
                        break
            if chosen is not None:
                break
        self._est_mark_row(chosen)

    def _est_rebuild_result_chips(self):
        if not hasattr(self, '_est_chip_lay'):
            return
        while self._est_chip_lay.count():
            item = self._est_chip_lay.takeAt(0)
            widget = item.widget()
            if widget is not None:
                self._est_chip_group.removeButton(widget)
                widget.deleteLater()
        report = self._estimator_report
        counts = {}
        if report is not None:
            for line in report.lines:
                counts[line.category] = counts.get(line.category, 0) + 1
        names = []
        for i in range(self._est_cat_combo.count()):
            key = self._est_cat_combo.itemData(i)
            disp = self._est_cat_combo.itemText(i)
            if not key:
                key = 'All' if disp == 'All' else disp
            names.append((disp, key))
        if not names:
            names = [('All', 'All')]
        for disp, key in names:
            count = (len(report.lines) if report is not None and key == 'All'
                     else counts.get(key, 0))
            label = (f'{disp}  {count}' if key != 'All' or report is not None else disp)
            if key == 'All' and report is not None:
                label = f'All  {len(report.lines)}'
            chip = QPushButton(_qt_amp(label))
            chip.setObjectName('est_chip')
            chip.setCheckable(True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(
                lambda _c=False, k=key: self._est_select_category(k))
            self._est_chip_group.addButton(chip)
            self._est_chip_lay.addWidget(chip)
            if key == 'All':
                chip.setChecked(True)
        n = len(report.lines) if report is not None else 0
        btn = self._est_rail_btns.get('results')
        if btn is not None:
            btn.setText('Results')
            btn.setToolTip(
                f'{n} lines in the materials list' if n
                else 'Materials list and code check')
        width = max(240, self._est_chip_host.width())
        needed = max(32, self._est_chip_lay.heightForWidth(width))
        # Grow the host so leftover chips stay reachable inside the
        # height-capped chip scroll (FAIL 5).
        self._est_chip_host.setMinimumHeight(needed)
        if hasattr(self, '_est_chip_scroll'):
            self._est_chip_scroll.setMaximumHeight(80)
        self._est_chip_host.updateGeometry()

    def _act_calculate_materials(self):
        """Build EstimatorSettings from dock widgets and run the estimator."""
        c = self._canvas

        settings = self._build_est_settings()

        # Collect scene items — auto-detect sections from drawn rooms first
        scene = c.scene()
        from items import GroupItem, RoomItem, JoistFillItem, WallItem, LineItem, ShapeItem

        def _cad_items(source):
            """All CAD items from source, including group children (skip group containers)."""
            result = []
            for i in source:
                if not hasattr(i, 'to_dict'):
                    continue
                if isinstance(i, GroupItem):
                    continue
                result.append(i)
            return result

        selection_only = self._est_scope.currentText() == 'Selection only'
        if selection_only:
            raw_items = _cad_items(scene.selectedItems())
        else:
            raw_items = _cad_items(scene.items())
        # Drop reference-only items (e.g. a 2-story plan's 2nd floor).
        raw_items = [i for i in raw_items if not getattr(i, '_estimate_ignore', False)]

        item_dicts = [i.to_dict() for i in raw_items]

        # If drawn rooms/joistfills exist, sync the section widgets so the panel
        # reflects reality, then rebuild settings from the updated rows.
        drawn_rooms  = [d for d in item_dicts if d.get('type') == 'room']
        drawn_joists = [d for d in item_dicts if d.get('type') == 'joist_fill']
        drawn_walls_i = [i for i in raw_items if isinstance(i, WallItem)]
        drawn_lines_i = [i for i in raw_items if isinstance(i, LineItem)]

        detected = []
        if drawn_rooms:
            detected = drawn_rooms
        elif drawn_joists:
            detected = [{'label': d.get('label', '') or f'Section {idx+1}',
                         'w': d['w'], 'h': d['h']}
                        for idx, d in enumerate(drawn_joists)]
        elif drawn_walls_i:
            wds = [i.to_dict() for i in drawn_walls_i]
            xs = [d['x1'] for d in wds] + [d['x2'] for d in wds]
            ys = [d['y1'] for d in wds] + [d['y2'] for d in wds]
            detected = [{'label': 'Building',
                         'w': max(xs) - min(xs), 'h': max(ys) - min(ys)}]
        elif drawn_lines_i:
            lds = [i.to_dict() for i in drawn_lines_i]
            xs = [d['x1'] for d in lds] + [d['x2'] for d in lds]
            ys = [d['y1'] for d in lds] + [d['y2'] for d in lds]
            detected = [{'label': 'Building',
                         'w': max(xs) - min(xs), 'h': max(ys) - min(ys)}]
        else:
            # Shape items — one section per shape
            drawn_shapes_i = [i for i in raw_items if isinstance(i, ShapeItem)]
            if drawn_shapes_i:
                detected = [{'label': f'Section {idx+1}',
                             'w': i.w, 'h': i.h}
                            for idx, i in enumerate(drawn_shapes_i)]
            else:
                # Ultimate fallback: scene bounding box
                br = scene.itemsBoundingRect()
                if br.width() > 1 and br.height() > 1:
                    detected = [{'label': 'Building',
                                 'w': br.width(), 'h': br.height()}]

        if detected and not selection_only and not self._est_sections_match(detected):
            self._est_rebuilding = True
            try:
                for rd in list(self._est_sections_rows):
                    rd['label'].blockSignals(True)
                    rd['widget'].setParent(None)
                    rd['widget'].deleteLater()
                self._est_sections_rows.clear()
                for rd in detected:
                    name = rd.get('label') or 'Section'
                    self._est_add_section_row(
                        name,
                        round(rd.get('w', 240) / 12, 1),
                        round(rd.get('h', 288) / 12, 1),
                        source_id=rd.get('id'))
            finally:
                self._est_rebuilding = False
            settings = self._build_est_settings()

        if selection_only:
            settings.drawn_only = True
        if selection_only and not raw_items:
            # An empty selection is not the whole sheet, and it does not
            # rewrite the dimension rows.
            report = MaterialReport()
        else:
            report = MaterialEstimator().run(item_dicts, settings)
        from app_defaults import apply_prices
        apply_prices(report)
        self._estimator_report = report

        # Populate category drop-down (hyphenated display, real key in itemData)
        self._est_cat_combo.blockSignals(True)
        self._est_cat_combo.clear()
        self._est_cat_combo.addItem('All', 'All')
        for cat in report.categories():
            label_fn = getattr(report, 'category_label', None)
            self._est_cat_combo.addItem(
                _plain_hyphens(label_fn(cat) if callable(label_fn) else cat), cat)
        self._est_cat_combo.blockSignals(False)
        self._est_cat_combo.setCurrentIndex(0)

        self._est_refresh_job_blurb()
        self._est_refresh_preset_blurb()
        self._est_filter_results('All')
        self._est_rebuild_result_chips()
        self._est_refresh_warnings()
        self._est_refresh_room_summary()
        self._est_mark_selected_rooms(self._canvas.scene().selectedItems())

    def _est_current_category(self) -> str:
        combo = getattr(self, '_est_cat_combo', None)
        if combo is None:
            return 'All'
        data = combo.currentData()
        if data:
            return str(data)
        return combo.currentText() or 'All'

    def _est_select_category(self, key: str) -> None:
        combo = self._est_cat_combo
        idx = combo.findData(key)
        if idx >= 0:
            combo.setCurrentIndex(idx)
        else:
            combo.setCurrentText(key)

    def _est_filter_results(self, category: str):
        if self._estimator_report is None:
            return
        combo = getattr(self, '_est_cat_combo', None)
        if combo is not None:
            data = combo.currentData()
            if data:
                category = data
        lines = self._estimator_report.filtered(category)
        query = ''
        find = getattr(self, '_est_find', None)
        if find is not None:
            query = find.text().strip().lower()
        if query:
            lines = [ln for ln in lines
                     if query in ln.description.lower()
                     or query in (ln.notes or '').lower()
                     or query in ln.category.lower()]
        self._est_populate_table(lines)
        self._est_refresh_list_view()

    def _est_footing_dia_in(self) -> int:
        """Current footing-diameter combo value, including IRC sizes past 16"."""
        text = self._est_ftg_dia.currentText().replace('"', '').strip()
        try:
            return int(round(float(text)))
        except ValueError:
            return 12

    def _est_set_footing_dia(self, v):
        """Select or insert a footing diameter so IRC sizes past 16" stick."""
        try:
            dia = int(__import__('math').ceil(float(v) - 1e-9))
        except (TypeError, ValueError):
            dia = 12
        text = f'{dia}"'
        if self._est_ftg_dia.findText(text) < 0:
            # Keep the list numeric.
            inserted = False
            for i in range(self._est_ftg_dia.count()):
                try:
                    cur = int(self._est_ftg_dia.itemText(i).replace('"', '').strip())
                except ValueError:
                    continue
                if dia < cur:
                    self._est_ftg_dia.insertItem(i, text)
                    inserted = True
                    break
            if not inserted:
                self._est_ftg_dia.addItem(text)
        self._est_ftg_dia.setCurrentText(text)

    def _est_owner_list_text(self, apply_filter: bool = True) -> str:
        """Owner-format material list when report.list_style is set."""
        from estimator import render_material_list
        report = self._estimator_report
        if report is None:
            return ''
        query = ''
        find = getattr(self, '_est_find', None)
        if apply_filter and find is not None:
            query = find.text().strip().lower()
        if getattr(report, 'list_style', ''):
            if not query:
                text = render_material_list(report)
            else:
                text = self._est_filtered_owner_list(report, query)
        else:
            text = report.to_plain_text()
        blurb = getattr(self, '_est_job_text', '')
        scope = self._est_scope_note()
        if scope:
            blurb = (blurb.rstrip() + '\n' + scope) if blurb else scope
        title = 'DennCad - Material Estimate\n'
        if blurb and text.startswith(title):
            text = text.replace(title, f'{title}{blurb}\n', 1)
        elif blurb and getattr(report, 'list_style', ''):
            text = (blurb.rstrip() + '\n\n' + text) if text else blurb.rstrip() + '\n'
        # Warnings print once (CP-UI-052): the list body already ends with
        # them; only a warning the body does not carry goes on top.
        warns = self._est_warnings_text(missing_from=text)
        if warns:
            if text.startswith(title):
                first, rest = text.split('\n', 1)
                text = first + '\n' + warns + rest
            else:
                text = warns + text
        return text

    def _est_scope_note(self) -> str:
        """'Not included: ...' for a building whose roof is left off the list
        (CP-UI-012): the 3D view always draws the roof."""
        if not hasattr(self, '_est_chk_roof') or not hasattr(self, '_est_bldg_type'):
            return ''
        key = _PROJECT_TYPE_KEY.get(self._est_bldg_type.currentText(), 'building')
        if key not in _ENCLOSED_KEYS:
            return ''
        off = [name for name, chk in (('Roof framing', self._est_chk_roof),
                                      ('Roofing', self._est_chk_roofing))
               if not chk.isChecked()]
        if not off:
            return ''
        return ('Not included: ' + ', '.join(off)
                + ' (turned off under Include; the 3D view still shows the roof).')

    def _est_filtered_owner_list(self, report, query: str) -> str:
        from estimator import METAL_SUBSECTIONS
        out = []
        for sec, note, lines in report.list_sections():
            kept = [ln for ln in lines
                    if query in (ln.display or '').lower()
                    or query in sec.lower()
                    or query in (note or '').lower()]
            if not kept:
                continue
            if out:
                out.append('')
            out.append(f'{sec} ({note})' if note else sec)
            if sec == 'Metal':
                subs = [s for s in METAL_SUBSECTIONS if any(l.subsection == s for l in kept)]
                subs += [s for s in dict.fromkeys(l.subsection for l in kept) if s not in subs]
                for s in subs:
                    out.append('')
                    if s:
                        out.append(s)
                    out.extend(l.display for l in kept if l.subsection == s)
            else:
                out.extend(l.display for l in kept)
        return '\n'.join(out) + ('\n' if out else '')

    def _est_refresh_list_view(self):
        view = getattr(self, '_est_list_view', None)
        if view is None:
            return
        report = self._estimator_report
        has_style = bool(report is not None and getattr(report, 'list_style', ''))
        tabs = getattr(self, '_est_mat_tabs', None)
        if tabs is not None:
            tabs.setTabEnabled(0, has_style or report is None)
            if report is not None and not has_style:
                tabs.setCurrentIndex(1)
        view.setPlainText(self._est_owner_list_text() if has_style else '')

    def _est_populate_table(self, lines):
        from PySide6.QtGui import QFont, QColor
        tbl = self._est_table
        tbl.setRowCount(0)
        current_cat = None
        header_bg   = QColor('#1a1a1a')
        header_fg   = QColor('#ff8833')
        bold        = QFont()
        bold.setBold(True)
        for ln in lines:
            # ── Category header row ─────────────────────────────────────────
            if ln.category != current_cat:
                current_cat = ln.category
                hrow = tbl.rowCount()
                tbl.insertRow(hrow)
                tbl.setRowHeight(hrow, 22)
                label_fn = getattr(self._estimator_report, 'category_label', None)
                cat_text = label_fn(current_cat) if callable(label_fn) else current_cat
                label = QTableWidgetItem(f'  {_plain_hyphens(cat_text)}')
                label.setFont(bold)
                label.setForeground(header_fg)
                label.setBackground(header_bg)
                label.setFlags(Qt.ItemFlag.ItemIsEnabled)   # not selectable
                tbl.setItem(hrow, 0, label)
                for col in range(1, 4):
                    filler = QTableWidgetItem('')
                    filler.setBackground(header_bg)
                    filler.setFlags(Qt.ItemFlag.ItemIsEnabled)
                    tbl.setItem(hrow, col, filler)
                tbl.setSpan(hrow, 0, 1, 4)
            # ── Data row ────────────────────────────────────────────────────
            row = tbl.rowCount()
            tbl.insertRow(row)
            tbl.setRowHeight(row, 20)
            line_fn = getattr(self._estimator_report, 'line_label', None)
            desc = line_fn(ln) if callable(line_fn) else ln.description
            tbl.setItem(row, 0, QTableWidgetItem(_plain_hyphens(desc)))
            qty_item = QTableWidgetItem(ln.qty_str())
            qty_item.setTextAlignment(Qt.AlignmentFlag.AlignRight |
                                      Qt.AlignmentFlag.AlignVCenter)
            tbl.setItem(row, 1, qty_item)
            tbl.setItem(row, 2, QTableWidgetItem(ln.unit))
            notes = ln.notes or ''
            price = float(getattr(ln, 'unit_price', 0) or 0)
            hours = float(getattr(ln, 'labor_hours', 0) or 0)
            if price or hours:
                # Same numbers as the CSV: shown qty x shown price (CP-UI-006).
                bits = []
                if price:
                    bits.append(f'x ${ln.price_cents():,.2f} = ${ln.extension():,.2f}')
                if hours:
                    bits.append(f'{ln.hours_shown():.2f} hr')
                if getattr(ln, 'price_match', ''):
                    bits.append(f'[price row "{ln.price_match}"]')
                notes = (notes + '  ' + '  '.join(bits)).strip()
            tbl.setItem(row, 3, QTableWidgetItem(notes))
        self._est_table_totals(lines)

    def _est_table_totals(self, lines):
        """Material / Labor / Grand total rows under a priced table (CP-UI-010)."""
        from PySide6.QtGui import QFont
        from estimator import MaterialReport, money_str
        rep = self._estimator_report
        if rep is None or not all(hasattr(ln, 'extension') for ln in lines):
            return
        part = MaterialReport(lines=list(lines))
        part.labor_rate = getattr(rep, 'labor_rate', 0)
        tot = part.money_totals()
        if not tot['priced']:
            return
        bold = QFont()
        bold.setBold(True)
        rows = [('Material total', money_str(tot['material']))]
        if tot['hours']:
            rows.append((f'Labor {tot["hours"]:.2f} hr', money_str(tot['labor'])))
        rows.append(('Grand total', money_str(tot['grand'])))
        tbl = self._est_table
        for name, amount in rows:
            r = tbl.rowCount()
            tbl.insertRow(r)
            tbl.setRowHeight(r, 20)
            for col, text in ((0, name), (3, amount)):
                item = QTableWidgetItem(text)
                item.setFont(bold)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                tbl.setItem(r, col, item)

    def _est_write_owner_list(self, path: str) -> None:
        text = self._est_owner_list_text(apply_filter=False)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text if text.endswith('\n') else text + '\n')

    def _est_write_detailed_csv(self, path: str) -> None:
        """Header row first (Excel finds it), then the job blurb and any
        warning the CSV does not already carry as rows after the lines, in
        UTF-8 with a BOM so x, arrows and ~ read right (CP-UI-044)."""
        import csv as _csv
        import io as _io
        report = self._estimator_report
        body = report.to_csv()
        extra = [['Note', ln] for ln in str(getattr(self, '_est_job_text', '') or '').splitlines()
                 if ln.strip()]
        scope = self._est_scope_note()
        if scope:
            extra.append(['Note', scope])
        extra += [['Warning', str(w)] for w in (getattr(report, 'warnings', None) or [])
                  if str(w) not in body]
        buf = _io.StringIO()
        _csv.writer(buf).writerows(extra)
        with open(path, 'w', newline='', encoding='utf-8-sig') as f:
            f.write(body if body.endswith('\n') else body + '\n')
            f.write(_plain_hyphens(buf.getvalue()))

    def _est_export_list(self):
        if not self._store_ok():
            return
        if not self._estimator_report:
            QMessageBox.information(self, 'Estimator', 'Run Calculate first.')
            return
        path = choose_file_path(
            self, 'Export Material List',
            'Text Files (*.txt);;All Files (*)',
            save=True)
        if not path:
            return
        if path.lower().endswith('.csv'):
            # A .csv name gets a real spreadsheet file, not text in a .csv.
            self._est_write_detailed_csv(path)
            QMessageBox.information(self, 'Estimator', f'Saved as a CSV spreadsheet: {path}')
            return
        if not path.lower().endswith('.txt'):
            path += '.txt'
        self._est_write_owner_list(path)
        QMessageBox.information(self, 'Estimator', f'Saved: {path}')

    def _est_export_csv(self):
        if not self._store_ok():
            return
        if not self._estimator_report:
            QMessageBox.information(self, 'Estimator', 'Run Calculate first.')
            return
        path = choose_file_path(
            self, 'Export Detailed Material List', 'CSV Files (*.csv);;All Files (*)',
            save=True)
        if not path:
            return
        if not path.lower().endswith('.csv'):
            path += '.csv'
        self._est_write_detailed_csv(path)
        QMessageBox.information(self, 'Estimator', f'Saved: {path}')

    def _est_copy_clipboard(self):
        from PySide6.QtWidgets import QApplication
        if not self._store_ok():
            return
        if not self._estimator_report:
            QMessageBox.information(self, 'Estimator', 'Run Calculate first.')
            return
        text = self._est_owner_list_text(apply_filter=False)
        QApplication.clipboard().setText(text)
        n = len([ln for ln in text.splitlines() if ln.strip()])
        self.statusBar().showMessage(f'Material list copied to the clipboard ({n} lines).', 5000)

    def _est_print_header(self) -> str:
        """Project name and date at the top of a printed list (CP-UI-046)."""
        import datetime
        path = getattr(self._canvas, 'project_path', '') or ''
        name = Path(path).stem if path else 'Untitled project'
        when = datetime.date.today().strftime('%b %d, %Y').replace(' 0', ' ')
        return f'{name}  -  Material list  -  printed {when}\n' + '=' * 60 + '\n'

    def _est_print_list(self):
        if not self._store_ok():
            return
        if not self._estimator_report:
            QMessageBox.information(self, 'Estimator', 'Run Calculate first.')
            return
        from PySide6.QtGui import QTextDocument
        from PySide6.QtPrintSupport import QPrinter, QPrintDialog
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        dlg = QPrintDialog(printer, self)
        if not dlg.exec():
            return
        doc = QTextDocument()
        font = QFont('Consolas')
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(9)
        doc.setDefaultFont(font)
        # QTextDocument.print numbers the pages at the foot of each page.
        doc.setPlainText(self._est_print_header() + self._est_owner_list_text(apply_filter=False))
        doc.print(printer)

    # ── Building type toggle ──────────────────────────────────────────────────

    def _est_on_roof_system_changed(self, txt: str):
        """Toggle truss vs rafter rows when the roof system changes."""
        is_truss = txt.startswith('Truss')
        self._est_truss_type_row.setVisible(is_truss)
        self._est_truss_sp_row.setVisible(is_truss)
        self._est_stick_style_row.setVisible(not is_truss)
        self._est_rafter_row.setVisible(not is_truss)
        self._est_cathedral_row.setVisible(not is_truss)

    def _est_on_type_changed(self, btype: str):
        """Show the rows for this project type, then refresh the materials list."""
        self._est_syncing = True
        try:
            self._est_apply_type_layout(btype)
        finally:
            self._est_syncing = False
        if getattr(self, '_est_ready', False) and not self._est_loading:
            self._est_on_materials_changed()

    def _est_apply_wall_mode_rows(self, *_):
        """Stud rows for walls. Cap rail for the baluster options."""
        if not hasattr(self, '_est_rail_cap_row'):
            return
        rails = self._est_surface_mode.currentText() != 'Walls'
        key = 'building'
        if hasattr(self, '_est_bldg_type'):
            key = _PROJECT_TYPE_KEY.get(self._est_bldg_type.currentText(), 'building')
        show_studs = key in _ENCLOSED_KEYS and not rails
        self._est_rail_cap_row.setVisible(rails)
        self._est_stud_sp_row.setVisible(show_studs)
        self._est_stud_sz_row.setVisible(show_studs)
        self._est_ceil_ht_row.setVisible(show_studs)
        self._est_plates_row.setVisible(show_studs)
        if hasattr(self, '_est_wall_insul_row'):
            self._est_wall_insul_row.setVisible(show_studs)

    # -- Roof and wall material: one choice for every project type ----------

    def _est_apply_material_layout(self, key, is_enclosed, is_pb, has_roof):
        """Show the roof/wall material rows for this type and default the
        material only when the type's own default changes (House -> Barn goes
        to Metal; Barn -> House back to Shingles). The choice stays editable."""
        show_roof = has_roof or is_pb
        show_wall = is_enclosed or is_pb
        self._est_roofing_type_row.setVisible(False)       # follows the roof material
        self._est_pb_roof_row.setVisible(False)
        self._est_roof_material_row.setVisible(show_roof)
        self._est_wall_material_row.setVisible(show_wall)
        self._est_sec_material.setVisible(show_roof or show_wall)
        rdef = 'Metal' if key in ('pole_barn', 'carport') else 'Shingles'
        wdef = 'Metal panels' if key == 'pole_barn' else 'Siding'
        prev = self._est_mat_default
        self._est_mat_default = (rdef, wdef)
        if prev is None or prev[0] != rdef:
            self._est_roof_material.setCurrentText(rdef)
        if prev is None or prev[1] != wdef:
            self._est_wall_material.setCurrentText(wdef)
        self._est_mat_from_unified()

    def _est_mat_key(self) -> str:
        return _PROJECT_TYPE_KEY.get(self._est_bldg_type.currentText(), 'building')

    def _est_mat_from_unified(self, *_):
        """Unified roof/wall combos -> the type-specific combos the 3D spec
        and presets read."""
        if self._est_mat_syncing:
            return
        self._est_mat_syncing = True
        try:
            key = self._est_mat_key()
            roof = self._est_roof_material.currentText()
            self._est_roofing_type.setCurrentText(roof)
            self._est_pb_roof_type.setCurrentText(
                'Metal panels' if roof == 'Metal' else 'Shingles')
            if key in ('carport', 'gazebo', 'porch', 'lean_to'):
                self._est_os_roof.setCurrentText(roof)
            wall_metal = 'Metal' in self._est_wall_material.currentText()
            cur = self._est_pb_siding.currentText()
            if wall_metal:
                self._est_pb_siding.setCurrentText('Metal panels')
            elif cur == 'Metal panels':
                self._est_pb_siding.setCurrentText('Board & batten')
            self._est_pb_siding_row.setVisible(key == 'pole_barn' and not wall_metal)
        finally:
            self._est_mat_syncing = False

    def _est_mat_from_legacy(self, kind: str, *_):
        """A preset or file set a type-specific combo: the unified combos
        follow it (only the combo that applies to the current type counts)."""
        if self._est_mat_syncing:
            return
        key = self._est_mat_key()
        self._est_mat_syncing = True
        try:
            if kind == 'roof_house' and key not in ('pole_barn', 'carport',
                                                     'gazebo', 'porch', 'lean_to'):
                self._est_roof_material.setCurrentText(
                    'Metal' if 'Metal' in self._est_roofing_type.currentText()
                    else 'Shingles')
            elif kind == 'roof_pb' and key == 'pole_barn':
                self._est_roof_material.setCurrentText(
                    'Shingles' if 'Shingle' in self._est_pb_roof_type.currentText()
                    else 'Metal')
            elif kind == 'roof_os' and key in ('carport', 'gazebo', 'porch', 'lean_to'):
                txt = self._est_os_roof.currentText()
                if txt in ('Metal', 'Shingles'):
                    self._est_roof_material.setCurrentText(txt)
            elif kind == 'wall_pb' and key == 'pole_barn':
                self._est_wall_material.setCurrentText(
                    'Metal panels' if 'Metal' in self._est_pb_siding.currentText()
                    else 'Siding')
        finally:
            self._est_mat_syncing = False
        self._est_mat_from_unified()

    def _est_apply_type_roof_rule(self, key: str):
        """Roof / roofing / siding boxes for a project type (B2 CP-UI-012 /
        GC-A18 house rule, GC F5 deck rule, B4-13 roof framing for a house).

        Called for the user's own type change, File > New and presets (Start a
        house), and -- with EST_B2_ROOF_RULE_ON_OPEN (owner 12:53, option a) --
        when a file opens, for the file's saved type (House when none is
        saved, as in B2). A saved include_roof is applied after it and wins.
        """
        if key in ('building', 'garage', 'shed'):
            # Structural roofing/roof-framing sensible for enclosed shells; a
            # house is drawn with a roof in 3D, so it is on its list too.
            self._est_chk_roof.setChecked(True)
            self._est_chk_roofing.setChecked(True)
            # Vents + ice & water: only where they were on before B2.
            self._est_chk_roof_extras.setChecked(key in ('garage', 'shed'))
            self._est_chk_siding.setChecked(True)
            self._est_chk_siding.setEnabled(True)
            # OWNER5 (GC-17 P1-S1): a shed is unheated: no drywall, insulation
            # or flooring by default (the user can still tick them).
            for _chk in (self._est_chk_drywall, self._est_chk_insulation,
                         self._est_chk_flooring):
                _chk.setChecked(key != 'shed')
        elif key == 'deck':
            # A deck has no roof: switching House -> Deck must not carry the
            # house's roof boxes over (GC F5; B4-13 deck has no roof framing).
            self._est_chk_roof.setChecked(False)
            self._est_chk_roofing.setChecked(False)
            self._est_chk_roof_extras.setChecked(False)

    def _est_apply_type_layout(self, btype: str):
        """Show/hide settings rows and apply sensible defaults for the project type."""
        key = _PROJECT_TYPE_KEY.get(btype, 'building')
        is_pb       = (key == 'pole_barn')
        is_deck     = (key == 'deck')
        is_open     = (key in _OPEN_STRUCT_KEYS)   # pergola/carport/gazebo/porch/lean_to
        is_enclosed = (key in _ENCLOSED_KEYS)      # building/garage/shed
        has_roof    = is_enclosed or key in ('carport', 'gazebo', 'porch', 'lean_to')
        uses_walls  = is_enclosed or is_deck
        std_sub     = is_enclosed or is_deck       # standard joist/post substructure

        # ── Doors & Windows — enclosed structures only ────────────────────
        self._est_sec_dwin.setVisible(is_enclosed)

        # ── Standard substructure (joists / posts / foundation) ───────────
        for w in (self._est_sec_substructure, self._est_fdn_row,
                  self._est_concrete_supply_row, self._est_truss_source_row,
                  self._est_wind_speed_row, self._est_wind_exposure_row,
                  self._est_ground_snow_row,
                  self._est_lumber_species_row,
                  self._est_post_sx_row, self._est_post_sy_row,
                  self._est_post_ht_row):
            w.setVisible(std_sub)
        self._est_joist_sz_row.setVisible(is_deck)
        self._est_floor_system_row.setVisible(is_enclosed)
        self._est_crawl_row.setVisible(is_enclosed)

        # Foundation options vary by type
        fdn_options = {
            'building': ['Posts (4x4)', 'Posts (6x6)', 'Footer & CMU Block',
                         'Concrete Pad (Slab)', 'Poured Concrete Wall'],
            'garage':   ['Concrete Pad (Slab)', 'Footer & CMU Block',
                         'Poured Concrete Wall'],
            'shed':     ['Posts (4x4)', 'Posts (6x6)', 'Concrete Pad (Slab)',
                         'Footer & CMU Block'],
            'deck':     ['Posts (4x4)', 'Posts (6x6)', 'Concrete Pad (Slab)'],
        }
        opts = fdn_options.get(key, [])
        if opts:
            self._est_foundation.blockSignals(True)
            cur = self._est_foundation.currentText()
            self._est_foundation.clear()
            self._est_foundation.addItems(opts)
            self._est_foundation.setCurrentText(cur if cur in opts else opts[0])
            self._est_foundation.blockSignals(False)
            if cur not in opts:
                self._canvas._project_foundation = None

        # ── Pole Barn fields ─────────────────────────────────────────────
        self._est_sec_pb.setVisible(is_pb)
        for r in (self._est_pb_col_size_row, self._est_pb_col_sp_row,
                  self._est_pb_col_embed_row, self._est_pb_col_ht_row,
                  self._est_pb_girt_sp_row,   self._est_pb_truss_sp_row,
                  self._est_pb_purlin_sp_row, self._est_pb_roof_color_row,
                  self._est_pb_wall_color_row,self._est_pb_trim_color_row,
                  self._est_pb_wainscot_row,  self._est_pb_wainscot_ht_row,
                  self._est_pb_wainscot_color_row,
                  self._est_pb_attached_heated_row,
                  self._est_pb_skirt_row,
                  self._est_pb_slab_row,      self._est_pb_band_row,
                  self._est_pb_hole_row,      self._est_pb_bags_row):
            r.setVisible(is_pb)
        if is_pb:
            self._est_sync_pb_wainscot_rows()
        self._est_apply_material_layout(key, is_enclosed, is_pb, has_roof)

        # ── Open Structure fields ────────────────────────────────────────
        self._est_sec_os.setVisible(is_open)
        for r in (self._est_os_post_size_row, self._est_os_post_ht_row,
                  self._est_os_post_sp_row, self._est_os_beam_row,
                  self._est_os_rafter_row, self._est_os_rafter_sp_row,
                  self._est_os_slat_sp_row, self._est_os_roof_row):
            r.setVisible(is_open)
        # Slat spacing only meaningful for a pergola (open slatted top)
        self._est_os_slat_sp_row.setVisible(key == 'pergola')

        # ── Decking / Subfloor ───────────────────────────────────────────
        for w in (self._est_sec_decking, self._est_deck_type_row):
            w.setVisible(std_sub)
        self._est_refill_surface(is_enclosed)
        self._est_brd_width_row.setVisible(std_sub and not is_enclosed)

        # ── Wall / Rail Framing ──────────────────────────────────────────
        self._est_sec_walls.setVisible(uses_walls)
        self._est_wall_mode_row.setVisible(uses_walls)
        if is_deck:
            self._est_surface_mode.setCurrentText('Rails')
        elif is_enclosed:
            self._est_surface_mode.setCurrentText('Walls')
        self._est_apply_wall_mode_rows()

        # ── Concrete & Footings ──────────────────────────────────────────
        show_conc = not is_pb
        self._est_sec_concrete.setVisible(show_conc)
        self._est_ftg_dia_row.setVisible(show_conc)
        self._est_ftg_depth_row.setVisible(show_conc)

        # ── Roof Framing ─────────────────────────────────────────────────
        self._est_sec_roof.setVisible(has_roof and not is_pb)
        self._est_roof_system_row.setVisible(has_roof and not is_pb)
        self._est_pitch_row.setVisible(has_roof and not is_pb)
        self._est_overhang_row.setVisible(has_roof and not is_pb)
        self._est_rafter_row.setVisible(has_roof and not is_pb)
        if has_roof and not is_pb:
            self._est_on_roof_system_changed(self._est_roof_system.currentText())
        else:
            self._est_truss_type_row.setVisible(False)
            self._est_truss_sp_row.setVisible(False)
            self._est_stick_style_row.setVisible(False)
            self._est_cathedral_row.setVisible(False)

        # ── Material Types ───────────────────────────────────────────────
        for w in (self._est_sec_mat_types, self._est_flooring_type_row,
                  self._est_siding_type_row,
                  self._est_wain_row, self._est_wain_ht_row,
                  self._est_wain_mat_row, self._est_wain_color_row,
                  self._est_wain_scope_row, self._est_ceiling_insul_row,
                  self._est_drywall_wall_row, self._est_drywall_ceiling_row):
            w.setVisible(is_enclosed)

        # ── Include checkboxes — interior trades only for enclosed types ──
        interior_checks = [
            self._est_chk_drywall, self._est_chk_insulation,
            self._est_chk_plumbing, self._est_chk_hvac,
            self._est_chk_electrical, self._est_chk_flooring,
            self._est_chk_siding, self._est_chk_trim,
        ]
        for chk in interior_checks:
            if is_enclosed:
                chk.setEnabled(True)
            else:
                chk.setChecked(False)
                chk.setEnabled(False)
        if is_pb:
            # OWNER5 (GC-17 P1-B0): a pole barn's wall cladding (metal panels,
            # trims, wall screws) is its siding, so the box stays usable and is
            # on for a new barn. While a file opens it stays as before; the
            # file's saved include_siding then wins.
            self._est_chk_siding.setEnabled(True)
            if not getattr(self, '_est_loading', False):
                self._est_chk_siding.setChecked(True)

        # cq-fix-integ (ruling 2026-12-06 11:44, b4b wins): B2's house/deck roof
        # rule runs only on File > New, Start a house / a preset, or the user's
        # own type change -- never while a file opens or reopens, so old files
        # open unchanged and a re-saved file reopens with the same takeoff.
        # Garage/shed keep the rule on load as in 0671be9 (base already did it).
        # Owner 12:53 (option a): EST_B2_ROOF_RULE_ON_OPEN runs it on open too.
        if (key in ('garage', 'shed') or EST_B2_ROOF_RULE_ON_OPEN
                or not getattr(self, '_est_loading', False)):
            self._est_apply_type_roof_rule(key)

        self._est_refresh_rail()

        # ── Per-type default values (applied once on switch) ─────────────
        if is_open:
            # Reasonable post heights for open structures
            self._est_os_post_ht.setValue({'pergola': 8.0, 'carport': 9.0,
                                           'gazebo': 8.0, 'porch': 8.0,
                                           'lean_to': 8.0}.get(key, 8.0))
            self._est_os_roof.setCurrentText(
                'Open (slats)' if key == 'pergola' else 'Metal'
                if key == 'carport' else 'Shingles')

    # ── Preset dropdowns ──────────────────────────────────────────────────────

    def _est_on_preset_cat_changed(self, idx: int):
        """Repopulate the preset dropdown for the chosen category."""
        if not (0 <= idx < len(_EST_PRESET_GROUPS)):
            return
        self._est_cur_presets = _EST_PRESET_GROUPS[idx][1]
        self._est_preset_sel.blockSignals(True)
        self._est_preset_sel.clear()
        self._est_preset_sel.addItems([lbl for lbl, _ in self._est_cur_presets])
        for i, (_lbl, preset) in enumerate(self._est_cur_presets):
            preset = preset or {}
            tip = str(preset.get('_desc') or '').strip()
            aka = [a for a in (preset.get('_aka') or []) if a]
            if aka and aka[0] not in tip:
                tip = f'{aka[0]}\n{tip}'.strip() if tip else aka[0]
            if tip:
                self._est_preset_sel.setItemData(
                    i, tip, Qt.ItemDataRole.ToolTipRole)
        self._est_preset_sel.blockSignals(False)
        self._est_preset_sel.setCurrentIndex(0)
        self._est_on_preset_sel_changed(0)

    def _est_on_preset_sel_changed(self, idx: int):
        """Keep the hint in sync with the current drawing and settings."""
        self._est_refresh_preset_blurb()

    def _est_refresh_preset_blurb(self):
        """Show current plan/settings in the preset hint, not a stale preset desc.

        Canned preset dimensions (for example 116x50, walls 9 ft) stay on the
        preset item tooltip so Load still previews them, but the visible hint
        follows the drawing and the estimator widgets.
        """
        label = getattr(self, '_est_preset_desc', None)
        if label is None:
            return
        from estimator import describe_footprint
        from items import RoomItem, parse_story
        parts = []
        kind_map = {
            'House - Single Story': 'house',
            'House - Two Story': 'two-story house',
            'Cabin': 'cabin',
            'Tiny Home': 'tiny home',
            'Workshop': 'workshop',
            'Sunroom': 'sunroom',
            'Garage - Detached': 'garage',
            'Garage - Attached': 'garage',
            'Shed': 'shed',
            'Barn (Pole Barn)': 'pole barn',
            'Deck': 'deck',
            'Covered Porch': 'porch',
            'Lean-To': 'lean-to',
            'Pergola': 'pergola',
            'Carport': 'carport',
            'Gazebo': 'gazebo',
        }
        btype = self._est_bldg_type.currentText() if hasattr(self, '_est_bldg_type') else ''
        kind = kind_map.get(btype, 'building')
        rooms = []
        if hasattr(self, '_est_plan_items'):
            rooms = [it.to_dict() for it in self._est_plan_items()
                     if isinstance(it, RoomItem)]
        if kind == 'house' and any(
                parse_story(d.get('_story', 1), 1) >= 2 for d in rooms):
            kind = 'two-story house'
        if rooms:
            fp = describe_footprint(rooms, kind)
            if fp:
                parts.append(fp)
        key = _PROJECT_TYPE_KEY.get(btype, 'building')
        if key == 'pole_barn' and hasattr(self, '_est_pb_col_ht'):
            parts.append(f"walls {self._est_pb_col_ht.value():g} ft")
        elif key in _OPEN_STRUCT_KEYS and hasattr(self, '_est_os_post_ht'):
            parts.append(f"posts {self._est_os_post_ht.value():g} ft")
        elif hasattr(self, '_est_ceil_ht'):
            parts.append(f"walls {self._est_ceil_ht.value():g} ft")
        fdn_row = getattr(self, '_est_fdn_row', None)
        if hasattr(self, '_est_foundation') and (fdn_row is None or not fdn_row.isHidden()):
            fdn = self._est_foundation.currentText().strip()
            if fdn:
                parts.append(fdn)
        pitch_row = getattr(self, '_est_pitch_row', None)
        if hasattr(self, '_est_pitch') and (pitch_row is None or not pitch_row.isHidden()):
            pitch = self._est_pitch.currentText().strip()
            if pitch:
                parts.append(f"{pitch} roof")
        oh_row = getattr(self, '_est_overhang_row', None)
        if hasattr(self, '_est_rafter_overhang') and (oh_row is None or not oh_row.isHidden()):
            oh = self._est_rafter_overhang.value()
            parts.append(f"overhang {oh:g} in")
        label.setText(' · '.join(parts))

    def _est_set_presets_enabled(self, on: bool):
        """Show or hide the preset picker. The drawing and settings stay as they are."""
        for widget in (
            self._est_preset_lbl, self._est_preset_cat, self._est_preset_sel,
            self._est_preset_load_btn, self._est_autodraw_plan, self._est_preset_desc,
        ):
            widget.setVisible(bool(on))

    def _est_load_selected_preset(self):
        """Apply the selected preset to the dock and produce its materials list."""
        if not self._est_presets_on.isChecked():
            return
        presets = getattr(self, '_est_cur_presets', [])
        idx = self._est_preset_sel.currentIndex()
        if not (0 <= idx < len(presets)):
            return
        self._est_apply_preset(presets[idx][1])

    def _est_apply_preset(self, preset: dict):
        """Load a KY/IRC-code preset into the estimator widgets and calculate.

        Replacing an auto-drawn plan is ONE undo step: the remove and the new
        load sit in one macro, so a single Ctrl+Z brings the previous plan back
        (Wren gate 6d)."""
        with self._keeping_preset_tags():
            n_old = len(self._preset_plan_top_items())
            if not n_old:
                return self._est_apply_preset_body(preset)
            stack = self._canvas._undo_stack
            stack.beginMacro(f'Replace preset plan ({n_old} item(s))')
            try:
                return self._est_apply_preset_body(preset)
            finally:
                stack.endMacro()

    def _keeping_preset_tags(self):
        """Pushes made by the estimator page itself (preset load, size rows,
        section labels, Materials edits) are not builder edits of the preset
        plan; they keep its _preset_plan tags (CP-UI-001)."""
        keep = getattr(self._canvas._undo_stack, 'keeping_preset_tags', None)
        if keep is None:
            import contextlib
            return contextlib.nullcontext()
        return keep()

    def _est_push_keep_tags(self, cmd):
        _est_push_keep_tags(self, cmd)

    def _est_apply_preset_body(self, preset: dict):
        p = dict(preset)
        p.pop('_desc', None)
        self._est_loading = True
        fp_key = p.pop('_floorplan', None)
        draw_key = p.pop('_draw', None)
        lib_items = p.pop('_items', None)
        lib_cover = p.pop('_deck_cover', None)
        p.pop('_case', None)
        if draw_key == 'items':
            # Library drawings set the deck surface / cover they were drawn with.
            o = dict(_DECK_OPTS_DEFAULT)
            if isinstance(lib_cover, dict) and lib_cover.get('style') in ('awning', 'pergola'):
                o.update(cover=lib_cover['style'],
                         cover_roofing=lib_cover.get('roofing', 'metal'),
                         cover_pitch=float(lib_cover.get('pitch', 2.0)))
            self._deck_opts = o
        # Clear any previously auto-drawn preset plan so a shell preset isn't
        # taken off from leftover rooms.  The operator's own items are kept.
        self._remove_preset_plan_items()
        # 1) Building type first — sets section visibility and per-type defaults.
        label = p.pop('_type_label', None)
        if label:
            self._est_bldg_type.blockSignals(True)
            _combo_set_text(self._est_bldg_type, label)
            self._est_bldg_type.blockSignals(False)
            self._est_on_type_changed(self._est_bldg_type.currentText())
            # cq-fix-integ: a preset (Start a house) is a new plan, so it gets the
            # type's roof boxes; the preset's own includes (step 4) still win.
            self._est_apply_type_roof_rule(
                _PROJECT_TYPE_KEY.get(self._est_bldg_type.currentText(), 'building'))

        # 2) Footprint sections (floor-plan).
        secs = p.pop('building_sections', None)
        if secs:
            for rd in list(self._est_sections_rows):
                rd['widget'].setParent(None)
                rd['widget'].deleteLater()
            self._est_sections_rows.clear()
            for s in secs:
                self._est_add_section_row(
                    s.get('label', 'Main'),
                    float(s.get('width_ft', 20)),
                    float(s.get('length_ft', 30)))

        # 2b) Door/window schedule.  Replace the preset-supplied openings but
        #     KEEP any the operator added by hand so a preset never wipes them.
        d_specs = p.pop('door_specs', None) or []
        w_specs = p.pop('window_specs', None) or []
        for r in list(self._est_openings_rows):
            if not r.get('user'):
                r['widget'].setParent(None)
                r['widget'].deleteLater()
        self._est_openings_rows = [r for r in self._est_openings_rows if r.get('user')]
        for s in d_specs:
            self._est_add_opening('door', s['width_in'], s['height_in'],
                                  _fmt_wh(s['width_in'], s['height_in']),
                                  s.get('qty', 1))
        for s in w_specs:
            self._est_add_opening('window', s['width_in'], s['height_in'],
                                  _fmt_wh(s['width_in'], s['height_in']),
                                  s.get('qty', 1))

        # 3) Foundation (its option list depends on the type set above).
        fdn = p.pop('_foundation_label', None)
        if fdn is not None and self._est_foundation.findText(fdn) >= 0:
            self._est_foundation.setCurrentText(fdn)

        # 4) Trade include checkboxes.
        inc = p.pop('includes', {}) or {}
        inc_widgets = {
            'substructure': self._est_chk_substructure,
            'decking': self._est_chk_decking, 'walls': self._est_chk_walls,
            'hardware': self._est_chk_hardware, 'concrete': self._est_chk_concrete,
            'roof': self._est_chk_roof, 'roofing': self._est_chk_roofing,
            'roof_extras': self._est_chk_roof_extras,
            'drywall': self._est_chk_drywall, 'insulation': self._est_chk_insulation,
            'flooring': self._est_chk_flooring,
            'doors_windows': self._est_chk_doors_windows,
            'siding': self._est_chk_siding, 'trim': self._est_chk_trim,
            'finish': self._est_chk_finish, 'electrical': self._est_chk_electrical,
            'plumbing': self._est_chk_plumbing, 'hvac': self._est_chk_hvac,
            'fixtures': self._est_chk_fixtures,
        }
        for name, chk in inc_widgets.items():
            if name in inc:
                chk.setEnabled(True)
                chk.setChecked(bool(inc[name]))
        if 'roofing' in inc and 'roof_extras' not in inc:
            # A preset/file that asks for roofing gets the vents and ice
            # barrier it always got (only the start-up default is off).
            self._est_chk_roof_extras.setChecked(bool(inc['roofing']))

        # 5) Scalar / combo settings (inverse of _build_est_settings).
        truss_label   = {v: k for k, v in _TRUSS_TYPE_KEY.items()}
        os_roof_label = {v: k for k, v in _OS_ROOF_MAP.items()}
        floor_label   = {'lvp': 'LVP', 'tile': 'Tile', 'carpet': 'Carpet',
                         'hardwood': 'Hardwood'}
        siding_label  = {'vinyl': 'Vinyl', 'hardie': 'Hardie / fiber cement',
                         'wood': 'Wood'}
        pb_clad_label = {'metal': 'Metal panels', 'board_batten': 'Board & batten',
                         'lp_smartside': 'LP SmartSide'}
        pb_skirt_label = {'pt_skirt': 'Pressure-treated skirt board',
                          'grade_beam': 'Concrete grade beam', 'none': 'None'}
        pb_floor_label = {'concrete': 'Full concrete floor', 'gravel': 'Gravel floor',
                          'none': 'None'}
        setters = {
            'joist_size':        lambda v: self._est_joist_sz.setCurrentText(v),
            'crawl_space_ht_in': lambda v: self._est_crawl_ht.setValue(float(v)),
            'post_spacing_x_ft': lambda v: self._est_post_sx.setValue(float(v)),
            'post_spacing_y_ft': lambda v: self._est_post_sy.setValue(float(v)),
            'post_height_ft':    lambda v: self._est_post_ht.setValue(float(v)),
            'stud_size':         lambda v: self._est_stud_sz.setCurrentText(v),
            'stud_spacing':      lambda v: self._est_stud_sp.setCurrentText(f'{int(v)}" o.c.'),
            'ceiling_ht_ft':     lambda v: self._est_ceil_ht.setValue(float(v)),
            'plate_count':       lambda v: self._est_plates.setCurrentText(
                                     'Double (2)' if int(v) >= 2 else 'Single (1)'),
            'surface_mode':      lambda v: self._est_surface_mode.setCurrentText(
                                     _SURFACE_MODE_LABEL.get(v, 'Walls')),
            'rail_cap_size':     lambda v: self._est_rail_cap.setCurrentText(
                                     '2x8 laid flat' if str(v).startswith('2x8')
                                     else '2x6 laid flat'),
            'roof_framing':      lambda v: self._est_roof_system.setCurrentText(
                                     'Trusses' if v == 'truss' else 'Stick built'),
            'cathedral_ceiling': lambda v: self._est_cathedral.setChecked(bool(v)),
            'stick_roof_style':  lambda v: self._est_set_stick_roof_style(v),
            'truss_type':        lambda v: self._est_truss_type.setCurrentText(
                                     truss_label.get(v, 'Fink (common)')),
            'truss_spacing_in':  lambda v: self._est_truss_sp.setCurrentText(f'{int(v)}" o.c.'),
            'roof_pitch':        lambda v: self._est_pitch.setCurrentText(f'{int(v)}/12'),
            'rafter_spacing':    lambda v: self._est_rafter_sp.setCurrentText(f'{int(v)}" o.c.'),
            'rafter_overhang_ft':lambda v: self._est_set_rafter_overhang_ft(v),
            'footing_dia_in':    lambda v: self._est_set_footing_dia(v),
            'footing_depth_in':  lambda v: self._est_ftg_depth.setValue(float(v)),
            'concrete_supply':   lambda v: self._est_set_concrete_supply(v),
            'truss_source':      lambda v: self._est_set_truss_source(v),
            'wind_speed_mph':    lambda v: self._est_set_wind_speed(v),
            'wind_exposure':     lambda v: self._est_set_wind_exposure(v),
            'ground_snow_psf':   lambda v: self._est_set_ground_snow(v),
            'prefer_2ply_beams': lambda v: self._est_set_prefer_2ply_beams(v),
            'lumber_species':    lambda v: self._est_set_lumber_species(v),
            'floor_system':      lambda v: self._est_pick_data(self._est_floor_system, v),
            'wall_insul':        lambda v: self._est_wall_insul.setCurrentText(
                                     'R-15' if '15' in str(v) else 'R-13'),
            'decking_type':      lambda v: self._est_set_surface(v),
            'deck_board_width':  lambda v: self._est_brd_width.setValue(float(v)),
            'flooring_type':     lambda v: self._est_flooring_type.setCurrentText(
                                     floor_label.get(v, 'LVP')),
            'siding_type':       lambda v: self._est_set_siding_family(v),
            'siding_profile':    lambda v: self._est_pick_data(self._est_siding_type, _siding_profile_id(v)),
            'roofing_type':      lambda v: self._est_roofing_type.setCurrentText(
                                     'Metal' if v == 'metal' else 'Shingles'),
            'ceiling_insul_r':   lambda v: self._est_set_ceiling_r(int(v)),
            'attic_insul':       lambda v: self._est_set_attic(v),
            'waste_pct':         lambda v: self._est_waste.setValue(float(v)),
            'os_post_size':      lambda v: self._est_os_post_size.setCurrentText(v),
            'os_post_height_ft': lambda v: self._est_os_post_ht.setValue(float(v)),
            'os_post_spacing_ft':lambda v: self._est_os_post_sp.setValue(float(v)),
            'os_beam_size':      lambda v: self._est_os_beam.setCurrentText(v),
            'os_rafter_size':    lambda v: self._est_os_rafter.setCurrentText(v),
            'os_rafter_spacing_in': lambda v: self._est_os_rafter_sp.setCurrentText(f'{int(v)}" o.c.'),
            'os_slat_spacing_in':lambda v: self._est_os_slat_sp.setValue(float(v)),
            'os_roof_type':      lambda v: self._est_os_roof.setCurrentText(
                                     os_roof_label.get(v, 'Open (slats)')),
            'pb_col_size':       lambda v: self._est_pb_col_size.setCurrentText(v),
            'pb_col_spacing_ft': lambda v: self._est_pb_col_sp.setValue(float(v)),
            'pb_col_embed_ft':   lambda v: self._est_pb_col_embed.setValue(float(v)),
            'pb_col_height_ft':  lambda v: self._est_pb_col_ht.setValue(float(v)),
            'pb_girt_spacing_in':lambda v: self._est_pb_girt_sp.setCurrentText(f'{int(v)}" o.c.'),
            'pb_truss_spacing_ft':lambda v: self._est_pb_truss_sp.setCurrentText(f'{int(v)} ft'),
            'pb_purlin_spacing_in':lambda v: self._est_pb_purlin_sp.setCurrentText(f'{int(v)}" o.c.'),
            'pb_roof_cladding':  lambda v: self._est_pb_roof_type.setCurrentText(
                                     pb_clad_label.get(v, 'Metal panels')),
            'pb_wall_cladding':  lambda v: self._est_pb_siding.setCurrentText(
                                     pb_clad_label.get(v, 'Metal panels')),
            'pb_skirt_type':     lambda v: self._est_pb_skirt.setCurrentText(
                                     pb_skirt_label.get(v, 'Pressure-treated skirt board')),
            'pb_floor_type':     lambda v: self._est_pb_slab.setCurrentText(
                                     pb_floor_label.get(v, 'Gravel floor')),
            'pb_band_size':      lambda v: self._est_set_pb_band_size(v),
            'pb_hole_dia_in':    lambda v: self._est_set_pb_hole_dia(v),
            'pb_bags_per_hole':  lambda v: self._est_set_pb_bags(v),
            'pb_roof_color':     lambda v: self._est_set_pb_color('roof', v),
            'pb_wall_color':     lambda v: self._est_set_pb_color('wall', v),
            'pb_trim_color':     lambda v: self._est_set_pb_color('trim', v),
            'pb_wainscot':       lambda v: self._est_set_pb_wainscot(v),
            'pb_attached_or_heated': lambda v: self._est_set_pb_attached_heated(v),
            'pb_wainscot_height_ft': lambda v: self._est_set_pb_wainscot_ht(v),
            'pb_wainscot_color': lambda v: self._est_set_pb_color('wainscot', v),
            'drywall_wall_in':   lambda v: self._est_set_drywall_in(self._est_drywall_wall, v),
            'drywall_ceiling_in': lambda v: self._est_set_drywall_in(self._est_drywall_ceiling, v),
        }
        deferred = []
        for k, v in p.items():
            if k in ('attic_insul', 'siding_profile'):
                deferred.append((k, v))
                continue
            fn = setters.get(k)
            if fn is not None:
                try:
                    fn(v)
                except Exception:
                    _crash_log.note_swallowed('mainwindow.MainWindow._est_apply_preset_body')
                    pass
        for k, v in deferred:
            fn = setters.get(k)
            if fn is not None:
                try:
                    fn(v)
                except Exception:
                    _crash_log.note_swallowed('mainwindow.MainWindow._est_apply_preset_body')
                    pass

        # 6) Refresh truss/rafter row visibility to match the roof system.
        self._est_on_roof_system_changed(self._est_roof_system.currentText())

        # 7) Auto-expand the sections that apply to this preset so the loaded
        #    values are visible for review/editing.
        for sec in (self._est_sec_dwin, self._est_sec_substructure,
                    self._est_sec_pb, self._est_sec_os, self._est_sec_decking,
                    self._est_sec_walls, self._est_sec_concrete,
                    self._est_sec_roof, self._est_sec_mat_types):
            if not sec.isHidden():
                sec.set_expanded(True)

        # 7b) Draw the selected building and frame it. The canvas opens on the
        #     far corner of the sheet, so a plan placed at the origin is easy
        #     to miss unless the view moves to it.
        if self._est_autodraw_plan.isChecked():
            secs = self._est_get_sections()
            items = []
            if draw_key == 'items' and lib_items:
                self._est_scope.setCurrentText('Full project')
                items = self._est_make_library_items(lib_items)
            elif draw_key == 'indent_116':
                self._est_scope.setCurrentText('Full project')
                items = self._est_make_indent_116()
            elif fp_key and secs:
                self._est_scope.setCurrentText('Full project')
                items = self._est_make_floorplan(
                    fp_key, secs[0]['width_ft'], secs[0]['length_ft'])
            elif secs:
                items = self._est_make_shell(secs)
            if items:
                self._est_commit_plan(items)
                self._sync_open_3d(reset=True)

        # 8) The drawing is now the plan. Copy its real size and openings
        #    back into the panel, then build the materials list.
        self._est_loading = False
        self._est_on_drawing_changed()

    def _est_make_floorplan(self, program_key: str, w_ft: float, l_ft: float):
        """Editable room layout for a floor-plan preset."""
        items = []
        if program_key in _FP_TWO_STORY:
            _sfx, main_bands, upper_bands = _FP_TWO_STORY[program_key]
            main_items, upper_items = _build_floorplan_2s(
                w_ft, l_ft, main_bands, upper_bands)
            items.extend(main_items)
            for it in upper_items:
                it._estimate_ignore = True   # 2nd floor drawn as reference only
                items.append(it)
        elif program_key in _FP_LAYOUTS:
            items = _build_floorplan(w_ft, l_ft, _FP_LAYOUTS[program_key][1])
        return items

    def _est_make_library_items(self, dicts):
        """Canvas items for an owner test drawing preset (item dicts, inches)."""
        import copy as _copy
        import uuid as _uuid
        loaders = self._canvas._loader_classes()
        items = []
        from door_styles import with_door_context
        bt = (_PROJECT_TYPE_KEY.get(self._est_bldg_type.currentText(), 'building')
              if hasattr(self, '_est_bldg_type') else None)
        for d in with_door_context(list(dicts or []), bt):
            cls = loaders.get(d.get('type'))
            if cls is None:
                continue
            d = _copy.deepcopy(d)
            d.setdefault('id', str(_uuid.uuid4()))   # each load is a new drawing
            items.append(cls.from_dict(d))
        return items

    def _est_make_indent_116(self):
        """116×50, 9 ft front indent, 56×41 second story, both roofs 4/12.

        The ridge runs along the 116 ft front and sits on the centerline of
        the 50 ft depth. The 9 ft bay in front of the second story is that
        same 4/12, so the first-floor roof is one plane across the full
        width. The upper front run is 16 ft, so a true 4/12 puts the peak
        14 ft 4 in above the second floor. The upper back run is 25 ft, so
        that slope is shallower and still meets the same ridge.
        """
        from items import RoomItem, WallItem, RoofItem
        ft = 12.0
        width, depth = 116 * ft, 50 * ft
        indent, up_w, up_d = 9 * ft, 56 * ft, 41 * ft
        wing = (width - up_w) / 2.0
        plate1, plate2 = 9 * ft, 18 * ft
        ridge_y = depth / 2.0
        ridge_at = (ridge_y - indent) / up_d
        items = []

        def room(x, y, w, h, label, story=1, elev=None):
            it = RoomItem(w, h)
            it.label = label
            it.story = story
            it.elev_in = elev
            it.setPos(x, y)
            items.append(it)

        def wall(x1, y1, x2, y2, story=1, elev=None, height=None):
            it = WallItem(x1, y1, x2, y2, 'exterior_6')
            it.story = story
            it.elev_in = elev
            it.height_in = height
            items.append(it)

        def roof(x, y, w, h, plate, story, label, at=None):
            it = RoofItem(w, h, 4)
            it.label = label
            it.story = story
            it.plate_in = plate
            it.ridge = 'x'
            it.ridge_at = at
            it.overhang_in = 12.0
            it.setPos(x, y)
            items.append(it)

        room(0, 0, wing, depth, 'Left wing')
        room(wing, indent, up_w, up_d, 'Center')
        room(wing + up_w, 0, wing, depth, 'Right wing')
        room(wing, indent, up_w, up_d, 'Second story', 2, plate1)
        outline = [
            (0, 0, wing, 0),
            (wing, 0, wing, indent),
            (wing, indent, wing + up_w, indent),
            (wing + up_w, indent, wing + up_w, 0),
            (wing + up_w, 0, width, 0),
            (width, 0, width, depth),
            (width, depth, 0, depth),
            (0, depth, 0, 0),
        ]
        for x1, y1, x2, y2 in outline:
            wall(x1, y1, x2, y2, 1, None, plate1)
        wall(wing, indent, wing + up_w, indent, 2, plate1, plate1)
        wall(wing + up_w, indent, wing + up_w, depth, 2, plate1, plate1)
        wall(wing + up_w, depth, wing, depth, 2, plate1, plate1)
        wall(wing, depth, wing, indent, 2, plate1, plate1)
        roof(0, 0, wing, depth, plate1, 1, 'Main roof')
        roof(wing, 0, up_w, indent, plate1, 1, 'Main roof', ridge_y / indent)
        roof(wing + up_w, 0, wing, depth, plate1, 1, 'Main roof')
        roof(wing, indent, up_w, up_d, plate2, 2, 'Upper roof', ridge_at)
        return items

    def _est_make_shell(self, sections: list):
        """A labelled footprint for a preset that has no room layout.
        One room and four exterior walls per section, plus the preset's
        doors on the front and windows on the back."""
        from items import RoomItem, WallItem, DoorItem, WindowItem
        items = []
        x0 = 0.0
        gap = 48.0
        first = True
        doors, windows = self._est_get_openings()
        for s in sections:
            w = max(48.0, float(s.get('width_ft', 20)) * 12.0)
            h = max(48.0, float(s.get('length_ft', 30)) * 12.0)
            room = RoomItem(w, h)
            room.label = s.get('label') or 'Main'
            room.setPos(x0, 0.0)
            items.append(room)
            items.append(WallItem(x0, 0, x0 + w, 0, 'exterior_6'))
            items.append(WallItem(x0 + w, 0, x0 + w, h, 'exterior_6'))
            items.append(WallItem(x0 + w, h, x0, h, 'exterior_6'))
            items.append(WallItem(x0, h, x0, 0, 'exterior_6'))
            if first:
                def spread(span, specs):
                    openings = []
                    for spec in specs:
                        for _ in range(max(1, int(spec.get('qty', 1)))):
                            openings.append((float(spec['width_in']),
                                             float(spec.get('height_in', 80))))
                    edge = 18.0
                    usable = span - 2 * edge
                    while openings and sum(o[0] for o in openings) > usable:
                        openings.pop()
                    if not openings or usable <= 0:
                        return []
                    gap_in = (usable - sum(o[0] for o in openings)) / (len(openings) + 1)
                    left = edge + gap_in
                    placed = []
                    for width, height in openings:
                        placed.append((left, width, height))
                        left += width + gap_in
                    return placed

                for left, width, height in spread(w, doors):
                    door = DoorItem(width, height)
                    door.setPos(x0 + left, 0.0)
                    items.append(door)
                for left, width, height in spread(w, windows):
                    win = WindowItem(width, 0, height)
                    win.setPos(x0 + left, h)
                    items.append(win)
                first = False
            x0 += w + gap
        return items

    def _preset_plan_top_items(self) -> list:
        scene = self._canvas.scene()
        tagged = [it for it in scene.items() if getattr(it, '_preset_plan', False)]
        return [it for it in tagged
                if not (it.parentItem() is not None
                        and getattr(it.parentItem(), '_preset_plan', False))]

    def _remove_preset_plan_items(self) -> int:
        """Remove the auto-drawn preset plan as ONE undo step (CP-UI-001).

        Ctrl+Z brings back the previous plan, including edits made to it."""
        scene = self._canvas.scene()
        top = self._preset_plan_top_items()
        if not top:
            return 0
        cmd = _DeleteCmd(scene, top)
        cmd.setText(f'Replace preset plan ({len(top)} item(s))')
        self._canvas._undo_stack.push(cmd)
        return len(top)

    def _est_commit_plan(self, items: list):
        """Put a generated plan on the canvas and frame it."""
        scene = self._canvas.scene()
        stack = self._canvas._undo_stack
        stack.beginMacro('Load floor plan')
        for it in items:
            it._preset_plan = True
            scene.addItem(it)               # _AddCmd expects it already in scene
            stack.push(_AddCmd(scene, it))
        stack.endMacro()
        self._canvas.bind_openings_in_place(items)
        self._canvas.zoom_fit()
        self._refresh_sheet_start()

    def _est_draw_floorplan(self, program_key: str, w_ft: float, l_ft: float):
        """Auto-draw an editable room layout for a floor-plan preset.

        Replacing a plan is ONE undo step: remove + load sit in one macro, so a
        single Ctrl+Z brings the previous plan back (Wren gate 6d)."""
        with self._keeping_preset_tags():
            n_old = len(self._preset_plan_top_items())
            if not n_old:
                items = self._est_make_floorplan(program_key, w_ft, l_ft)
                if items:
                    self._est_commit_plan(items)
                return
            stack = self._canvas._undo_stack
            stack.beginMacro(f'Replace preset plan ({n_old} item(s))')
            try:
                self._remove_preset_plan_items()
                items = self._est_make_floorplan(program_key, w_ft, l_ft)
                if items:
                    self._est_commit_plan(items)
            finally:
                stack.endMacro()

    def _scene_dicts_for_3d(self, uids=False):
        from items import GroupItem
        out = []
        if uids:
            # Quick 3D picking: runtime ids only, never saved.
            self._3d_uid_items = {}
        for i in self._canvas.scene().items():
            if not hasattr(i, 'to_dict') or isinstance(i, GroupItem):
                continue
            d = i.to_dict()
            # A 2-story preset draws the upper plan beside the main plan and
            # marks it estimate-only. 3D stacks that plan on top of the first.
            if getattr(i, '_estimate_ignore', False):
                d['_upper_ref'] = True
            try:
                if getattr(i, 'item_type', '') == 'door' and i.garage_to_house():
                    d['_garage_house'] = True      # Colonial walk bug 8: no front walk to it
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._scene_dicts_for_3d')
            if uids:
                d['_uid3d'] = len(self._3d_uid_items)
                self._3d_uid_items[d['_uid3d']] = i
            out.append(d)
        return out

    def _build_3d_faces(self, style='gable', foundation=None, stories=None,
                        shutters=None, deck='none', deck_depth_in=144,
                        rich=None, hide_upper=None):
        """Build the 3D model from the drawing as it is right now.

        ``rich`` (Quick 3D) adds runtime pick ids, per-wall finishes and real
        window / door units. None follows the open 3D window's renderer.
        """
        from viewer3d import build_model
        if rich is None:
            dlg = getattr(self, '_viewer3d_dialog', None)
            rich = getattr(dlg, 'renderer_kind', 'classic') in ('quick', 'denngl')
        dicts = self._scene_dicts_for_3d(uids=bool(rich))
        _bpick = self._plan_bldg_get('roof_style_3d')
        if _bpick in _BLDG_ROOF_PICK_KEYS and style == _bpick:
            # Cape Cod walk bug 10: a building Hip pick reaches drawn roof pieces (each
            # hipped at its own plate); a piece's own Roof style still wins.
            # Barndo walk bug 1: every building pick (Shed, Flat, Gambrel, Mansard too)
            # reaches the drawn pieces the way the plan draws them (RoofItem.effective_style).
            dicts = [dict(d, roof_style=_bpick)
                     if (d.get('type') == 'roof' and not d.get('roof_style')
                         and not d.get('dormer')) else d
                     for d in dicts]
        bkey = _PROJECT_TYPE_KEY.get(self._est_bldg_type.currentText(), 'building')
        wall_h = float(self._est_ceil_ht.value()) * 12.0
        structure = 'stick'
        pole = None
        if bkey == 'pole_barn':
            structure = 'pole'
            wall_h = float(self._est_pb_col_ht.value()) * 12.0
            size = self._est_pb_col_size.currentText()
            face = 5.5
            if size.startswith(('6x8', '8x8')):
                face = 7.25
            elif size.startswith('8x10'):
                face = 7.5
            elif 'steel' in size.lower():
                face = 6.0
            girt_map = {
                '24" o.c.': 24.0, '36" o.c.': 36.0,
                '48" o.c.': 48.0, '60" o.c.': 60.0,
            }
            try:
                truss_ft = float(self._est_pb_truss_sp.currentText().split()[0])
            except (TypeError, ValueError):
                truss_ft = 4.0
            try:
                purlin_in = float(str(self._est_pb_purlin_sp.currentText()).split('"')[0])
            except (TypeError, ValueError, AttributeError):
                purlin_in = 24.0
            skirt_txt = ''
            if hasattr(self, '_est_pb_skirt'):
                skirt_txt = str(self._est_pb_skirt.currentText() or '')
            skirt = 'none' if 'none' in skirt_txt.lower() else (
                'grade_beam' if 'grade' in skirt_txt.lower() else 'pt_skirt')
            pb_siding_txt = ''
            if hasattr(self, '_est_pb_siding'):
                pb_siding_txt = str(self._est_pb_siding.currentText() or '')
            wall_cladding = 'metal'
            low = pb_siding_txt.lower()
            if 'board' in low or 'batten' in low:
                wall_cladding = 'board_batten'
            elif 'smart' in low or 'lp' in low:
                wall_cladding = 'lp_smartside'
            pole = {
                'col_in': float(self._est_pb_col_sp.value()) * 12.0,
                'girt_in': girt_map.get(self._est_pb_girt_sp.currentText(), 36.0),
                'truss_in': truss_ft * 12.0,
                'face': face,
                'embed_in': float(self._est_pb_col_embed.value()) * 12.0,
                'purlin_in': purlin_in,
                'skirt': skirt,
                'band_size': (str(self._est_pb_band_size.currentData() or '')
                              if hasattr(self, '_est_pb_band_size') else ''),
                'wall_cladding': wall_cladding,
                'roof_color': self._est_pb_color_hex('roof'),
                'wall_color': self._est_pb_color_hex('wall'),
                'trim_color': self._est_pb_color_hex('trim'),
                'wainscot': bool(self._est_pb_wainscot.isChecked())
                    if hasattr(self, '_est_pb_wainscot') else False,
                'wainscot_height_ft': float(self._est_pb_wainscot_ht.value())
                    if hasattr(self, '_est_pb_wainscot_ht') else 3.0,
                'wainscot_color': self._est_pb_color_hex('wainscot'),
            }
        ps = self._project_settings()
        pitch = int(ps.roof_pitch)
        eave = float(self._est_rafter_overhang.value())
        # One source (CQ-21 Batch 4): the 3D framing reads the estimator's settings.
        est_settings = self._build_est_settings()
        if foundation is None:
            # CQ-06: the Materials-page foundation is the one source (the takeoff is the
            # contract). A saved 3D key only counts for the 3D-only kinds (basement,
            # grade); basement items start at Basement when nothing was saved (cq-r5 I).
            from canvas import _items_have_basement
            from viewer3d import framing_layout as _fl
            saved = getattr(self._canvas, '_project_foundation', None)
            foundation = _fl.resolve_foundation(
                est_settings, saved, _items_have_basement(dicts))
        has_upper = any(d.get('_upper_ref') for d in dicts)
        item_stories = 1
        for d in dicts:
            try:
                from items import parse_story as _parse_story
                item_stories = max(item_stories, _parse_story(d.get('_story', 1), 1))
            except (TypeError, ValueError):
                pass
        if stories is None:
            stories = 2 if (
                self._est_bldg_type.currentText() in _TWO_STORY_LABELS
                or has_upper or item_stories >= 2
            ) else 1
        else:
            want = int(stories)
            stories = max(want, item_stories)
            if hide_upper is None:
                # Colonial walk bug 5: the 3D window's Upper floor box turned off by the
                # owner really hides the upper floor (it used to come straight back).
                dlg3 = getattr(self, '_viewer3d_dialog', None)
                hide_upper = want < stories and bool(getattr(dlg3, '_upper_user_off', False))
        full_stories = int(stories)
        if hide_upper and full_stories >= 2:
            from items import parse_story as _ps_hide
            dicts = [d for d in dicts if not d.get('_upper_ref')
                     and _ps_hide(d.get('_story', 1), 1) < 2]
            stories = 1
        # Pole barns use the pole roof-cladding combo (default Metal panels
        # / Mac-D rib). The house Shingles/Metal combo must not silently
        # re-roof a pole barn. An explicit Shingles pick on the pole combo
        # is honored (t787u).
        if structure == 'pole':
            pb = ''
            combo = getattr(self, '_est_pb_roof_type', None)
            if combo is not None:
                try:
                    pb = combo.currentText() or ''
                except RuntimeError:
                    pb = ''
            roofing = 'shingles' if 'Shingle' in pb else 'metal'
        else:
            roofing = ('metal' if 'Metal' in self._est_roofing_type.currentText()
                       else 'shingles')
        _rm_pick = self._plan_bldg_get('roof_material')
        if _rm_pick in ('shingles', 'ribbed_metal', 'standing_seam'):
            roofing = _rm_pick
        # Roof system combo holds the document's estimator.roof_framing
        # (roof_framing_from_acad on open: missing = stick). Same aliases.
        roof_sys = getattr(self, '_est_roof_system', None)
        roof_framing = normalize_roof_framing(
            roof_sys.currentText() if roof_sys is not None else None)
        if structure != 'pole' and bkey in ('building', 'garage'):
            # Houses stand on a perimeter foundation wall (GC-check-B4: R403.1),
            # never a bare post grid. On Posts (HOUSE_DEFAULT_FOUNDATION, owner
            # to pick crawl or slab) 3D also draws the takeoff's post grid
            # inside the wall so sub_post matches (Wren b9d4d18 walk).
            pole = {'house_foundation': True}
        if hasattr(self, '_est_wain_on') and (
                (structure != 'pole' and bkey in _ENCLOSED_KEYS)
                or (structure == 'pole'
                    and self._plan_stone_accent() in ('wainscot', 'metal_wainscot', 'both'))):
            # Barndo walk bug 5: a barndominium (pole barn) shows the Stone accent
            # wainscot picked in Building properties too.
            wst = self._est_wain_state()
            if wst['on']:
                # Rides in the (otherwise pole-only) spec dict; build_model
                # reads it for non-pole buildings only.
                pole = dict(pole or {}, wainscot_cfg={
                    'material': wst['material'], 'color': wst['color'],
                    'height_in': wst['height_ft'] * 12.0,
                    'pole_ok': structure == 'pole'})
        if structure != 'pole' and (self._deck_opt('cover') != 'none'
                                    or self._deck_opt('material') == 'composite'):
            # Deck cover + composite fascia for decks drawn against the house (t815u).
            pole = dict(pole or {},
                        deck_cover={'style': self._deck_opt('cover'),
                                    'roofing': self._deck_opt('cover_roofing'),
                                    'pitch': float(self._deck_opt('cover_pitch'))},
                        deck_surface={'material': self._deck_opt('material')})
        if self._plan_bldg_get('stone_accent') == 'lower':
            pole = dict(pole or {}, lower_stone=True)
        if self._plan_bldg_get('glass_gable') in ('front', 'both'):
            pole = dict(pole or {}, glass_gable=self._plan_bldg_get('glass_gable'))
        faces = build_model(
            dicts, wall_height_in=wall_h, roof_pitch=pitch,
            roof_style=style, eave_in=eave, foundation=foundation,
            stories=int(stories), roofing=roofing,
            shutters=shutters,  # None -> pole none, house louver
            deck=deck or 'none', deck_depth_in=deck_depth_in,
            structure=structure, pole=pole, rich=bool(rich),
            roof_framing=roof_framing,
            floor_system=self._est_floor_system_value(),
            plate_count=ps.plate_count, est_settings=est_settings,
            walkout=self._plan_bldg_get('walkout') or 'auto')
        return faces, full_stories, foundation, wall_h, pitch

    def _sync_open_3d(self, reset=False, force=False, even_hidden=False):
        """If the 3D window is open, rebuild it from the current drawing (force), else mark it
        out of date: UX2-1 rebuilds only on Save / Refresh 3D / open."""
        dlg = getattr(self, '_viewer3d_dialog', None)
        if dlg is None:
            return
        if not force:
            self._mark_3d_stale()
            return
        try:
            if not dlg.isVisible() and not even_hidden:
                return
        except RuntimeError:
            return
        _faces, stories, foundation, _h, _p = self._build_3d_faces(
            dlg._roof.currentText())
        dlg._fdn.blockSignals(True)
        idx = dlg._fdn.findData(foundation)
        if idx >= 0:
            dlg._fdn.setCurrentIndex(idx)
        dlg._fdn.blockSignals(False)
        sid = self._est_viewer_siding()
        sidx = dlg._siding.findData(sid)
        if sidx >= 0 and dlg._siding.currentIndex() != sidx:
            dlg._siding.setCurrentIndex(sidx)
        if hasattr(dlg, 'set_roof_material'):
            dlg.set_roof_material(self._plan_roof_material())
        dlg._stories = stories
        dlg._upper.blockSignals(True)
        dlg._upper.setEnabled(dlg._rebuild is not None and stories >= 2)
        dlg._upper.setChecked(stories >= 2 and not getattr(dlg, '_upper_user_off', False))
        dlg._upper.blockSignals(False)
        # A deck drawn on the plan drives the Deck menu. A deck picked only
        # in the 3D window stays put when the plan has none.
        choice = self._plan_deck_choice()
        if choice:
            side, depth = choice
            dlg._deck.blockSignals(True)
            dlg._deck_depth.blockSignals(True)
            didx = dlg._deck.findData(side)
            if didx >= 0:
                dlg._deck.setCurrentIndex(didx)
            zidx = dlg._deck_depth.findData(int(depth))
            if zidx >= 0:
                dlg._deck_depth.setCurrentIndex(zidx)
            dlg._deck.blockSignals(False)
            dlg._deck_depth.blockSignals(False)
        try:
            dlg.set_story_items(self._scene_dicts_for_3d())
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._sync_open_3d')
            pass
        self._3d_rebuilding = True
        try:
            dlg._refresh()
            if reset:
                dlg._view.reset_view()
        finally:
            self._3d_rebuilding = False
        # Tudor walk bug 2: a forced rebuild (F3 on an open window, Refresh 3D, Save)
        # shows the plan, so the out-of-date banner goes away.
        self._3d_stale = False
        self._update_3d_stale_ui()

    def _roof_style_from_3d(self, style) -> bool:
        """A 3D Roof pick on a drawing with drawn roofs (Roof tool pieces) sets the
        Materials stick roof Gable / Hip (and, when framed with trusses, the truss
        type Hip / Fink), which the drawn pieces, the takeoff and the 3D view all read. Without it the pick was ignored on those drawings.
        Shed, flat, gambrel and mansard only apply to plans without drawn roofs;
        say so instead of doing nothing."""
        try:
            has_drawn = any(getattr(it, 'item_type', None) == 'roof'
                            for it in self._canvas.scene().items())
        except Exception:
            _crash_log.note_swallowed('mainwindow._roof_style_from_3d')
            return False
        if not has_drawn:
            return False
        key = str(style or '').lower()
        if key in ('gable', 'hip'):
            cmb = getattr(self, '_est_stick_style', None)
            if cmb is None:
                return False
            want = 'Hip' if key == 'hip' else 'Gable'
            changed = False
            # Cape Cod walk bug 10: the 3D Hip pick is the building's pick (drawn pieces
            # build hipped); Gable clears it.
            if self._plan_bldg_get('roof_style_3d') != ('hip' if key == 'hip' else None):
                self._plan_bldg_set('roof_style_3d', 'hip' if key == 'hip' else None)
                changed = True
            if cmb.currentText() != want:
                self._est_set_stick_roof_style(key)
                changed = True
            # cq-walk10: truss-framed drawn roofs follow the pick too (truss type Hip, or
            # back from Hip to the common Fink); other gable truss types are kept.
            sysc = getattr(self, '_est_roof_system', None)
            tt = getattr(self, '_est_truss_type', None)
            if sysc is not None and tt is not None and sysc.currentText().startswith('Truss'):
                cur = tt.currentText()
                if key == 'hip' and cur != 'Hip':
                    tt.setCurrentText('Hip')
                    changed = True
                elif key == 'gable' and cur == 'Hip':
                    tt.setCurrentText('Fink (common)')
                    changed = True
            return changed
        try:
            self.statusBar().showMessage(
                '3D shows the drawn roofs as a %s roof. The takeoff still prices them as '
                'Gable or Hip (Materials > roof style).' % key, 8000)
        except Exception:
            _crash_log.note_swallowed('mainwindow._roof_style_from_3d.status')
        return False

    def _remember_3d_foundation(self, *_):
        dlg = getattr(self, '_viewer3d_dialog', None)
        if dlg is None:
            return
        key = dlg._fdn.currentData()
        if key:
            # CQ-06: a 3D pick of a takeoff foundation is a Materials-page pick.
            self._est_foundation_from_3d(key)
            self._canvas._project_foundation = key

    def _est_foundation_from_3d(self, key) -> bool:
        """Set the Materials foundation for a 3D foundation key (crawl, slab, poured,
        piers). basement and grade are 3D-only and leave it. One undo step."""
        texts = {'crawl': ('Footer & CMU Block',), 'slab': ('Concrete Pad (Slab)',),
                 'poured': ('Poured Concrete Wall',),
                 'piers': ('Posts (4x4)', 'Posts (6x6)')}
        want = texts.get(key)
        cmb = getattr(self, '_est_foundation', None)
        if not want or cmb is None:
            return False
        cur = cmb.currentText()
        if cur in want:
            return False
        new = next((t for t in want if cmb.findText(t) >= 0), None)
        if new is None:
            return False

        def _set(t):
            cmb.setCurrentText(t)
        _set(new)
        _est_push_keep_tags(self, _PropCmd(
            'Materials: Edit foundation', lambda: _set(new), lambda: _set(cur)))
        return True

    # ── 3D renderer choice (QSettings, not the drawing) ───────────────
    def _3d_renderer_pref(self):
        # DENNCAD_RENDERER (denngl | quick | classic) forces one. CQ-14
        # Phase 5 (owner pt975u): DennGL is the default whenever moderngl is
        # importable on a real GL platform; Quick 3D stays the fallback.
        from viewer3d import renderer_override
        forced = renderer_override()
        if forced:
            return forced
        act = getattr(self, '_act_classic_3d', None)
        if act is not None and act.isChecked():
            return 'classic'
        try:
            from viewer3d_denngl import denngl_available
            if denngl_available()[0]:
                return 'denngl'
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._3d_renderer_pref')
        return 'quick'

    def _on_classic_3d_toggled(self, on):
        from PySide6.QtCore import QSettings
        QSettings().setValue('view/renderer_3d', 'classic' if on else 'quick')
        dlg = self._reusable_3d_dialog()
        if dlg is None:
            return
        try:
            was_visible = (dlg.isVisible()
                           and float(dlg.windowOpacity() or 0) >= 0.5
                           and not getattr(dlg, '_denncad_prewarm', False))
        except RuntimeError:
            was_visible = False
        want = 'classic' if on else 'quick'
        kind = getattr(dlg, 'renderer_kind', None)
        if kind == want:
            return
        # close() on a kept dialog only tucks it, so retire and rebuild
        # with the preferred renderer even when the window is tucked.
        self._retire_3d_dialog()
        self._3d_prewarm_queued = False
        if was_visible:
            self._act_show_3d()
        elif want == 'quick':
            try:
                self._prewarm_3d()
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._on_classic_3d_toggled')
                pass
            if self._reusable_3d_dialog() is None:
                self._act_show_3d()
                new = self._reusable_3d_dialog()
                if new is not None:
                    try:
                        new.reject()
                    except Exception:
                        _crash_log.note_swallowed('mainwindow.MainWindow._on_classic_3d_toggled')
                        pass
        else:
            self._act_show_3d()
            if not was_visible:
                new = self._reusable_3d_dialog()
                if new is not None:
                    try:
                        new.reject()
                    except Exception:
                        _crash_log.note_swallowed('mainwindow.MainWindow._on_classic_3d_toggled')
                        pass

    def _reusable_3d_dialog(self):
        """The existing 3D window, ready for reload(); None if none.

        One 3D window is kept for the session (created at idle after start).
        A new top-level window means a new GPU device and recompiling every
        shader pipeline, so this instance is reused instead of recreated.
        """
        dlg = getattr(self, '_viewer3d_dialog', None)
        if dlg is None:
            return None
        try:
            # Touch a property so a deleted C++ wrapper raises RuntimeError.
            dlg.isVisible()
            return dlg
        except RuntimeError:
            self._viewer3d_dialog = None
            return None

    def showEvent(self, e):
        super().showEvent(e)
        try:
            import d3d_shader_cache as dsc
            dsc.assert_cache_location_isolated()
        except RuntimeError:
            raise
        except Exception:
            pass
        if not getattr(self, '_3d_prewarm_queued', False):
            self._3d_prewarm_queued = True
            # Never block show() or the startup path. Compile runs in idle
            # slices after the first event-loop tick so launch stays in
            # line with master 6db4d5b (showEvent ~120 ms).
            QTimer.singleShot(0, self._prewarm_3d)
        self._hook_3d_screen_changes()

    def moveEvent(self, e):
        super().moveEvent(e)
        self._reposition_stealth_3d()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._reposition_stealth_3d()

    def _hook_3d_screen_changes(self):
        if getattr(self, '_3d_screen_hooked', False):
            return
        try:
            wh = self.windowHandle()
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._hook_3d_screen_changes')
            wh = None
        if wh is None:
            return
        self._3d_screen_hooked = True
        try:
            wh.screenChanged.connect(lambda *_: self._reposition_stealth_3d())
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._hook_3d_screen_changes')
            self._3d_screen_hooked = False

    def _prewarm_3d(self):
        """Create the real 3D dialog at idle and let it realize unseen.

        A hidden QQuickWidget does not compile, and hide() / 1x1 resize /
        setWindowFlags() drop or rebuild the swapchain (~0.7-1.2 s hitch).
        The same Viewer3DDialog is shown at opacity 0 as a Tool window
        (no taskbar, no Alt+Tab), full size, inside the main window. The
        user's first 3D open reveals that instance in place.
        Skipped for Classic 3D, offscreen runs and missing Quick 3D.
        """
        if getattr(self, '_viewer3d_dialog', None) is not None or self._3d_renderer_pref() != 'quick':
            return
        if os.environ.get('QT_QPA_PLATFORM', '').strip().lower() == 'offscreen':
            return
        try:
            from viewer3d_quick import quick_available, warmup_faces
            if not quick_available()[0]:
                return
            from viewer3d import Viewer3DDialog
            # parent=None so Windows will let us pin this window beneath main.
            # Warmup faces compile each material kind in idle slices after
            # show, so a later 3D open does not freeze the main window.
            dlg = Viewer3DDialog(warmup_faces(), None, renderer='quick',
                                 load_qml=False)
            dlg._denncad_host = self
            if dlg.renderer_kind != 'quick':
                dlg.deleteLater()
                return
            dlg._on_user_close = self._on_3d_user_close
            self._viewer3d_dialog = dlg
            # Yield to the event loop between construct, first show/realize,
            # and later house prime so no single GUI freeze stacks them.
            state = {'n': 0}

            def check():
                try:
                    if self._viewer3d_dialog is not dlg:
                        return
                    if not getattr(dlg, '_denncad_prewarm', False):
                        return
                    state['n'] += 1
                    try:
                        dlg._view._request_frame()
                    except Exception:
                        _crash_log.note_swallowed('mainwindow.MainWindow._prewarm_3d.check')
                        pass
                    try:
                        fc = int(dlg._view.frame_count() or 0)
                    except Exception:
                        _crash_log.note_swallowed('mainwindow.MainWindow._prewarm_3d.check')
                        fc = 0
                    try:
                        _pin_window_beneath(self, dlg)
                    except Exception:
                        _crash_log.note_swallowed('mainwindow.MainWindow._prewarm_3d.check')
                        pass
                    # Load the current drawing into the tucked window as
                    # soon as QML can accept a scene. Waiting for IBL/AO
                    # (stage 4) meant a 1 s open still compiled the shell
                    # after the click, so walls and roof missed 1.5 s from
                    # t_show. Do not wait for the warmup scene's deferred
                    # ground/maps: those are replaced by the house slices.
                    stage = int(getattr(dlg._view, '_warm_stage', 0) or 0)
                    qml_ok = False
                    try:
                        qml_ok = bool(dlg._view.is_ready())
                    except Exception:
                        _crash_log.note_swallowed('mainwindow.MainWindow._prewarm_3d.check')
                        qml_ok = False
                    if ((qml_ok or stage >= 1)
                            and not getattr(dlg, '_denncad_primed_key', None)
                            and not getattr(dlg, '_denncad_priming', False)):
                        self._prime_stealth_3d()
                    if (getattr(dlg, '_denncad_primed_key', None)
                            and dlg._view.warm_done()):
                        return
                    # Keep trying to prime a real drawing; warmup-only
                    # warm_done must not end the loop before the house is loaded.
                    if state['n'] > 2000:
                        return
                    QTimer.singleShot(30, check)
                except RuntimeError:
                    pass
            def start_tuck():
                try:
                    if self._viewer3d_dialog is not dlg:
                        return
                    self._tuck_3d_stealth(dlg, first=True)
                    QTimer.singleShot(30, check)
                except RuntimeError:
                    pass
            def load_qml():
                try:
                    if self._viewer3d_dialog is not dlg:
                        return
                    load = getattr(getattr(dlg, '_view', None), '_load_qml', None)
                    if load is not None:
                        load()
                    # Yield so the hitch pinger can tick before first show.
                    QTimer.singleShot(0, lambda: QTimer.singleShot(30, start_tuck))
                except RuntimeError:
                    pass
            # Yield after construct so setSource is not stacked into the
            # same stall (a 30 ms timer scheduled at the start of a long
            # construct is already overdue when it returns).
            QTimer.singleShot(0, lambda: QTimer.singleShot(30, load_qml))
        except Exception:
            logging.getLogger('denncad.3d').exception('3D warm-up failed')

    def _tuck_3d_stealth(self, dlg, first=False):
        """Keep the real 3D dialog realized but invisible: no taskbar, no Alt+Tab."""
        try:
            dlg._denncad_host = self
            dlg._denncad_prewarm = True
            if first:
                # Set Qt flags only before the first show. Changing them later
                # recreates the HWND and the swapchain.
                flags = (Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
                dlg.setWindowFlags(flags)
                dlg.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            try:
                dlg.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._tuck_3d_stealth')
                pass
            dlg.setWindowTitle('')
            dlg.setWindowOpacity(0.0)
            dlg.resize(1180, 820)
            _place_3d_inside_main(self, dlg)
            dlg.show()
            try:
                _stealth_window_styles(int(dlg.winId()))
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._tuck_3d_stealth')
                pass
            try:
                self.raise_()
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._tuck_3d_stealth')
                pass
            try:
                # Pin after raise_ so the tucked window stays immediately
                # beneath main (owned windows cannot do this).
                _pin_window_beneath(self, dlg)
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._tuck_3d_stealth')
                pass
        except RuntimeError:
            return

    def _reveal_3d_dialog(self, dlg):
        """Show the already-realized 3D dialog in place (no new swapchain)."""
        try:
            dlg._denncad_prewarm = False
            try:
                dlg.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._reveal_3d_dialog')
                pass
            dlg.setWindowTitle('DennCad 3D')
            dlg.setWindowOpacity(1.0)
            # Duplex walk bug 7: a minimized window comes back where (and as big as) it was
            if not self._unminimize_3d(dlg):
                dlg.resize(1180, 820)
                g = self.frameGeometry()
                dlg.move(g.center().x() - dlg.width() // 2,
                         g.center().y() - dlg.height() // 2)
            try:
                _visible_window_styles(int(dlg.winId()))
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._reveal_3d_dialog')
                pass
            dlg.show()
            dlg.raise_()
            try:
                dlg.activateWindow()
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._reveal_3d_dialog')
                pass
            try:
                dlg._view._request_frame()
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._reveal_3d_dialog')
                pass
            # Mid-Century Shed walk bug 2: a fresh relaunch + Recent open could
            # reveal the pre-warmed view with the previous (default lap) siding
            # still on the walls even though the Siding combo already said the
            # saved style. Push the combo's siding and rebuild the scene before
            # the first visible frame.
            try:
                self._sync_revealed_3d_siding(dlg)
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._reveal_3d_dialog.siding')
        except RuntimeError:
            return

    def _sync_revealed_3d_siding(self, dlg):
        view = getattr(dlg, '_view', None)
        combo = getattr(dlg, '_siding', None)
        if view is None or combo is None:
            return
        sid = combo.currentData()
        if not sid:
            return
        if getattr(view, '_siding_id', None) != sid:
            view.set_siding(sid)
        view._geo_key = None
        sync = getattr(view, '_sync', None)
        if sync is not None:
            if hasattr(view, '_build_armed'):
                view._build_armed = True
            sync()
        req = getattr(view, '_request_frame', None)
        if req is not None:
            req()

    def _reposition_stealth_3d(self):
        dlg = getattr(self, '_viewer3d_dialog', None)
        if dlg is None or not getattr(dlg, '_denncad_prewarm', False):
            return
        try:
            _place_3d_inside_main(self, dlg)
            _pin_window_beneath(self, dlg)
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._reposition_stealth_3d')
            pass

    def _on_3d_user_close(self, dlg, event):
        """X on the 3D window: tuck it back to stealth, keep the swapchain."""
        try:
            from PySide6.QtWidgets import QApplication
            if QApplication.instance() is not None and QApplication.instance().closingDown():
                event.accept()
                return
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._on_3d_user_close')
            pass
        event.ignore()
        try:
            if getattr(dlg, 'set_loading', None):
                dlg.set_loading(False)
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._on_3d_user_close')
            pass
        self._tuck_3d_stealth(dlg, first=False)
        self._focus_plan_after_3d()

    def _focus_plan_after_3d(self):
        """Barndo walk bug 11: closing 3D hands the keyboard back to the plan, so F5
        (and every other plan shortcut) works without clicking the plan first."""
        def _go():
            try:
                self.raise_()
                self.activateWindow()
                self._canvas.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
            except RuntimeError:
                pass
        _go()
        QTimer.singleShot(0, _go)

    def _retire_3d_dialog(self):
        """Close and delete the previous 3D window before a new one opens.

        A closed dialog stayed parented to the main window, so every reopen
        kept another Quick 3D scene (GPU buffers, textures) alive.
        """
        old = getattr(self, '_viewer3d_dialog', None)
        if old is None:
            return
        self._viewer3d_dialog = None
        try:
            old._on_user_close = None
            old._denncad_prewarm = False
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._retire_3d_dialog')
            pass
        try:
            old.close()
            rel = getattr(getattr(old, '_view', None), 'release', None)
            if rel is not None:
                rel()
            old.deleteLater()
        except RuntimeError:
            pass

    def _3d_item_for_pick(self, res):
        """Drawing item under a 3D pick, or None (ground / sky / miss)."""
        if not res or not res.get('hit'):
            return None
        part = res.get('part') or ''
        if part in ('ground', 'sky'):
            return None
        try:
            uid = int(res.get('uid', -1))
        except (TypeError, ValueError):
            return None
        item = getattr(self, '_3d_uid_items', {}).get(uid)
        if item is None:
            return None
        if part in ('tree', 'shrub', 'trunk', 'vehicle') and getattr(item, 'item_type', '') != 'fixture':
            return None                          # UX2-2: a placed plant / car fixture is pickable
        from items import WallItem, DoorItem, WindowItem
        if part == 'opening':
            return item if isinstance(item, (DoorItem, WindowItem)) else None
        if part.startswith('wall') or part in ('wainscot', 'base'):
            return item if isinstance(item, WallItem) else item
        return item

    def _select_3d_item(self, item):
        """Sync the 2D selection from a 3D pick without looping back."""
        sc = self._canvas.scene()
        self._3d_sel_guard = True
        try:
            sc.clearSelection()
            if item is not None:
                item.setSelected(True)
        finally:
            self._3d_sel_guard = False

    def _3d_apply_sel_tint(self, uid=None):
        """Tint what is selected in 3D (roof, floor framing, stairs). Edit in 3D on only; view only."""
        from viewer3d import sel_tint_for
        kind = getattr(self, '_3d_sel_kind', None)
        view = getattr(getattr(self, '_viewer3d_dialog', None), '_view', None)
        if view is None or not hasattr(view, 'set_selection'):
            return
        try:
            view.set_selection(sel_tint_for(kind, uid=uid) if kind else ())
        except Exception:
            logging.getLogger('denncad.3d').exception('selection tint')

    def _on_3d_pick(self, res):
        """Quick 3D click: select the drawing item and show it in Properties."""
        item = self._3d_item_for_pick(res)
        self._select_3d_item(item)
        uid = int(res.get('uid', -1)) if res else -1
        from viewer3d import (ROOF_PICK_PARTS, roof_edit_available, FLOOR_PICK_PARTS,
                              floor_edit_available, stair_pick_item)
        self._3d_roof_selected = bool(
            item is None and getattr(self, '_edit3d_on', False) and res and res.get('hit')
            and (res.get('part') or '') in ROOF_PICK_PARTS and roof_edit_available(self))
        part = (res.get('part') or '') if (res and res.get('hit')) else ''
        edit_on = bool(getattr(self, '_edit3d_on', False))
        self._3d_sel_kind = None
        if self._3d_roof_selected:
            self._3d_sel_kind = 'roof'
        elif edit_on and item is None and part in FLOOR_PICK_PARTS and floor_edit_available(self):
            self._3d_sel_kind = 'floor'
        elif edit_on and stair_pick_item(self, item, part) is not None:
            self._3d_sel_kind = 'stair'
        self._3d_apply_sel_tint(uid)
        if self._3d_roof_selected:
            msg = (f"3D: Roof selected ({self._est_pitch.currentText()} pitch, "
                   f"{int(self._est_rafter_overhang.value())} in overhang). Right-click for Roof properties.")
        elif self._3d_sel_kind == 'floor':
            msg = "3D: Floor framing selected. Right-click for Floor properties."
        elif self._3d_sel_kind == 'stair':
            msg = "3D: Stairs selected. Right-click for Stair properties."
        elif res and res.get('hit') and (res.get('part') or '') != 'ground':
            what = type(item).__name__ if item is not None else (res.get('part') or 'model')
            msg = f"3D: {what} (pick id {uid}, {res.get('part', '')})"
        else:
            msg = '3D: nothing under the cursor'
        logging.getLogger('denncad.3d').info(msg)
        try:
            self.statusBar().showMessage(msg, 4000)
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._on_3d_pick')
            pass


    def _plan_deck_choice(self):
        """(side, depth_in) when a deck is drawn against a building."""
        from viewer3d import deck_from_plan
        side, depth = deck_from_plan(self._scene_dicts_for_3d())
        if not side:
            return None
        return side, int(depth or 144)

    def _prepare_3d_payload(self):
        """(faces, kw, key) for the current drawing, or None if it has no 3D."""
        item_dicts = self._scene_dicts_for_3d()
        from viewer3d import has_buildable_3d
        # Decks, porches, slabs, stairs and framing objects build on their own;
        # only a plan with nothing buildable keeps the 'draw something' message.
        if not has_buildable_3d(item_dicts):
            return None
        set_roof = any(
            d.get('type') == 'roof' and (
                d.get('ridge') in ('x', 'y')
                or d.get('plate_in') not in (None, '', 0, 0.0)
                or d.get('peak_in') not in (None, '', 0, 0.0)
                or d.get('ridge_at') not in (None, ''))
            for d in item_dicts)
        # 3D follows the takeoff's roof style (GC-check-B4 B4-14): explicit
        # roof pieces draw as drawn; otherwise the estimator's own hip rule
        # (stick: Hip style or a bare drawn roof piece; truss: Hip truss type).
        if set_roof:
            # Cape Cod walk bug 10: drawn (ridge-saved) pieces follow a Roof style the
            # user picked for the building (Hip builds each piece hipped at its own
            # plate; shed / flat / gambrel / mansard as before); a piece's own Roof
            # style still wins in the 3D build. Without a pick they draw as drawn.
            open_style = 'gable'
            if self._plan_bldg_get('roof_style_3d') in _BLDG_ROOF_PICK_KEYS:
                open_style = self._plan_bldg_get('roof_style_3d')
        else:
            try:
                from estimator import MaterialEstimator as _ME
                _roofs = [d for d in item_dicts if d.get('type') == 'roof']
                open_style = ('hip' if _ME._stick_roof_is_hip(self._build_est_settings(), _roofs)
                              else 'gable')
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._prepare_3d_payload')
                open_style = ('hip' if any(d.get('type') == 'roof' for d in item_dicts)
                              else 'gable')
            # Hillside walk bug 5: the saved building roof style (Shed / Flat /
            # Gambrel / Mansard, Cape Cod walk: or a Hip pick) opens the 3D on that roof.
            if self._plan_bldg_get('roof_style_3d') in _BLDG_ROOF_PICK_KEYS:
                open_style = self._plan_bldg_get('roof_style_3d')
        renderer = self._3d_renderer_pref()
        rich = False
        if renderer == 'denngl':
            try:
                from viewer3d_denngl import denngl_available
                rich = denngl_available()[0]
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._prepare_3d_payload')
                rich = False
            if not rich:
                renderer = 'quick'
        if renderer == 'quick':
            try:
                from viewer3d_quick import quick_available
                rich = quick_available()[0]
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._prepare_3d_payload')
                rich = False
        deck_side, deck_depth = 'none', 144
        choice = self._plan_deck_choice()
        if choice:
            deck_side, deck_depth = choice
        faces, story_levels, foundation, wall_h, pitch = self._build_3d_faces(
            open_style, deck=deck_side, deck_depth_in=deck_depth, rich=rich)

        _roof_seen = {'style': open_style}

        def rebuild(style, foundation=None, stories=None, shutters=None,
                    deck='none', deck_depth_in=144):
            if style != _roof_seen['style']:
                # cq-walk9 (owner pt942u item 6): a Roof pick in 3D reaches drawn roofs too.
                _roof_seen['style'] = style
                if (not self._roof_style_from_3d(style)
                        and not any(d.get('type') == 'roof' for d in item_dicts)):
                    # Hillside walk bug 5: a 3D roof pick is the building's roof style.
                    self._set_plan_roof_style(style, rebuild_3d=False)
            built, _stories, _fdn, _h, _p = self._build_3d_faces(
                style, foundation=foundation, stories=stories, shutters=shutters,
                deck=deck, deck_depth_in=deck_depth_in)
            return built

        siding = self._est_viewer_siding()
        kind = renderer if rich else 'classic'
        bkey = _PROJECT_TYPE_KEY.get(self._est_bldg_type.currentText(), 'building')
        shutter0 = 'none' if bkey == 'pole_barn' else 'louver'
        kw = dict(wall_height_in=wall_h, roof_pitch=pitch,
                  roof_style=open_style, rebuild=rebuild, foundation=foundation,
                  stories=story_levels, siding=siding,
                  deck=deck_side, deck_depth_in=deck_depth,
                  items=item_dicts, renderer=kind, shutters=shutter0)
        key = self._3d_drawing_key(
            item_dicts, open_style, deck_side, deck_depth, kind, siding)
        return faces, kw, key

    def _3d_drawing_key(self, item_dicts, open_style, deck_side, deck_depth, kind, siding):
        """Fingerprint the current drawing so a kept 3D dialog is not reused
        for a different project that happens to have the same item count."""
        import hashlib
        path = getattr(self._canvas, 'project_path', None) or ''
        chunks = [path, str(open_style), str(deck_side), str(int(deck_depth or 0)),
                  str(kind), str(siding), str(len(item_dicts)),
                  # deck surface / cover (awning) change the model but no item field
                  repr(sorted((getattr(self, '_deck_opts', None) or {}).items()))]
        import json as _json
        for d in item_dicts:
            # Every saved field, not just the geometry: a Kind change (garage
            # room -> Deck), label, wall type, deck options or finish must
            # rebuild the 3D, or the kept view shows the old walls and skins.
            dd = {k: v for k, v in d.items() if k != '_uid3d'}
            chunks.append(_json.dumps(dd, sort_keys=True, default=str))
        digest = hashlib.sha256('\n'.join(chunks).encode('utf-8', 'replace')).hexdigest()
        return (path, len(item_dicts), open_style, deck_side,
                int(deck_depth or 0), kind, siding, digest)

    def _3d_warmup_pipelines_ready(self, dlg):
        """True once the start-up warmup scene has compiled its pipelines."""
        try:
            view = dlg._view
            if int(getattr(view, '_warm_stage', 0) or 0) < 4:
                return False
            if int(view.frame_count() or 0) < 8:
                return False
            # uploaded_n==0 means the warmup scene has not been pushed yet;
            # staged/pending default to "idle" before the first upload, which
            # previously made this return True too early.
            if int(getattr(view, '_uploaded_n', 0) or 0) <= 0:
                return False
            if getattr(view, '_pending_keys', None):
                return False
            if getattr(view, '_staged', False):
                return False
            if getattr(view, '_maps_pending', None):
                return False
            return True
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._3d_warmup_pipelines_ready')
            return False

    def _wait_3d_prewarm(self, timeout_s=8.0):
        """Run a nested loop until warmup shaders have compiled.

        Unused. Kept only as a helper; showEvent must never wait on prewarm.
        """
        if getattr(self, '_3d_warmup_waiting', False):
            return
        if os.environ.get('QT_QPA_PLATFORM', '').strip().lower() == 'offscreen':
            return
        from PySide6.QtWidgets import QApplication
        import time as _time
        self._3d_warmup_waiting = True
        app = QApplication.instance()
        t0 = _time.perf_counter()
        ready = False
        try:
            while (_time.perf_counter() - t0) < timeout_s:
                if app is not None:
                    app.processEvents()
                dlg = self._reusable_3d_dialog()
                try:
                    if dlg is not None:
                        dlg._view._request_frame()
                except Exception:
                    _crash_log.note_swallowed('mainwindow.MainWindow._wait_3d_prewarm')
                    pass
                ready = dlg is not None and self._3d_warmup_pipelines_ready(dlg)
                if ready:
                    break
                _time.sleep(0.01)
        finally:
            self._3d_warmup_waiting = False

    def _prime_stealth_3d(self):

        """Load the current drawing into the tucked 3D window, still unseen."""
        dlg = getattr(self, '_viewer3d_dialog', None)
        if dlg is None or not getattr(dlg, '_denncad_prewarm', False):
            return
        if getattr(dlg, '_denncad_priming', False):
            return
        payload = self._prepare_3d_payload()
        if payload is None:
            return
        faces, kw, key = payload
        if getattr(dlg, '_denncad_primed_key', None) == key:
            return
        dlg._denncad_priming = True
        try:
            apply = getattr(dlg, 'apply_drawing', None) or dlg.reload
            apply(faces, **kw)
            dlg._on_user_close = self._on_3d_user_close
            dlg._denncad_primed_key = key
        except Exception:
            logging.getLogger('denncad.3d').exception('3D stealth prime failed')
        finally:
            dlg._denncad_priming = False
            if getattr(dlg, '_denncad_prewarm', False):
                self._tuck_3d_stealth(dlg, first=False)

    def _3d_house_ready(self, dlg, key):
        """True once the first house geometry slice has presented.

        Remaining materials and meshes keep compiling in idle slices after
        the dialog is revealed, so early-open visible time is not the full
        warm_done wait.
        """
        if dlg is None or key is None:
            return False
        try:
            if getattr(dlg, '_denncad_primed_key', None) != key:
                return False
            view = dlg._view
            # Ground is streamed after the shell so its compile cannot
            # delay or stall the first view of walls and roof.
            if int(getattr(view, '_uploaded_n', 0) or 0) <= 0:
                return False
            # Ground-only is not a real house: wait until at least one
            # wall mesh and one roof mesh have been uploaded.
            if not getattr(view, '_shell_sent', False):
                return False
            fc = int(view.frame_count() or 0)
            pushed = getattr(view, '_house_push_fc', None)
            if pushed is None:
                return False
            return fc > int(pushed)
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._3d_house_ready')
            return False

    def _apply_3d_drawing(self, dlg, faces, kw, key):
        """Swap the model on the kept dialog without rebuilding the HWND."""
        apply = getattr(dlg, 'apply_drawing', None)
        self._3d_rebuilding = True
        try:
            if apply is not None:
                apply(faces, **kw)
            else:
                dlg.reload(faces, **kw)
        finally:
            self._3d_rebuilding = False
        dlg._on_user_close = self._on_3d_user_close
        if key is not None:
            dlg._denncad_primed_key = key
        self._3d_stale = False                   # UX2-1: the view now shows the plan
        self._update_3d_stale_ui()
        if getattr(dlg, '_denncad_prewarm', False):
            self._tuck_3d_stealth(dlg, first=False)

    # ── UX2-1: 3D rebuilds only on Save / Refresh 3D / open (owner 2026-12-12) ──────────────
    # The 2D plan is the single source of truth and the 3D view renders it.  An edit (2D or a 3D
    # drag release) only marks the open 3D view out of date; the full rebuild runs on Save, on
    # Refresh 3D (F5 or the button) and once when the 3D view is opened.

    def _3d_is_stale(self) -> bool:
        return bool(getattr(self, '_3d_stale', False))

    def _mark_3d_stale(self, *_):
        if getattr(self, '_3d_rebuilding', False):
            return                  # Tudor walk bug 2: the rebuild itself is not a plan edit
        self._3d_stale = True
        self._update_3d_stale_ui()

    def _fill_3d_structure_dims(self):
        dlg = getattr(self, '_viewer3d_dialog', None)
        dims = getattr(dlg, '_denncad_dims', None) if dlg is not None else None
        if not dims:
            return
        import edit3d as _e3
        cur = _e3.structure_dims_ft(self)
        if cur is None:
            return
        has_walls = _e3.structure_extent(self._canvas) is not None
        for k, v in zip('LWH', cur):
            sp = dims[k]
            if k in 'LW':
                # Length / width stretch walls; a rooms-only drawing has none (shows its size).
                sp.setEnabled(has_walls)
            if sp.hasFocus():
                continue
            sp.blockSignals(True)
            sp.setValue(round(v, 2))
            sp.blockSignals(False)

    def _apply_3d_structure_dims(self):
        """UX2-3: typed L / W / H from the 3D dimensions panel (the plan changes; 3D goes stale)."""
        dlg = getattr(self, '_viewer3d_dialog', None)
        dims = getattr(dlg, '_denncad_dims', None) if dlg is not None else None
        if not dims:
            return
        import edit3d as _e3
        _e3.apply_structure_dims(self, dims['L'].value(), dims['W'].value(), dims['H'].value())
        self._fill_3d_structure_dims()

    def _update_3d_stale_ui(self):
        try:
            self._fill_3d_structure_dims()
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._fill_3d_structure_dims')
        dlg = getattr(self, '_viewer3d_dialog', None)
        lab = getattr(dlg, '_denncad_stale_label', None) if dlg is not None else None
        if lab is None:
            return
        try:
            lab.setVisible(self._3d_is_stale())
        except RuntimeError:
            pass

    def _refresh_3d_now(self):
        """Refresh 3D: rebuild the open 3D view from the plan now (Save / F5 / button)."""
        self._refresh_3d_from_plan(throttle=False, force=True)
        if not getattr(self, '_refresh_3d_quiet', False):
            self._raise_3d_window(getattr(self, '_viewer3d_dialog', None))

    def _install_3d_refresh_ui(self, dlg):
        """Refresh 3D button + F5 and an 'out of date' badge on the 3D dialog (once per dialog)."""
        if getattr(dlg, '_denncad_stale_label', None) is not None:
            return
        try:
            from PySide6.QtWidgets import QWidget as _QW, QHBoxLayout as _QH, QPushButton as _QB
            from PySide6.QtGui import QKeySequence, QShortcut
            row = _QW(dlg)
            h = _QH(row)
            h.setContentsMargins(6, 2, 6, 2)
            lab = QLabel('3D is out of date: Save or Refresh 3D (F5) to rebuild from the plan', row)
            lab.setStyleSheet('QLabel{background:#fff3cd;color:#7a5a00;border:1px solid #e0c060;'
                              'border-radius:3px;padding:1px 6px;}')
            btn = _QB('Refresh 3D', row)
            btn.setToolTip('Rebuild the 3D view from the 2D plan (F5)')
            btn.clicked.connect(self._refresh_3d_now)
            h.addWidget(lab)
            h.addStretch(1)
            # UX2-3 dimensions panel: length / width / wall height (ft), typed, one undo per change
            from PySide6.QtWidgets import QDoubleSpinBox as _QD
            dims = {}
            for key, tip in (('L', 'Structure length (ft): moves the far end wall(s)'),
                             ('W', 'Structure width (ft): moves the far side wall(s)'),
                             ('H', 'Wall height (ft): taller / lower')):
                h.addWidget(QLabel(key, row))
                sp = _QD(row)
                sp.setDecimals(2)
                sp.setRange(2.0, 400.0)
                sp.setSingleStep(1.0)
                sp.setSuffix(' ft')
                sp.setKeyboardTracking(False)
                sp.setToolTip(tip)
                sp.editingFinished.connect(self._apply_3d_structure_dims)
                h.addWidget(sp)
                dims[key] = sp
            dlg._denncad_dims = dims
            h.addWidget(btn)
            lay = dlg.layout()
            if lay is not None and hasattr(lay, 'insertWidget'):
                lay.insertWidget(0, row)
            sc = QShortcut(QKeySequence('F5'), dlg)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            # Barndo walk bug 11: a tucked (closed) 3D window that still holds the
            # keyboard reopens on F5 instead of silently refreshing out of sight.
            sc.activated.connect(self._tb_refresh_3d)
            dlg._denncad_stale_label = lab
            dlg._denncad_refresh_btn = btn
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._install_3d_refresh_ui')
        if not getattr(self, '_3d_stale_bound', False):
            try:
                self._canvas._undo_stack.indexChanged.connect(self._mark_3d_stale)
                self._3d_stale_bound = True
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._install_3d_refresh_ui')
        self._update_3d_stale_ui()

    def _refresh_3d_from_plan(self, throttle=False, force=False):
        """Rebuild the open 3D model from the drawing (force), else mark it out of date (UX2-1)."""
        from PySide6.QtCore import QTimer
        import time as _time
        if not force:
            self._mark_3d_stale()
            return
        if throttle:
            now = _time.perf_counter()
            last = getattr(self, '_3d_edit_refresh_at', 0.0)
            if now - last < 0.03:
                if not getattr(self, '_3d_edit_refresh_pending', False):
                    self._3d_edit_refresh_pending = True
                    QTimer.singleShot(30, lambda: self._refresh_3d_from_plan(False, force=True))
                return
        self._3d_edit_refresh_pending = False
        self._3d_edit_refresh_at = _time.perf_counter()
        dlg = getattr(self, '_viewer3d_dialog', None)
        if dlg is None:
            return
        if getattr(dlg, '_denncad_prewarm', False) or not dlg.isVisible():
            return
        payload = self._prepare_3d_payload()
        if payload is None:
            return
        faces, kw, key = payload
        if getattr(dlg, '_denncad_primed_key', None) == key and not self._3d_is_stale():
            return
        # Out of date (an option the key does not see, or an undo step): rebuild anyway, so
        # Refresh 3D / F5 always clears the banner (owner walk Dec 16).
        try:
            self._apply_3d_drawing(dlg, faces, kw, key)
        except Exception:
            logging.getLogger('denncad.3d').exception('3D refresh after edit failed')

    @staticmethod
    def _unminimize_3d(dlg) -> bool:
        """Duplex walk bug 7: F3 / View > 3D View / Refresh 3D bring a minimized 3D window
        back (it stayed on the taskbar). A maximized window comes back maximized."""
        try:
            st = dlg.windowState()
            if not (st & Qt.WindowState.WindowMinimized):
                return False
            keep = st & (Qt.WindowState.WindowMaximized | Qt.WindowState.WindowFullScreen)
            dlg.setWindowState((st & ~Qt.WindowState.WindowMinimized) | Qt.WindowState.WindowActive)
            if keep & Qt.WindowState.WindowFullScreen:
                dlg.showFullScreen()
            elif keep & Qt.WindowState.WindowMaximized:
                dlg.showMaximized()
            else:
                dlg.showNormal()
            return True
        except RuntimeError:
            return False
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._unminimize_3d')
            return False

    def _raise_3d_window(self, dlg):
        """A-frame walk bug 7: after Refresh 3D the 3D window stays in front of the plan
        (it dropped behind the main window). A tucked (closed) window is left alone."""
        try:
            if dlg is None or getattr(dlg, '_denncad_prewarm', False) or not dlg.isVisible():
                return
            self._unminimize_3d(dlg)
            dlg.raise_()
            dlg.activateWindow()
        except RuntimeError:
            return
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._raise_3d_window')

    def _undo_from_3d(self):
        self._canvas._undo_stack.undo()
        self._refresh_3d_from_plan(throttle=False)

    def _redo_from_3d(self):
        self._canvas._undo_stack.redo()
        self._refresh_3d_from_plan(throttle=False)

    def _veg_site_hints(self) -> dict:
        """QB-5b A23: read-only climate hints for the 3D yard's planting region: the
        estimator's ground snow load and frost depth (never written back)."""
        out = {}
        try:
            out['ground_snow_psf'] = float(self._est_ground_snow_value())
        except Exception:
            pass
        try:
            txt = self._est_ky_frost.currentText()
            out['frost_depth_in'] = float(txt.split('"')[0])
        except Exception:
            pass
        return out

    def _apply_house_colors_3d(self, dlg):
        """Owner t929u: the project's siding / trim colours into the 3D window,
        and picks in the window back into the project (saved in the .acad)."""
        setter = getattr(dlg, 'set_house_colors', None)
        if setter is None:
            return
        hc = getattr(self, '_house_colors', None) or {}
        try:
            setter(hc.get('siding_color'), hc.get('trim_color'))
            dlg.on_colors_changed = self._on_3d_house_colors
            dlg.on_siding_changed = self._siding_from_3d
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._apply_house_colors_3d')

    def _on_3d_house_colors(self, colors):
        new = {k: (colors or {}).get(k) if _valid_hex((colors or {}).get(k)) else None
               for k in ('siding_color', 'trim_color')}
        if new == (getattr(self, '_house_colors', None) or {'siding_color': None, 'trim_color': None}):
            return
        self._house_colors = new
        self._est_settings_dirty = True     # saved with the .acad: Save prompt
        try:
            self._sync_title()
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._on_3d_house_colors')

    def _roof_style_picked_in_3d(self, style):
        """Duplex walk bug 5 (owner rule: the 3D roof pick drives the roof style): a Roof
        pick in the 3D window (toolbar list or right-click > Roof) is saved as the plan's
        building roof style at once, so F3 and Refresh 3D rebuild with it instead of the
        2D plan's old style. Drawn Roof-tool pieces take Gable / Hip the Materials way."""
        if getattr(self, '_3d_rebuilding', False):
            return
        key = str(style or '').lower()
        if key not in {k for k, _l in ROOF_STYLE_CHOICES}:
            return
        try:
            has_drawn = any(getattr(it, 'item_type', None) == 'roof'
                            for it in self._canvas.scene().items())
        except Exception:
            _crash_log.note_swallowed('mainwindow._roof_style_picked_in_3d')
            has_drawn = False
        if key in ('gable', 'hip') and has_drawn:
            self._roof_style_from_3d(key)
            self._plan_bldg_set('roof_style_3d', 'hip' if key == 'hip' else None)
            self._fill_prop_bldg()
            return
        if self._plan_roof_style() != key or key in _SHAPE_ROOF_KEYS:
            self._set_plan_roof_style(key, rebuild_3d=False)

    def _bind_3d_signals(self, dlg):
        try:
            dlg.on_roof_picked = self._roof_style_picked_in_3d      # Duplex walk bug 5
            dlg.on_roof_material_picked = self._roof_material_picked_in_3d
            if hasattr(dlg, 'set_roof_material'):
                dlg.set_roof_material(self._plan_roof_material())
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._bind_3d_signals.roof')
        view = getattr(dlg, '_view', None)
        hints = getattr(view, 'set_site_hints', None)
        if hints is not None:
            try:
                hints(self._veg_site_hints())
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._bind_3d_signals.hints')
        picked = getattr(view, 'picked', None)
        if picked is not None and not getattr(view, '_denncad_picked_bound', False):
            try:
                picked.connect(self._on_3d_pick)
                view._denncad_picked_bound = True
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._bind_3d_signals')
                pass
        self._install_3d_refresh_ui(dlg)          # UX2-1
        bind = getattr(view, 'bind_edit_host', None)
        if bind is not None:
            try:
                bind(self)
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._bind_3d_signals')
                pass
        if not getattr(dlg, '_denncad_3d_undo_shortcuts', False):
            try:
                from PySide6.QtGui import QKeySequence, QShortcut
                for seq, slot in (
                    (QKeySequence.StandardKey.Undo, self._undo_from_3d),
                    (QKeySequence.StandardKey.Redo, self._redo_from_3d),
                ):
                    sc = QShortcut(seq, dlg)
                    sc.setContext(Qt.ShortcutContext.WindowShortcut)
                    sc.activated.connect(slot)
                dlg._denncad_3d_undo_shortcuts = True
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._bind_3d_signals')
                pass
        try:
            dlg._fdn.currentIndexChanged.connect(self._remember_3d_foundation)
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._bind_3d_signals')
            pass

    def _act_show_3d(self):
        """Render the current drawing as a solid 3D model."""
        payload = self._prepare_3d_payload()
        if payload is None:
            QMessageBox.information(
                self, '3D View',
                'Draw a room, a wall, or a roof first,\n'
                'then open the 3D view.')
            return
        faces, kw, key = payload
        self._3d_stale = False                   # UX2-1: opening the 3D view builds from the plan
        self._update_3d_stale_ui()               # Tudor walk bug 2: F3 clears the banner too
        dlg = self._reusable_3d_dialog()
        if dlg is not None:
            # UX2-1c: an estimator / foundation change is a plan change. Opening the
            # kept (stealth or hidden) dialog re-reads the plan into its combos and
            # story items first; the geometry swap follows in the paths below.
            self._viewer3d_dialog = dlg
            if not getattr(dlg, '_denncad_prewarm', False):
                self._unminimize_3d(dlg)          # Duplex walk bug 7: F3 brings it back
            try:
                dlg.reset_for_open()     # Colonial walk bug 5: F3 opens on the outside
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._act_show_3d')
            # A-frame walk bug 4: and on the default outside camera (Corner), not the
            # Interior / walk / custom angle the window was left on.
            self._sync_open_3d(reset=True, force=True, even_hidden=True)
        if dlg is not None and self._3d_house_ready(dlg, key):
            self._viewer3d_dialog = dlg
            try:
                dlg.set_loading(False)
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._act_show_3d')
                pass
            self._hide_lightweight_3d_loading()
            self._reveal_3d_dialog(dlg)
            self._bind_3d_signals(dlg)
            self._raise_3d_window(dlg)           # H-plan walk bug 3: restore + raise + activate
            self._3d_stale = False
            self._update_3d_stale_ui()
            return
        # Any open before warm_done and the first house frame: show a
        # lightweight loader and keep the real dialog unrevealed.
        if dlg is None:
            try:
                self._prewarm_3d()
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._act_show_3d')
                pass
            dlg = self._reusable_3d_dialog()
        if dlg is None:
            # Offscreen and other cases with no prewarm: create the real
            # dialog now so callers (and tests) see it synchronously.
            self._finish_show_3d(None, faces, kw, key, reveal=True)
            return
        self._viewer3d_dialog = dlg
        self._show_lightweight_3d_loading()
        QTimer.singleShot(0, lambda d=dlg, f=faces, k=kw, key=key:
                          self._finish_3d_when_warm(d, f, k, key))
        return

    def _show_lightweight_3d_loading(self):
        from PySide6.QtWidgets import QLabel, QDialog, QVBoxLayout
        box = getattr(self, '_3d_loading_box', None)
        try:
            if box is not None and box.isVisible():
                return box
        except RuntimeError:
            box = None
        box = QDialog(self)
        box.setWindowTitle('DennCad')
        box.setModal(False)
        box.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        box.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        lab = QLabel('Loading 3D...')
        lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lab.setStyleSheet('QLabel{color:#dbe8f5;font-size:16pt;font-weight:600;padding:24px 36px;}')
        box.setStyleSheet('QDialog{background:#0e1116;}')
        lay = QVBoxLayout(box)
        lay.addWidget(lab)
        box.setFixedSize(320, 140)
        g = self.frameGeometry()
        box.move(g.center().x() - box.width() // 2, g.center().y() - box.height() // 2)
        box.show()
        box.raise_()
        self._3d_loading_box = box
        return box

    def _hide_lightweight_3d_loading(self):
        box = getattr(self, '_3d_loading_box', None)
        if box is None:
            return
        try:
            box.close()
            box.deleteLater()
        except RuntimeError:
            pass
        self._3d_loading_box = None

    def _finish_3d_when_warm(self, dlg, faces, kw, key=None, n=0):
        try:
            if dlg is None:
                dlg = self._reusable_3d_dialog() or getattr(self, '_viewer3d_dialog', None)
                if dlg is None:
                    if n > 800:
                        self._hide_lightweight_3d_loading()
                        return
                    QTimer.singleShot(30, lambda: self._finish_3d_when_warm(None, faces, kw, key, n + 1))
                    return
                self._viewer3d_dialog = dlg
            if self._viewer3d_dialog is not dlg:
                self._hide_lightweight_3d_loading()
                return
            try:
                dlg._view._request_frame()
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._finish_3d_when_warm')
                pass
            if (key is not None
                    and getattr(dlg, '_denncad_primed_key', None) != key
                    and not getattr(dlg, '_denncad_priming', False)):
                # Wait until effect pipelines have compiled (stage 4). The
                # house itself is uploaded in later idle slices.
                try:
                    stage = int(getattr(dlg._view, '_warm_stage', 0) or 0)
                    qml_ok = False
                    try:
                        qml_ok = bool(dlg._view.is_ready())
                    except Exception:
                        _crash_log.note_swallowed('mainwindow.MainWindow._finish_3d_when_warm')
                        qml_ok = False
                    # Do not wait for IBL/AO/MSAA (stage 4, 8 frames)
                    # before loading the shell; that delayed walls and
                    # roof past 1.5 s. Apply as soon as QML can accept
                    # a scene.
                    can_apply = qml_ok or stage >= 1 or n > 20
                except Exception:
                    _crash_log.note_swallowed('mainwindow.MainWindow._finish_3d_when_warm')
                    can_apply = n > 20
                if can_apply:
                    dlg._denncad_priming = True
                    try:
                        self._apply_3d_drawing(dlg, faces, kw, key)
                    finally:
                        dlg._denncad_priming = False
            if self._3d_house_ready(dlg, key) or n > 800:
                self._hide_lightweight_3d_loading()
                self._finish_show_3d(dlg, faces, kw, key, reveal=True)
                return
            QTimer.singleShot(30, lambda: self._finish_3d_when_warm(dlg, faces, kw, key, n + 1))
        except RuntimeError:
            self._hide_lightweight_3d_loading()

    def _finish_show_3d(self, dlg, faces, kw, key=None, reveal=None):
        """Load the drawing into the (usually already realized) 3D dialog."""
        from viewer3d import Viewer3DDialog
        if dlg is not None:
            if key is None or getattr(dlg, '_denncad_primed_key', None) != key:
                self._apply_3d_drawing(dlg, faces, kw, key)
        else:
            dlg = Viewer3DDialog(faces, None, **kw)
            dlg._denncad_host = self
            if key is not None:
                dlg._denncad_primed_key = key
        dlg._on_user_close = self._on_3d_user_close
        self._viewer3d_dialog = dlg
        self._apply_deck_look(dlg)
        self._bind_3d_signals(dlg)
        self._apply_house_colors_3d(dlg)
        ready = self._3d_house_ready(dlg, key) if key is not None else True
        if reveal is None:
            reveal = ready
        if not reveal:
            if getattr(dlg, '_denncad_prewarm', False) or dlg.windowOpacity() < 0.5:
                self._tuck_3d_stealth(dlg, first=False)
            self._show_lightweight_3d_loading()
            QTimer.singleShot(30, lambda: self._finish_3d_when_warm(dlg, faces, kw, key, 0))
            return
        if getattr(dlg, '_denncad_prewarm', False) or not dlg.isVisible() or dlg.windowOpacity() < 0.5:
            self._reveal_3d_dialog(dlg)
        else:
            self._unminimize_3d(dlg)             # Duplex walk bug 7
            dlg.show()
            dlg.raise_()
        try:
            dlg.set_loading(False)
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._finish_show_3d')
            pass
        self._hide_lightweight_3d_loading()

    def _watch_3d_loading(self, dlg):
        state = {'n': 0}

        def check():
            try:
                if self._viewer3d_dialog is not dlg or getattr(dlg, '_denncad_prewarm', False):
                    return
                state['n'] += 1
                try:
                    dlg._view._request_frame()
                except Exception:
                    _crash_log.note_swallowed('mainwindow.MainWindow._watch_3d_loading.check')
                    pass
                if dlg._view.warm_done() or state['n'] > 400:
                    dlg.set_loading(False)
                    return
                QTimer.singleShot(30, check)
            except RuntimeError:
                pass
        QTimer.singleShot(30, check)

    # ── Doors & Windows schedule ───────────────────────────────────

    def _est_add_door_from_combo(self):
        label, w_in, h_in = _DOOR_SIZES[self._est_door_size.currentIndex()]
        self._est_add_opening('door', w_in, h_in, label, 1, user=True)
        self._est_schedule_changed()

    def _est_add_window_from_combo(self):
        label, w_in, h_in = _WINDOW_SIZES[self._est_win_size.currentIndex()]
        self._est_add_opening('window', w_in, h_in, label, 1, user=True)
        self._est_schedule_changed()

    def _est_add_opening(self, kind: str, w_in, h_in, label: str,
                         qty: int = 1, user: bool = False):
        """Append one door/window row to the opening schedule.
        user=True marks operator-added openings (kept when a preset loads)."""
        row_widget = QWidget()
        row_widget.setObjectName('est_open_row')
        hl = QHBoxLayout(row_widget)
        hl.setContentsMargins(8, 3, 4, 3)
        hl.setSpacing(8)
        mark = QLabel()
        mark.setPixmap(_est_icon(
            'openings' if kind == 'door' else 'walls', '#c8c8d0', 16).pixmap(16, 16))
        name = QLabel(label)
        name.setMinimumWidth(80)
        qty_spin = QSpinBox()
        qty_spin.setRange(1, 99)
        qty_spin.setValue(int(qty))
        qty_spin.setPrefix('× ')
        qty_spin.setFixedWidth(64)
        qty_spin.valueChanged.connect(self._est_schedule_changed)
        rm_btn = QToolButton()
        rm_btn.setObjectName('est_trash')
        rm_btn.setIcon(_est_icon('trash', '#b7b7c0', 16))
        rm_btn.setIconSize(QSize(16, 16))
        rm_btn.setFixedSize(24, 24)
        rm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rm_btn.setToolTip('Remove opening')
        rm_btn.setAccessibleName('Remove opening')
        hl.addWidget(mark)
        hl.addWidget(name, 1)
        hl.addWidget(qty_spin)
        hl.addWidget(rm_btn)
        row = {'type': kind, 'w': float(w_in), 'h': float(h_in),
               'label': label, 'qty': qty_spin, 'widget': row_widget,
               'user': bool(user)}
        self._est_openings_rows.append(row)
        rm_btn.clicked.connect(lambda: self._est_remove_opening(row))
        host = self._est_doors_vl if kind == 'door' else self._est_windows_vl
        host.addWidget(row_widget)
        self._est_refresh_opening_heads()

    def _est_remove_opening(self, row: dict):
        """Remove one opening row from the schedule."""
        if row in self._est_openings_rows:
            self._est_openings_rows.remove(row)
        row['widget'].setParent(None)
        row['widget'].deleteLater()
        self._est_refresh_opening_heads()
        self._est_schedule_changed()

    def _est_schedule_changed(self, *_):
        """A schedule edit draws or removes that opening, then retakes the list."""
        if not getattr(self, '_est_ready', False):
            return
        if getattr(self, '_est_loading', False) or getattr(self, '_est_syncing', False):
            return
        if self._est_masses():
            self._est_push_openings()
        else:
            self._est_on_materials_changed()

    def _est_get_openings(self) -> tuple[list, list]:
        """Return (door_specs, window_specs) from the schedule rows."""
        doors, windows = [], []
        for r in self._est_openings_rows:
            spec = {'width_in': r['w'], 'height_in': r['h'],
                    'qty': int(r['qty'].value())}
            (doors if r['type'] == 'door' else windows).append(spec)
        return doors, windows

    # ── Building section helpers ──────────────────────────────────────────────

    def _est_add_section_row(self, label: str = '', w: float = 20.0, l: float = 30.0,
                             source_id: str | None = None):
        """Append one section row (label + W + L + remove button) to the dynamic list."""
        row_widget = QWidget()
        row_widget.setObjectName('est_room_row')
        hl = QHBoxLayout(row_widget)
        hl.setContentsMargins(6, 3, 4, 3)
        hl.setSpacing(6)

        lbl_edit = QLineEdit(label or f'Section {len(self._est_sections_rows) + 1}')
        lbl_edit.setPlaceholderText('Name')
        lbl_edit.setMinimumWidth(48)

        w_spin = QDoubleSpinBox()
        w_spin.setRange(4, 999); w_spin.setSingleStep(1)
        w_spin.setDecimals(1);   w_spin.setSuffix(' ft')
        w_spin.setValue(w);      w_spin.setFixedWidth(78)

        l_spin = QDoubleSpinBox()
        l_spin.setRange(4, 999); l_spin.setSingleStep(1)
        l_spin.setDecimals(1);   l_spin.setSuffix(' ft')
        l_spin.setValue(l);      l_spin.setFixedWidth(78)

        area = QLabel(f'{w * l:,.0f} sf')
        area.setObjectName('est_area')
        area.setFixedWidth(52)
        area.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        rm_btn = QToolButton()
        rm_btn.setObjectName('est_trash')
        rm_btn.setIcon(_est_icon('trash', '#b7b7c0', 16))
        rm_btn.setIconSize(QSize(16, 16))
        rm_btn.setFixedSize(24, 24)
        rm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rm_btn.setToolTip('Remove room')
        rm_btn.setAccessibleName('Remove room')

        hl.addWidget(lbl_edit, 2)
        hl.addWidget(w_spin)
        hl.addWidget(l_spin)
        hl.addWidget(area)
        hl.addWidget(rm_btn)

        row_data = {'label': lbl_edit, 'w': w_spin, 'l': l_spin, 'widget': row_widget,
                    'applied_w': float(w), 'applied_l': float(l),
                    'applied_label': lbl_edit.text(),
                    'source_id': source_id}
        self._est_sections_rows.append(row_data)
        rm_btn.clicked.connect(lambda: self._est_remove_section_row(row_data))
        w_spin.valueChanged.connect(
            lambda _v, row=row_data: self._est_queue_section_edit(row))
        l_spin.valueChanged.connect(
            lambda _v, row=row_data: self._est_queue_section_edit(row))
        lbl_edit.textChanged.connect(
            lambda text, row=row_data: self._est_preview_section_label(row, text))
        lbl_edit.editingFinished.connect(
            lambda row=row_data: self._est_commit_section_label(row))

        def _paint_area(_v=None, a=area, ws=w_spin, ls=l_spin):
            a.setText(f'{ws.value() * ls.value():,.0f} sf')
        w_spin.valueChanged.connect(_paint_area)
        l_spin.valueChanged.connect(_paint_area)
        for field in (lbl_edit, w_spin, l_spin):
            self._est_row_focus.watch(field, row_data)

        self._est_sections_vl.addWidget(row_widget)
        self._est_refresh_room_summary()

    def _est_remove_section_row(self, row_data: dict):
        """Remove a section. A row that names a drawn room deletes that room."""
        if self._est_rebuilding or self._est_syncing or self._est_loading:
            return
        room = self._est_room_by_id(row_data.get('source_id'))
        if room is not None:
            self._canvas._undo_stack.push(
                _DeleteCmd(self._canvas.scene(), [room]))
            return
        if len(self._est_sections_rows) <= 1:
            return
        self._est_sections_rows.remove(row_data)
        row_data['label'].blockSignals(True)
        row_data['widget'].setParent(None)
        row_data['widget'].deleteLater()
        self._est_on_materials_changed()

    def _est_detect_sections(self):
        """Read geometry from the current drawing and repopulate section rows."""
        scene = self._canvas.scene()
        from items import (GroupItem, RoomItem, JoistFillItem,
                           WallItem, LineItem, ShapeItem)

        # All CAD items — include group children, skip group containers
        all_items = [i for i in scene.items()
                     if hasattr(i, 'to_dict') and not isinstance(i, GroupItem)]

        room_dicts = []

        # ── 1. RoomItem — best source (has explicit w/h and label) ────────
        rooms = [i for i in all_items
                 if isinstance(i, RoomItem)
                 and not getattr(i, '_estimate_ignore', False)]
        if rooms:
            room_dicts = [i.to_dict() for i in rooms]

        # ── 2. JoistFill — each area = one section ────────────────────────
        if not room_dicts:
            joists = [i for i in all_items if isinstance(i, JoistFillItem)]
            if joists:
                room_dicts = [
                    {'label': getattr(i, 'label', '') or f'Section {idx+1}',
                     'w': i.w, 'h': i.h}
                    for idx, i in enumerate(joists)
                ]

        # ── 3-5. Bounding-box fallbacks (Wall → Line → Shape) ─────────────
        def _bbox_from(items_list, key_x1, key_y1, key_x2, key_y2):
            dcts = [i.to_dict() for i in items_list]
            xs = [d[key_x1] for d in dcts] + [d[key_x2] for d in dcts]
            ys = [d[key_y1] for d in dcts] + [d[key_y2] for d in dcts]
            return max(xs) - min(xs), max(ys) - min(ys)

        if not room_dicts:
            walls = [i for i in all_items if isinstance(i, WallItem)]
            if walls:
                w, h = _bbox_from(walls, 'x1', 'y1', 'x2', 'y2')
                room_dicts = [{'label': 'Building', 'w': w, 'h': h}]

        if not room_dicts:
            lines = [i for i in all_items if isinstance(i, LineItem)]
            if lines:
                w, h = _bbox_from(lines, 'x1', 'y1', 'x2', 'y2')
                room_dicts = [{'label': 'Building', 'w': w, 'h': h}]

        if not room_dicts:
            shapes = [i for i in all_items if isinstance(i, ShapeItem)]
            if shapes:
                room_dicts = [
                    {'label': f'Section {idx+1}',
                     'w': i.w, 'h': i.h}
                    for idx, i in enumerate(shapes)
                ]

        # ── 6. Ultimate fallback — bounding box of everything visible ──────
        if not room_dicts and all_items:
            br = scene.itemsBoundingRect()
            if br.width() > 1 and br.height() > 1:
                room_dicts = [{'label': 'Building',
                               'w': br.width(), 'h': br.height()}]

        if not room_dicts:
            QMessageBox.information(
                self, 'Detect Sections',
                'The drawing appears to be empty.\n\n'
                'Draw a rectangle with the Room tool (shortcut M),\n'
                'then click Detect again.')
            return

        # Remove existing rows and repopulate
        for rd in list(self._est_sections_rows):
            rd['widget'].setParent(None)
            rd['widget'].deleteLater()
        self._est_sections_rows.clear()

        for rd in room_dicts:
            name = rd.get('label') or 'Section'
            w_ft = round(rd.get('w', 240) / 12, 1)
            l_ft = round(rd.get('h', 288) / 12, 1)
            self._est_add_section_row(name, w_ft, l_ft, source_id=rd.get('id'))

    def _est_job_roof_label(self, base: str) -> str:
        """Carriage House ADU walk (#30): the Results summary names the 3D roof
        material (Standing seam / Ribbed metal) instead of the estimator
        Shingles / Metal combo, which the 3D roof material pick does not change."""
        pick = self._plan_bldg_get('roof_material')
        if pick == 'standing_seam':
            return 'standing seam metal roofing'
        if pick == 'ribbed_metal':
            return 'ribbed metal roofing'
        return base

    def _est_refresh_job_blurb(self):
        """Name the building, openings, rooms, and exterior finishes on the list."""
        if not hasattr(self, '_est_job'):
            return
        self._est_refresh_preset_blurb()
        from estimator import describe_estimate, describe_footprint
        from items import RoomItem, parse_story
        rows = getattr(self, '_est_sections_rows', [])
        boxes = []
        for row in rows:
            room = self._est_room_by_id(row.get('source_id')) if row.get('source_id') else None
            if room is None:
                continue
            d = room.to_dict()
            boxes.append(QRectF(d['x'], d['y'], d['w'], d['h']))
        if boxes:
            union = boxes[0]
            for box in boxes[1:]:
                union = union.united(box)
            width_ft = union.width() / 12.0
            length_ft = union.height() / 12.0
        elif rows:
            big = max(rows, key=lambda r: float(r['w'].value()) * float(r['l'].value()))
            width_ft = float(big['w'].value())
            length_ft = float(big['l'].value())
        else:
            width_ft = length_ft = 0.0
        label = self._est_bldg_type.currentText()
        kind = {
            'House - Single Story': 'house',
            'House - Two Story': 'two-story house',
            'Cabin': 'cabin',
            'Tiny Home': 'tiny home',
            'Workshop': 'workshop',
            'Sunroom': 'sunroom',
            'Garage - Detached': 'garage',
            'Garage - Attached': 'garage',
            'Shed': 'shed',
            'Barn (Pole Barn)': 'pole barn',
            'Deck': 'deck',
            'Covered Porch': 'porch',
            'Lean-To': 'lean-to',
            'Pergola': 'pergola',
            'Carport': 'carport',
            'Gazebo': 'gazebo',
        }.get(label, 'building')
        doors = wins = 0
        for row in getattr(self, '_est_openings_rows', []):
            qty = int(row['qty'].value())
            if row['type'] == 'door':
                doors += qty
            else:
                wins += qty
        names = [r['label'].text() for r in rows]
        key = _PROJECT_TYPE_KEY.get(label, 'building')
        finishes = []
        if key == 'pole_barn':
            if self._est_chk_siding.isChecked():
                finishes.append({
                    'Metal panels': 'metal walls',
                    'Board & batten': 'board and batten',
                    'LP SmartSide': 'panel siding',
                }.get(self._est_pb_siding.currentText(), 'exterior siding'))
            if self._est_chk_roofing.isChecked():
                finishes.append(self._est_job_roof_label(
                    'roof metal' if 'Metal' in self._est_pb_roof_type.currentText()
                    else 'roof shingles'))
        elif key == 'carport':
            finishes.append('roof metal')
        elif key == 'gazebo':
            finishes.append('roof shingles')
        elif key in ('porch', 'lean_to'):
            finishes.append(self._est_job_roof_label(
                'roof metal' if 'Metal' in self._est_roofing_type.currentText()
                else 'roof shingles'))
        elif key != 'pergola':
            if self._est_chk_siding.isChecked():
                finishes.append('exterior siding')
            if self._est_chk_roofing.isChecked():
                finishes.append(self._est_job_roof_label(
                    'roof metal' if 'Metal' in self._est_roofing_type.currentText()
                    else 'roof shingles'))
        room_dicts = [it.to_dict() for it in self._est_plan_items()
                      if isinstance(it, RoomItem)]
        if kind == 'house' and any(
                parse_story(d.get('_story', 1), 1) >= 2 for d in room_dicts):
            kind = 'two-story house'
        footprint = describe_footprint(room_dicts, kind) if room_dicts else ''
        text = describe_estimate(
            width_ft, length_ft, kind, wins, doors, names, finishes,
            footprint=footprint or None)
        self._est_job_text = text
        self._est_job.setText(text)
        self._est_job.setToolTip(text)

    def _est_get_sections(self) -> list[dict]:
        """Return section list from current UI rows.

        A row linked to a drawn room carries that room's story (0 is
        basement; it is not coerced with ``or 1``). QB's estimator FAIL 6
        can read ``story`` in place of a name-based upstairs guess. The
        extra key is ignored by the current estimator.
        """
        from items import parse_story
        out = []
        for i, r in enumerate(self._est_sections_rows):
            sec = {
                'label': r['label'].text() or f'Section {i+1}',
                'width_ft':  r['w'].value(),
                'length_ft': r['l'].value(),
            }
            room = self._est_room_by_id(r.get('source_id'))
            if room is not None and hasattr(room, 'story'):
                sec['story'] = parse_story(getattr(room, 'story', 1), 1)
            out.append(sec)
        return out

    # ── Drawing ↔ dimensions / materials ─────────────────────────────────────

    def _est_sections_match(self, detected) -> bool:
        """True when the size rows already name these drawn rooms."""
        if len(detected) != len(self._est_sections_rows):
            return False

        def key(source_id, label, w_ft, l_ft):
            return (source_id or '', label or '',
                    round(float(w_ft), 1), round(float(l_ft), 1))

        want = sorted(
            key(rd.get('id'), rd.get('label') or 'Section',
                round(rd.get('w', 240) / 12, 1),
                round(rd.get('h', 288) / 12, 1))
            for rd in detected)
        have = sorted(
            key(row.get('source_id'), row['label'].text() or 'Section',
                row['w'].value(), row['l'].value())
            for row in self._est_sections_rows)
        return want == have

    def _est_preview_section_label(self, row, text: str):
        """Show the typed room name on the plan while the field still has focus."""
        if (self._est_rebuilding or self._est_loading or self._est_syncing
                or not getattr(self, '_est_ready', False)):
            return
        if row not in self._est_sections_rows:
            return
        room = self._est_room_by_id(row.get('source_id'))
        if room is None or room.label == text:
            return
        room.label = text
        room.update()

    def _est_commit_section_label(self, row):
        """Keep the new room name, with undo, once the name field is left."""
        if (self._est_rebuilding or self._est_loading or self._est_syncing
                or not getattr(self, '_est_ready', False)):
            return
        if row not in self._est_sections_rows:
            return
        room = self._est_room_by_id(row.get('source_id'))
        if room is None:
            return
        new = row['label'].text()
        old = row.get('applied_label', room.label)
        if new == old:
            room.label = new
            room.update()
            return

        def _write(it, value, r):
            it.label = value
            it.update()
            r['applied_label'] = value
            if r in self._est_sections_rows and r['label'].text() != value:
                r['label'].blockSignals(True)
                r['label'].setText(value)
                r['label'].blockSignals(False)

        row['applied_label'] = new
        room.label = new
        room.update()
        _est_push_keep_tags(self, _PropCmd(
            'Rename room',
            lambda it=room, v=new, r=row: _write(it, v, r),
            lambda it=room, v=old, r=row: _write(it, v, r)))

    def _est_set_roof_edit(self, pitch=None, overhang_in=None) -> bool:
        """Write a 3D roof edit back to the Roof page (Phase 2, slice 1).

        ``pitch`` is the rise over 12 (one of the Roof-page choices) and ``overhang_in`` the eave
        overhang in inches. Both live in the Roof-page widgets that the estimator and the 3D
        model already read, so the estimate follows the drawing as it does today. One call is
        one undo step. Returns False when nothing changed or the value is not available."""
        pitch_w, oh_w = self._est_pitch, self._est_rafter_overhang
        cur_p, cur_o = pitch_w.currentText(), int(oh_w.value())
        new_p, new_o = cur_p, cur_o
        if pitch is not None:
            cand = f'{int(round(float(pitch)))}/12'
            if pitch_w.findText(cand) < 0:
                return False
            new_p = cand
        if overhang_in is not None:
            new_o = int(round(max(oh_w.minimum(), min(oh_w.maximum(), float(overhang_in)))))
        if (new_p, new_o) == (cur_p, cur_o):
            return False

        roofs = []
        if new_p != cur_p:
            # CQ-16: the takeoff prices one project pitch; drawn roofs that follow a pitch
            # (no fixed peak height) take the new one too, in the same undo step.
            from items import RoofItem
            try:
                roofs = [it for it in self._canvas.scene().items()
                         if isinstance(it, RoofItem) and getattr(it, 'peak_in', None) is None]
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._est_set_roof_edit')
                roofs = []
        old_rp = [(r, r.pitch) for r in roofs]
        new_n = int(new_p.split('/')[0])
        new_rp = [(r, new_n) for r in roofs]

        def _set(p, o, rp=()):
            pitch_w.setCurrentText(p)
            oh_w.setValue(o)
            for r, v in rp:
                try:
                    r.pitch = v
                    r.update()
                except RuntimeError:
                    pass

        _set(new_p, new_o, new_rp)
        _est_push_keep_tags(self, _PropCmd(
            'Materials: Edit roof', lambda: _set(new_p, new_o, new_rp),
            lambda: _set(cur_p, cur_o, old_rp)))
        return True

    def _est_set_floor_edit(self, floor_system=None, crawl_ht=None, joist_size=None) -> bool:
        """Write a 3D floor edit back to the Materials page (Phase 2, slice 2): the Floor system
        list (joist size, spacing, rim), the crawl-space height and the deck joist size. These
        widgets are what the estimator and the 3D model already read. One call is one undo step.
        Returns False when nothing changed or a value is not offered."""
        fs_w, cr_w, js_w = self._est_floor_system, self._est_crawl_ht, self._est_joist_sz
        old = (fs_w.currentData(), cr_w.value(), js_w.currentText())
        new_fs, new_cr, new_js = old
        if floor_system is not None:
            if fs_w.findData(floor_system) < 0:
                return False
            new_fs = floor_system
        if crawl_ht is not None:
            new_cr = max(cr_w.minimum(), min(cr_w.maximum(), float(crawl_ht)))
        if joist_size is not None:
            if js_w.findText(str(joist_size)) < 0:
                return False
            new_js = str(joist_size)
        if (new_fs, new_cr, new_js) == old:
            return False

        def _set(v):
            fs_w.setCurrentIndex(max(0, fs_w.findData(v[0])))
            cr_w.setValue(v[1])
            js_w.setCurrentText(v[2])

        new = (new_fs, new_cr, new_js)
        _set(new)
        _est_push_keep_tags(self, _PropCmd('Materials: Edit floor', lambda: _set(new), lambda: _set(old)))
        return True

    def _fix_set_size(self, item, w, h) -> bool:
        """One undo step: resize a fixture (a stair picked in 3D), same as the Properties width/depth."""
        ow, oh = item._w, item._h
        if (ow, oh) == (w, h):
            return False

        def _s(a, b, it=item):
            it.prepareGeometryChange()
            it._w, it._h = a, b
            it._update_transform_origin()
            it.update()

        _s(w, h)
        self._canvas._undo_stack.push(_PropCmd('Resize stair', lambda: _s(w, h), lambda: _s(ow, oh)))
        return True

    def _est_on_foundation_changed(self, *_):
        """Estimator foundation changes update 3D on the next open/refresh.

        A prior auto-pick or 3D/session key must not outrank the new combo
        value. An explicit 3D choice is remembered only when the user
        changes the 3D Foundation combo, and a file's saved key is used
        until this combo changes.
        """
        self._est_mark_settings_dirty()
        if hasattr(self, '_canvas'):
            self._canvas._project_foundation = None
        self._est_refresh_preset_blurb()
        self._est_on_materials_changed()

    def _est_mark_settings_dirty(self):
        """Mark the sheet modified for a Materials option change.

        Does not push an undo command. Option changes are saved with the
        .acad file, so a dirty title / Save prompt is enough.
        """
        if not getattr(self, '_est_ready', False):
            return
        if (getattr(self, '_est_loading', False)
                or getattr(self, '_est_syncing', False)
                or getattr(self, '_est_rebuilding', False)):
            return
        if getattr(self, '_est_settings_dirty', False):
            return
        self._est_settings_dirty = True
        self._sync_title()

    def _document_is_dirty(self) -> bool:
        """True when the drawing or unsaved Materials options should prompt."""
        stack = getattr(getattr(self, '_canvas', None), '_undo_stack', None)
        if stack is not None and not stack.isClean():
            return True
        return bool(getattr(self, '_est_settings_dirty', False))

    def _deck_opt(self, key):
        o = getattr(self, '_deck_opts', None) or _DECK_OPTS_DEFAULT
        return o.get(key, _DECK_OPTS_DEFAULT[key])

    def _deck_opts_read(self, path):
        """Deck surface / cover from the file's estimator block (missing = wood, no cover)."""
        import json
        o = dict(_DECK_OPTS_DEFAULT)
        try:
            with open(path, 'r', encoding='utf-8') as f:
                est = (json.load(f) or {}).get('estimator') or {}
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            _log.warning('deck options not read from %s: %s', path, exc)
            est = {}
        ds = est.get('deck_surface') if isinstance(est, dict) else None
        if isinstance(ds, dict) and ds.get('material') == 'composite':
            o.update(material='composite',
                     comp_style='solid' if ds.get('style') == 'solid' else 'grooved',
                     comp_color=str(ds.get('color') or ''))
        dc = est.get('deck_cover') if isinstance(est, dict) else None
        if isinstance(dc, dict) and dc.get('style') in ('awning', 'pergola'):
            import deck_cover
            n = deck_cover.norm(dc)
            o.update(cover=n['style'], cover_roofing=n['roofing'], cover_pitch=n['pitch'])
        self._deck_opts = o

    def _set_deck_opts(self, **kw):
        """3D right-click menu: deck surface / cover. Retakes the list and rebuilds 3D."""
        o = dict(getattr(self, '_deck_opts', None) or _DECK_OPTS_DEFAULT)
        o.update({k: v for k, v in kw.items() if k in _DECK_OPTS_DEFAULT})
        if o == getattr(self, '_deck_opts', None):
            return
        self._deck_opts = o
        self._est_on_materials_option_edited()
        self._apply_deck_look(getattr(self, '_viewer3d_dialog', None))
        if 'cover' in kw or 'cover_roofing' in kw or 'cover_pitch' in kw:
            # A cover picked in the 3D menu shows at once (rebuild now, banner clears).
            self._refresh_3d_from_plan(throttle=False, force=True)
            self._fill_prop_deck_cover()

    def _apply_deck_look(self, dlg):
        """A composite deck shows its composite look in 3D; wood keeps the session look."""
        view = getattr(dlg, '_view', None) if dlg is not None else None
        if view is None or not hasattr(view, 'set_deck_look'):
            return
        try:
            if self._deck_opt('material') == 'composite':
                from viewer3d import DECK_COMPOSITE_COLORS
                hx = dict(DECK_COMPOSITE_COLORS).get(self._deck_opt('comp_color'), '#8a8c8b')
                kind = 'comps' if self._deck_opt('comp_style') == 'solid' else 'compg'
                if tuple(getattr(view, '_deck_look', None) or ()) != (kind, hx):
                    view.set_deck_look(kind, hx)
            else:
                cur = getattr(view, '_deck_look', None)
                if cur and cur[0] in ('compg', 'comps'):
                    view.set_deck_look(None)
        except RuntimeError:
            pass

    def _est_on_materials_option_edited(self, *_):
        """A Materials control changed: mark dirty, then retake the list."""
        self._est_mark_settings_dirty()
        self._est_on_materials_changed()

    def _est_on_materials_changed(self, *_):
        """Retake the materials list and refresh an open 3D view."""
        if not getattr(self, '_est_ready', False):
            return
        if self._est_loading or self._est_syncing:
            return
        self._act_calculate_materials()
        self._est_refresh_preset_blurb()
        self._sync_open_3d(reset=False)

    def _est_wire_live_sync(self):
        """Any materials option edits the list immediately."""
        poke = self._est_on_materials_option_edited
        spins = (
            self._est_waste, self._est_crawl_ht, self._est_post_sx,
            self._est_post_sy, self._est_post_ht, self._est_ceil_ht,
            self._est_ftg_depth, self._est_brd_width, self._est_rafter_overhang,
            self._est_wind_speed, self._est_ground_snow,
            self._est_os_post_ht, self._est_os_post_sp, self._est_os_slat_sp,
            self._est_pb_col_sp, self._est_pb_col_embed, self._est_pb_col_ht,
            self._est_pb_hole_dia, self._est_pb_bags,
            self._est_pb_wainscot_ht, self._est_wain_ht,
        )
        combos = (
            self._est_stock, self._est_concrete_supply,
            self._est_truss_source, self._est_wind_exposure,
            self._est_lumber_species, self._est_joist_sz,
            self._est_deck_type, self._est_surface_mode, self._est_rail_cap,
            self._est_stud_sp,
            self._est_stud_sz, self._est_plates, self._est_roof_system,
            self._est_truss_type, self._est_truss_sp, self._est_pitch,
            self._est_rafter_sp, self._est_ftg_dia, self._est_flooring_type,
            self._est_floor_system, self._est_wall_insul,
            self._est_siding_type, self._est_roofing_type, self._est_ceiling_insul,
            self._est_drywall_wall, self._est_drywall_ceiling,
            self._est_os_post_size, self._est_os_beam, self._est_os_rafter,
            self._est_os_rafter_sp, self._est_os_roof, self._est_pb_col_size,
            self._est_pb_girt_sp, self._est_pb_truss_sp, self._est_pb_purlin_sp,
            self._est_pb_roof_type, self._est_pb_siding,
            self._est_pb_roof_color, self._est_pb_wall_color, self._est_pb_trim_color,
            self._est_pb_wainscot_color,
            self._est_wain_mat, self._est_wain_color,
            self._est_pb_skirt,
            self._est_pb_slab, self._est_pb_band_size,
        )
        checks = (
            self._est_chk_substructure, self._est_chk_decking, self._est_chk_walls,
            self._est_chk_hardware, self._est_chk_concrete, self._est_chk_drywall,
            self._est_chk_insulation, self._est_chk_flooring,
            self._est_chk_doors_windows, self._est_chk_siding, self._est_chk_roof,
            self._est_chk_roofing, self._est_chk_roof_extras,
            self._est_chk_trim, self._est_chk_finish,
            self._est_chk_electrical, self._est_chk_plumbing, self._est_chk_hvac,
            self._est_chk_fixtures, self._est_prefer_2ply_beams,
            self._est_cathedral,
            self._est_pb_wainscot, self._est_wain_on,
            self._est_pb_attached_heated,
        )
        for spin in spins:
            spin.valueChanged.connect(poke)
        for combo in combos:
            combo.currentTextChanged.connect(poke)
        self._est_roof_material.currentTextChanged.connect(self._est_mat_from_unified)
        self._est_wall_material.currentTextChanged.connect(self._est_mat_from_unified)
        self._est_roof_material.currentTextChanged.connect(poke)
        self._est_wall_material.currentTextChanged.connect(poke)
        self._est_roofing_type.currentTextChanged.connect(
            lambda *_: self._est_mat_from_legacy('roof_house'))
        self._est_pb_roof_type.currentTextChanged.connect(
            lambda *_: self._est_mat_from_legacy('roof_pb'))
        self._est_os_roof.currentTextChanged.connect(
            lambda *_: self._est_mat_from_legacy('roof_os'))
        self._est_pb_siding.currentTextChanged.connect(
            lambda *_: self._est_mat_from_legacy('wall_pb'))
        self._est_foundation.currentTextChanged.connect(
            self._est_on_foundation_changed)
        self._est_foundation.currentTextChanged.connect(self._sync_access_foundation)
        for chk in checks:
            chk.toggled.connect(poke)

    def _est_plan_items(self):
        """CAD items on the sheet, skipping group containers."""
        from items import GroupItem
        return [i for i in self._canvas.scene().items()
                if hasattr(i, 'to_dict') and not isinstance(i, GroupItem)
                and not isinstance(i.parentItem(), GroupItem)]

    def _est_masses(self) -> list[dict]:
        """One entry per building on the sheet (rooms that touch).

        A two-story preset draws the upper floor below the main floor and
        marks it reference-only. That upper plan stays with the main mass
        instead of becoming a second building.
        """
        from items import RoomItem
        rooms = [i for i in self._est_plan_items()
                 if isinstance(i, RoomItem)
                 and not getattr(i, '_estimate_ignore', False)]
        if not rooms:
            return []
        rects = []
        for room in rooms:
            d = room.to_dict()
            rects.append(QRectF(d['x'], d['y'], d['w'], d['h']))
        parent = list(range(len(rooms)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for i in range(len(rooms)):
            grown = rects[i].adjusted(-36, -36, 36, 36)
            for j in range(i + 1, len(rooms)):
                if grown.intersects(rects[j]):
                    parent[find(j)] = find(i)
        groups: dict[int, list] = {}
        for i, room in enumerate(rooms):
            groups.setdefault(find(i), []).append(i)
        masses = []
        all_items = self._est_plan_items()
        for idxs in groups.values():
            rect = QRectF(rects[idxs[0]])
            for i in idxs[1:]:
                rect = rect.united(rects[i])
            hit = rect.adjusted(-12, -48, 12, 12)
            main_items = []
            for it in all_items:
                if getattr(it, '_estimate_ignore', False):
                    continue
                c = self._est_item_anchor(it)
                if hit.contains(c):
                    main_items.append(it)
            upper = []
            upper_rooms = []
            for it in all_items:
                if not getattr(it, '_estimate_ignore', False):
                    continue
                c = self._est_item_anchor(it)
                if rect.left() - 12 <= c.x() <= rect.right() + 12 and c.y() > rect.bottom():
                    upper.append(it)
                    if isinstance(it, RoomItem):
                        upper_rooms.append(it)
            label = 'Main'
            if len(idxs) == 1:
                label = rooms[idxs[0]].label or 'Main'
            masses.append({
                'rect': rect,
                'label': label,
                'w_ft': rect.width() / 12.0,
                'l_ft': rect.height() / 12.0,
                'main_items': main_items,
                'upper_items': upper,
                'upper_rooms': upper_rooms,
            })
        masses.sort(key=lambda m: (m['rect'].left(), m['rect'].top()))
        return masses

    def _est_item_anchor(self, it) -> QPointF:
        """A point on the item itself, not the swing or the selection tab."""
        from items import RoomItem, WallItem, LineItem, WindowItem
        if isinstance(it, RoomItem):
            d = it.to_dict()
            return QPointF(d['x'] + d['w'] / 2.0, d['y'] + d['h'] / 2.0)
        if isinstance(it, (WallItem, LineItem, WindowItem)):
            d = it.to_dict()
            return QPointF((d['x1'] + d['x2']) / 2.0, (d['y1'] + d['y2']) / 2.0)
        p = it.pos()
        return QPointF(p.x(), p.y())

    def _est_on_drawing_changed(self, *_):
        """The sheet changed: copy its openings up, then retake sizes and materials."""
        if not getattr(self, '_est_ready', False):
            return
        if self._est_loading or self._est_syncing:
            return
        self._est_section_timer.stop()
        self._est_syncing = True
        try:
            self._est_pull_openings()
        finally:
            self._est_syncing = False
        self._est_sync_wain_scope()
        self._est_on_materials_changed()

    def _est_opening_specs(self, kind: str) -> list[tuple]:
        specs = []
        for row in self._est_openings_rows:
            if row['type'] != kind:
                continue
            key = (int(round(row['w'])), int(round(row['h'])))
            specs.extend([key] * int(row['qty'].value()))
        return specs

    def _est_drawn_openings(self, kind: str) -> list[tuple]:
        from items import DoorItem, WindowItem
        found = []
        for it in self._est_plan_items():
            if getattr(it, '_estimate_ignore', False):
                continue
            if kind == 'door' and isinstance(it, DoorItem):
                found.append((it, (int(round(it.door_width)), int(round(it.door_height)))))
            elif kind == 'window' and isinstance(it, WindowItem):
                import math
                found.append((it, (int(round(math.hypot(it.dx, it.dy))),
                                   int(round(it.win_height)))))
        return found

    def _est_pull_openings(self):
        """Make the schedule list the openings that are actually drawn."""
        from items import DoorItem, WindowItem
        import math
        groups = []
        index = {}
        for it in self._est_plan_items():
            if getattr(it, '_estimate_ignore', False):
                continue
            if isinstance(it, DoorItem):
                key = ('door', int(round(it.door_width)), int(round(it.door_height)))
            elif isinstance(it, WindowItem):
                key = ('window', int(round(math.hypot(it.dx, it.dy))),
                       int(round(it.win_height)))
            else:
                continue
            if key not in index:
                index[key] = len(groups)
                groups.append([key, 0])
            groups[index[key]][1] += 1
        current = [(r['type'], int(round(r['w'])), int(round(r['h'])), int(r['qty'].value()))
                   for r in self._est_openings_rows]
        wanted = [(k[0], k[1], k[2], n) for k, n in groups]
        if current == wanted:
            return
        for row in list(self._est_openings_rows):
            row['widget'].setParent(None)
            row['widget'].deleteLater()
        self._est_openings_rows.clear()
        for (kind, w, h), n in groups:
            self._est_add_opening(kind, w, h, _fmt_wh(w, h), n)

    def _est_queue_section_edit(self, row):
        if self._est_loading or self._est_syncing or not self._est_ready:
            return
        self._est_pending_section = row
        self._est_section_timer.start()

    def _est_flush_section_edits(self):
        row = self._est_pending_section
        self._est_pending_section = None
        if row is None or row not in self._est_sections_rows:
            return
        if self._est_loading or self._est_syncing or not self._est_ready:
            return
        w, l = float(row['w'].value()), float(row['l'].value())
        if abs(w - row.get('applied_w', w)) < 0.05 and abs(l - row.get('applied_l', l)) < 0.05:
            return
        self._est_apply_section_size(row, w, l)

    def _est_on_add_section(self):
        self._est_add_section_row()
        if self._est_masses() and not self._est_syncing and not self._est_loading:
            row = self._est_sections_rows[-1]
            self._est_apply_section_size(row, float(row['w'].value()), float(row['l'].value()))

    def _est_room_by_id(self, source_id):
        from items import RoomItem
        if not source_id:
            return None
        for it in self._est_plan_items():
            if isinstance(it, RoomItem) and getattr(it, 'item_id', None) == source_id:
                return it
        return None

    def _est_apply_section_size(self, row, new_w: float, new_l: float):
        """Resize the room this row names, or let an empty sheet use the numbers."""
        if row not in self._est_sections_rows:
            return
        room = self._est_room_by_id(row.get('source_id'))
        if room is None:
            if self._est_masses():
                self._est_syncing = True
                try:
                    self._est_add_shell_mass(row, new_w, new_l)
                finally:
                    self._est_syncing = False
                self._est_on_drawing_changed()
            else:
                row['applied_w'] = new_w
                row['applied_l'] = new_l
                self._est_on_materials_changed()
            return
        self._est_syncing = True
        try:
            self._est_resize_room(room, new_w * 12.0, new_l * 12.0)
            row['applied_w'] = new_w
            row['applied_l'] = new_l
        finally:
            self._est_syncing = False
        self._est_on_drawing_changed()

    def _geom_snap(self, item) -> dict:
        from items import RoomItem, WallItem, LineItem, ShapeItem, WindowItem, JoistFillItem
        snap = {'pos': QPointF(item.pos())}
        if isinstance(item, RoomItem):
            snap['rect'] = QRectF(item.rect())
        elif isinstance(item, (WallItem, LineItem)):
            snap['line'] = QLineF(item.line())
        elif isinstance(item, (ShapeItem, JoistFillItem)):
            snap['w'] = float(item.w)
            snap['h'] = float(item.h)
        elif isinstance(item, WindowItem):
            snap['dx'] = float(item.dx)
            snap['dy'] = float(item.dy)
            snap['wh'] = float(item.win_height)
        return snap

    def _geom_apply(self, item, snap: dict):
        item.prepareGeometryChange()
        item.setPos(snap['pos'])
        if 'rect' in snap:
            item.setRect(snap['rect'])
        if 'line' in snap:
            item.setLine(snap['line'])
        if 'w' in snap:
            item.w = snap['w']
            item.h = snap['h']
        if 'dx' in snap:
            item.dx = snap['dx']
            item.dy = snap['dy']
            item.win_height = snap['wh']
        item.update()

    def _est_resize_room(self, room, new_w: float, new_h: float):
        """Grow or shrink one room from its top-left and carry the walls with it.

        Anything on the room's right or bottom edge moves with that edge, and
        anything past the edge moves by the same amount, so the rest of the
        plan stays tight against it. Door and window sizes stay put.
        """
        box = self._item_box(room)
        dx = new_w - box.width()
        dy = new_h - box.height()
        if abs(dx) < 0.5 and abs(dy) < 0.5:
            return
        tol = 2.0
        pairs = []
        from items import DoorItem as _D, WindowItem as _W
        plan = self._est_plan_items()
        # Openings on a wall follow it by their offset (kept as is while it
        # still fits). Their wall_id/offset/pose are recorded for undo.
        hosted = [it for it in plan
                  if isinstance(it, (_D, _W)) and it.wall_id
                  and it.parentItem() is None and it.host_wall() is not None]
        hosted_ids = {id(it) for it in hosted}
        before_hs = {id(it): it.host_state() for it in hosted}
        from items import collect_detached, detach_notice_text
        # Several walls can shorten at once: count the detached openings
        # across all of them and show one total after the command is pushed.
        with collect_detached() as gone:
            for it in plan:
                if id(it) in hosted_ids:
                    continue
                before = self._geom_snap(it)
                after = self._geom_moved_edge(
                    it, before, box.right(), box.bottom(), dx, dy, tol, it is room)
                self._geom_apply(it, after)
                pairs.append((it, before, after))
        host = [(it, before_hs[id(it)], it.host_state()) for it in hosted]
        if pairs or host:
            _est_push_keep_tags(self, 
                _GeomSnapCmd(self._geom_apply, pairs, 'Resize room', host))
            if gone:
                self._canvas.status_notice.emit(detach_notice_text(len(gone)))

    def _item_box(self, it) -> QRectF:
        from items import RoomItem, WallItem, LineItem, WindowItem, ShapeItem, JoistFillItem
        if isinstance(it, RoomItem):
            d = it.to_dict()
            return QRectF(d['x'], d['y'], d['w'], d['h'])
        if isinstance(it, (WallItem, LineItem, WindowItem)):
            d = it.to_dict()
            x1, y1, x2, y2 = d['x1'], d['y1'], d['x2'], d['y2']
            return QRectF(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1))
        if isinstance(it, (ShapeItem, JoistFillItem)):
            p = it.pos()
            return QRectF(p.x(), p.y(), float(it.w), float(it.h))
        p = it.pos()
        return QRectF(p.x(), p.y(), 0.0, 0.0)

    def _geom_moved_edge(self, item, snap, right, bottom, dx, dy, tol, is_target):
        from items import RoomItem

        def mx(x):
            return x + dx if dx and x >= right - tol else x

        def my(y):
            return y + dy if dy and y >= bottom - tol else y

        if 'line' in snap:
            p = snap['pos']
            ln = snap['line']
            x1, y1 = mx(p.x() + ln.x1()), my(p.y() + ln.y1())
            x2, y2 = mx(p.x() + ln.x2()), my(p.y() + ln.y2())
            out = {'pos': QPointF(0, 0), 'line': QLineF(x1, y1, x2, y2)}
            return out
        p = snap['pos']
        if isinstance(item, RoomItem) and 'rect' in snap:
            r = snap['rect']
            left, top = p.x() + r.x(), p.y() + r.y()
            rw, rh = r.width(), r.height()
            if is_target:
                return {'pos': QPointF(left - r.x(), top - r.y()),
                        'rect': QRectF(r.x(), r.y(), max(36.0, rw + dx), max(36.0, rh + dy))}
            nx, ny = left, top
            if dx:
                if left >= right - tol:
                    nx = left + dx
                elif left + rw >= right - tol:
                    rw += dx
            if dy:
                if top >= bottom - tol:
                    ny = top + dy
                elif top + rh >= bottom - tol:
                    rh += dy
            return {'pos': QPointF(nx - r.x(), ny - r.y()),
                    'rect': QRectF(r.x(), r.y(), max(36.0, rw), max(36.0, rh))}
        nx, ny = mx(p.x()), my(p.y())
        out = {'pos': QPointF(nx, ny)}
        if 'w' in snap:
            w, h = snap['w'], snap['h']
            if dx and p.x() < right - tol and p.x() + w >= right - tol:
                w += dx
                nx = p.x()
            if dy and p.y() < bottom - tol and p.y() + h >= bottom - tol:
                h += dy
                ny = p.y()
            out['pos'] = QPointF(nx, ny)
            out['w'] = w
            out['h'] = h
        if 'dx' in snap:
            out['dx'] = snap['dx']
            out['dy'] = snap['dy']
            out['wh'] = snap['wh']
        return out

    def _est_add_shell_mass(self, row, w_ft: float, l_ft: float):
        """Draw one more footprint beside the buildings already on the sheet."""
        from items import RoomItem, WallItem
        masses = self._est_masses()
        x0 = (max(m['rect'].right() for m in masses) + 48.0) if masses else 0.0
        w = max(48.0, w_ft * 12.0)
        h = max(48.0, l_ft * 12.0)
        room = RoomItem(w, h)
        room.label = row['label'].text() or 'Section'
        room.setPos(x0, 0.0)
        walls = [
            WallItem(x0, 0, x0 + w, 0, 'exterior_6'),
            WallItem(x0 + w, 0, x0 + w, h, 'exterior_6'),
            WallItem(x0 + w, h, x0, h, 'exterior_6'),
            WallItem(x0, h, x0, 0, 'exterior_6'),
        ]
        scene = self._canvas.scene()
        stack = self._canvas._undo_stack
        stack.beginMacro('Add section')
        for it in (room, *walls):
            it._preset_plan = True
            scene.addItem(it)
            stack.push(_AddCmd(scene, it))
        stack.endMacro()

    def _est_opening_anchor(self, kind: str, width: float) -> tuple[float, float]:
        from items import DoorItem, WindowItem
        masses = self._est_masses()
        if not masses:
            return 24.0, 0.0
        rect = masses[0]['rect']
        y = rect.top() if kind == 'door' else rect.bottom()
        taken = []
        for it in self._est_plan_items():
            if getattr(it, '_estimate_ignore', False):
                continue
            if kind == 'door' and isinstance(it, DoorItem) and abs(it.pos().y() - y) < 18:
                taken.append((it.pos().x(), it.pos().x() + it.door_width))
            elif kind == 'window' and isinstance(it, WindowItem) and abs(it.pos().y() - y) < 18:
                taken.append((it.pos().x(), it.pos().x() + abs(it.dx)))
        x = rect.left() + 18.0
        limit = rect.right() - 18.0
        for a, b in sorted(taken):
            if x + width <= a - 6:
                break
            x = max(x, b + 6)
        if x + width > limit:
            x = rect.left() + 18.0
        return x, y

    def _est_push_openings(self):
        """Add or remove drawn openings so the sheet matches the schedule."""
        if self._est_syncing or self._est_loading:
            return
        self._est_syncing = True
        scene = self._canvas.scene()
        stack = self._canvas._undo_stack
        stack.beginMacro('Update openings')
        try:
            for kind, make in (('door', self._est_make_door), ('window', self._est_make_window)):
                want = self._est_opening_specs(kind)
                have = self._est_drawn_openings(kind)
                used = [False] * len(have)
                for key in want:
                    hit = None
                    for i, (it, got) in enumerate(have):
                        if not used[i] and got == key:
                            used[i] = True
                            hit = it
                            break
                    if hit is None:
                        item = make(key[0], key[1])
                        item._preset_plan = True
                        item._schedule_added = True
                        scene.addItem(item)
                        stack.push(_AddCmd(scene, item))
                extras = [it for i, (it, _k) in enumerate(have) if not used[i]]
                extras.sort(key=lambda it: (not getattr(it, '_schedule_added', False),))
                for it in extras:
                    stack.push(_DeleteCmd(scene, [it]))
        finally:
            stack.endMacro()
            self._est_syncing = False
        self._est_on_drawing_changed()

    def _est_make_door(self, width: float, height: float):
        from items import DoorItem
        x, y = self._est_opening_anchor('door', width)
        door = DoorItem(width, height)
        from door_styles import inferred_style
        bt = (_PROJECT_TYPE_KEY.get(self._est_bldg_type.currentText(), 'building')
              if hasattr(self, '_est_bldg_type') else None)
        if inferred_style({'width': width}, building_type=bt) == 'overhead':
            door.set_style('overhead')          # UX1: the estimator's garage opening is an overhead door
        door.setPos(x, y)
        return door

    def _est_make_window(self, width: float, height: float):
        from items import WindowItem
        x, y = self._est_opening_anchor('window', width)
        win = WindowItem(width, 0, height)
        win.setPos(x, y)
        return win

    # ── Code Compliance actions ───────────────────────────────────────────────

    def _pick_code_combo(self, combo, value, known: dict, kind: str):
        """Select a built-in label, or add one custom "(saved)" item."""
        value = int(round(float(value)))
        combo.blockSignals(True)
        for index in range(combo.count() - 1, -1, -1):
            if combo.itemText(index).endswith('(saved)'):
                combo.removeItem(index)
        if value in known:
            combo.setCurrentText(known[value])
        else:
            label = f'{value}" (saved)' if kind == 'in' else f'{value} psf (saved)'
            combo.addItem(label)
            combo.setCurrentText(label)
        combo.blockSignals(False)

    def _sync_code_combos(self):
        """Dock lists follow the saved file. A known label still wins later."""
        from app_defaults import load_defaults
        code = load_defaults()['code']
        self._pick_code_combo(
            self._est_ky_snow, code['ground_snow_psf'],
            {20: '20 psf (central KY)', 25: '25 psf', 30: '30 psf'}, 'psf')
        self._pick_code_combo(
            self._est_ky_soil, code['soil_bearing_psf'],
            {1500: '1500 psf (default)', 2000: '2000 psf', 3000: '3000 psf'}, 'psf')
        self._pick_code_combo(
            self._est_ky_frost, code['frost_depth_in'],
            {24: '24" (minimum, default)', 30: '30"', 36: '36"',
             42: '42"'}, 'in')

    def _build_ky_settings(self) -> dict:
        """Saved code numbers, with the dock lists winning for a known label."""
        from app_defaults import load_defaults
        snow_map  = {'20 psf (central KY)': 20, '25 psf': 25, '30 psf': 30}
        soil_map  = {'1500 psf (default)': 1500, '2000 psf': 2000, '3000 psf': 3000}
        frost_map = {'24" (minimum, default)': 24, '30"': 30,
                     '36"': 36, '42"': 42}
        ky = dict(load_defaults()['code'])
        snow_label = self._est_ky_snow.currentText()
        soil_label = self._est_ky_soil.currentText()
        frost_label = self._est_ky_frost.currentText()
        if snow_label in snow_map:
            ky['ground_snow_psf'] = snow_map[snow_label]
        if soil_label in soil_map:
            ky['soil_bearing_psf'] = soil_map[soil_label]
        if frost_label in frost_map:
            ky['frost_depth_in'] = frost_map[frost_label]
        ky['wind_speed_mph'] = self._est_wind_speed_value()
        ky['wind_exposure'] = self._est_wind_exposure_value()
        ky['lumber_species'] = self._est_lumber_species_value()
        return ky

    def _collect_item_dicts(self) -> list[dict]:
        """Return serialised scene items honoring current scope selection."""
        c = self._canvas
        scene = c.scene()
        from items import GroupItem
        if self._est_scope.currentText() == 'Selection only':
            raw = [i for i in scene.selectedItems() if hasattr(i, 'to_dict')]
        else:
            raw = [i for i in scene.items() if hasattr(i, 'to_dict')]
        return [i.to_dict() for i in raw
                if not isinstance(i.parentItem(), GroupItem)
                and not getattr(i, '_estimate_ignore', False)]

    def _est_refill_surface(self, enclosed: bool):
        """House sub-floor is Advantech. A deck keeps boards or plywood."""
        combo = self._est_deck_type
        combo.blockSignals(True)
        prev = combo.currentData()
        combo.clear()
        if enclosed:
            combo.addItem('Advantech 4×8 T&G', 'plywood')
        else:
            combo.addItem('Deck boards', 'deck_board')
            combo.addItem('Plywood / OSB', 'plywood')
        idx = combo.findData(prev) if prev else -1
        combo.setCurrentIndex(idx if idx >= 0 else 0)
        combo.blockSignals(False)

    def _est_concrete_supply_value(self) -> str:
        v = self._est_concrete_supply.currentData()
        return v if v in ('auto', 'ready_mix', 'bags') else 'auto'

    def _est_truss_source_value(self) -> str:
        v = self._est_truss_source.currentData()
        return v if v in ('bought', 'site_built') else 'bought'

    def _est_set_concrete_supply(self, v):
        if v in ('auto', 'ready_mix', 'bags'):
            self._est_pick_data(self._est_concrete_supply, v)

    def _est_set_truss_source(self, v):
        if v in ('bought', 'site_built'):
            self._est_pick_data(self._est_truss_source, v)

    def _est_wind_speed_value(self) -> int:
        n, _warn = parse_wind_speed(self._est_wind_speed.value())
        return n

    def _est_wind_exposure_value(self) -> str:
        v, _warn = parse_wind_exposure(self._est_wind_exposure.currentData())
        return v

    def _est_lumber_species_value(self) -> str:
        v, _warn = parse_lumber_species(self._est_lumber_species.currentData())
        return v

    def _est_set_wind_speed(self, v):
        n, _warn = parse_wind_speed(v)
        self._est_wind_speed.setValue(n)

    def _est_ground_snow_value(self) -> int:
        n, _warn = parse_ground_snow(self._est_ground_snow.value())
        return n

    def _est_set_ground_snow(self, v):
        n, _warn = parse_ground_snow(v)
        self._est_ground_snow.setValue(n)

    def _est_prefer_2ply_beams_value(self) -> bool:
        return bool(self._est_prefer_2ply_beams.isChecked())

    def _est_set_prefer_2ply_beams(self, v):
        self._est_prefer_2ply_beams.setChecked(_as_pref_2ply(v))

    def _est_set_wind_exposure(self, v):
        letter, _warn = parse_wind_exposure(v)
        self._est_pick_data(self._est_wind_exposure, letter)

    def _est_set_lumber_species(self, v):
        species, _warn = parse_lumber_species(v)
        self._est_pick_data(self._est_lumber_species, species)

    def _est_pb_band_size_value(self) -> str:
        data = self._est_pb_band_size.currentData()
        return '' if data is None else str(data).strip()

    def _est_allowed_pb_band_sizes(self) -> list:
        return [self._est_pb_band_size.itemData(i)
                for i in range(self._est_pb_band_size.count())]

    def _est_set_pb_band_size(self, v) -> None:
        allowed = self._est_allowed_pb_band_sizes()
        val, _warn = parse_pb_band_size(v, allowed=allowed)
        idx = self._est_pb_band_size.findData(val)
        if idx < 0:
            idx = self._est_pb_band_size.findData(PB_BAND_SIZE_DEFAULT)
        self._est_pb_band_size.setCurrentIndex(max(0, idx))

    def _est_pb_hole_dia_value(self) -> float:
        try:
            n = float(self._est_pb_hole_dia.value())
        except (TypeError, ValueError):
            n = 0.0
        return n if n > 0 else 0.0

    def _est_set_pb_hole_dia(self, v) -> None:
        n, _warn = parse_pb_hole_dia(
            v,
            lo=self._est_pb_hole_dia.minimum(),
            hi=self._est_pb_hole_dia.maximum(),
        )
        self._est_pb_hole_dia.setValue(n)

    def _est_pb_bags_value(self) -> float:
        try:
            n = float(self._est_pb_bags.value())
        except (TypeError, ValueError):
            n = 0.0
        return n if n > 0 else 0.0

    def _est_set_pb_bags(self, v) -> None:
        n, _warn = parse_pb_bags_per_hole(
            v,
            lo=self._est_pb_bags.minimum(),
            hi=self._est_pb_bags.maximum(),
        )
        self._est_pb_bags.setValue(n)

    def _est_apply_prefer_2ply_beams(self, settings):
        """Set prefer_2ply_beams only if EstimatorSettings accepts it (qb-r15)."""
        # TODO(qb-r15): drop the guard once the field ships on EstimatorSettings.
        val = self._est_prefer_2ply_beams_value()
        fields = getattr(EstimatorSettings, '__dataclass_fields__', {}) or {}
        if 'prefer_2ply_beams' in fields or hasattr(settings, 'prefer_2ply_beams'):
            setattr(settings, 'prefer_2ply_beams', val)
        return settings


    def _est_drywall_in_value(self, combo) -> float:
        data = combo.currentData()
        try:
            v = float(data)
        except (TypeError, ValueError):
            return 0.0
        return v if v > 0 else 0.0

    def _est_set_drywall_in(self, combo, inches) -> None:
        v, _warn = parse_drywall_in(inches)
        idx = combo.findData(v)
        if idx < 0:
            idx = combo.findData(0.0)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    def _est_pb_color_hex(self, which: str) -> str:
        """Current pole-barn metal color combo as a #rrggbb hex."""
        from metal_palette import (
            DEFAULT_ROOF_COLOR, DEFAULT_TRIM_COLOR, DEFAULT_WALL_COLOR,
            normalize_metal_color,
        )
        fallback = {
            'roof': DEFAULT_ROOF_COLOR,
            'wall': DEFAULT_WALL_COLOR,
            'trim': DEFAULT_TRIM_COLOR,
            'wainscot': DEFAULT_ROOF_COLOR,
        }.get(which, DEFAULT_WALL_COLOR)
        cb = getattr(self, f'_est_pb_{which}_color', None)
        if cb is None:
            return fallback
        try:
            raw = cb.currentData() or cb.currentText() or fallback
        except RuntimeError:
            return fallback
        return normalize_metal_color(raw, fallback)

    def _est_set_pb_color(self, which: str, value) -> None:
        """Select a metal-color combo from a hex or palette name."""
        from metal_palette import (
            DEFAULT_ROOF_COLOR, DEFAULT_TRIM_COLOR, DEFAULT_WALL_COLOR,
            normalize_metal_color,
        )
        cb = getattr(self, f'_est_pb_{which}_color', None)
        if cb is None:
            return
        fallback = {
            'roof': DEFAULT_ROOF_COLOR,
            'wall': DEFAULT_WALL_COLOR,
            'trim': DEFAULT_TRIM_COLOR,
            'wainscot': DEFAULT_ROOF_COLOR,
        }.get(which, DEFAULT_WALL_COLOR)
        hx = normalize_metal_color(value, fallback)
        idx = cb.findData(hx)
        if idx < 0:
            # try case-insensitive data / text
            want = str(hx).lower()
            for i in range(cb.count()):
                data = cb.itemData(i)
                if str(data or '').lower() == want or cb.itemText(i).lower() == str(value or '').lower():
                    idx = i
                    break
        if idx >= 0:
            cb.setCurrentIndex(idx)


    def _est_sync_pb_wainscot_rows(self, _checked=None):
        """Enable height and color only when the wainscot option is on."""
        on = bool(getattr(self, '_est_pb_wainscot', None)
                  and self._est_pb_wainscot.isChecked())
        for w in (getattr(self, '_est_pb_wainscot_ht', None),
                  getattr(self, '_est_pb_wainscot_color', None)):
            if w is not None:
                w.setEnabled(on)

    def _est_set_pb_attached_heated(self, value) -> None:
        cb = getattr(self, '_est_pb_attached_heated', None)
        if cb is None:
            return
        if isinstance(value, str):
            on = value.strip().lower() in ('1', 'true', 'yes', 'on')
        else:
            on = bool(value)
        cb.blockSignals(True)
        cb.setChecked(on)
        cb.blockSignals(False)

    def _est_set_pb_wainscot(self, value) -> None:
        cb = getattr(self, '_est_pb_wainscot', None)
        if cb is None:
            return
        if isinstance(value, str):
            on = value.strip().lower() in ('1', 'true', 'yes', 'on')
        else:
            on = bool(value)
        cb.blockSignals(True)
        cb.setChecked(on)
        cb.blockSignals(False)
        self._est_sync_pb_wainscot_rows()

    def _est_set_pb_wainscot_ht(self, value) -> None:
        sb = getattr(self, '_est_pb_wainscot_ht', None)
        if sb is None:
            return
        try:
            ft = float(value)
        except (TypeError, ValueError):
            return
        sb.setValue(max(3.0, min(6.0, ft)))


    # ── Per-structure wainscot (houses, sheds, garages; owner t795u) ─────────
    def _est_wain_fill_colors(self, keep=None):
        """Fill the color combo with the material's colors, names exactly as
        the source prints them, each with an approximate swatch."""
        import wainscot_catalog as wc
        from PySide6.QtGui import QColor, QPixmap, QIcon
        mid = str(self._est_wain_mat.currentData() or wc.DEFAULT_MATERIAL)
        cb = self._est_wain_color
        cb.blockSignals(True)
        cb.clear()
        for name, hx in wc.color_choices(mid):
            pm = QPixmap(14, 14)
            pm.fill(QColor(hx))
            cb.addItem(QIcon(pm), name, name)
        idx = cb.findData(wc.color_name(mid, keep)) if keep else 0
        cb.setCurrentIndex(max(0, idx))
        cb.blockSignals(False)

    def _est_on_wain_material(self, _i=None):
        prev = self._est_wain_color.currentData()
        self._est_wain_fill_colors(keep=prev)

    def _est_sync_wain_rows(self, _checked=None):
        """Height, material and color apply only when the wainscot is on."""
        on = bool(self._est_wain_on.isChecked())
        for w in (self._est_wain_ht, self._est_wain_mat, self._est_wain_color,
                  getattr(self, '_est_wain_scope', None)):
            if w is not None:
                w.setEnabled(on)

    # ── per-wall wainscot choice (owner t809u) ────────────────────────────────

    def _wain_scene_walls(self) -> list:
        """Every drawn outside wall (interior partitions never carry the building wainscot)."""
        from items import WallItem as _WI
        return [i for i in self._canvas.scene().items()
                if isinstance(i, _WI) and i.wall_type != 'interior']

    def _wain_selected_walls(self) -> list:
        from items import WallItem as _WI
        return [i for i in self._canvas.scene().selectedItems() if isinstance(i, _WI)]

    def _wain_push(self, rows, text: str) -> bool:
        """rows = [(wall, old_off, new_off)]; one undo step. False when nothing changes."""
        rows = [(w, bool(o), bool(n)) for w, o, n in rows if bool(o) != bool(n)]
        if not rows:
            return False

        def _set(vals):
            for w, v in vals:
                w.wainscot_off = bool(v)
                w.update()

        def _a(r=rows):
            _set([(w, n) for w, _o, n in r])

        def _r(r=rows):
            _set([(w, o) for w, o, _n in r])

        _a()
        self._canvas._undo_stack.push(_PropCmd(text, _a, _r))
        self._est_sync_wain_scope()
        return True

    def _wain_set_selected(self, on: bool):
        walls = self._wain_selected_walls()
        n = len(walls)
        self._wain_push([(w, w.wainscot_off, not on) for w in walls],
                        f"Wainscot {'on' if on else 'off'} ({n} wall{'s' if n != 1 else ''})")

    def _wain_only_selected(self):
        sel = self._wain_selected_walls()
        if not sel:
            return
        chosen = {id(w) for w in sel}
        rows = [(w, w.wainscot_off, id(w) not in chosen) for w in self._wain_scene_walls()]
        rows += [(w, w.wainscot_off, False) for w in sel if w.wall_type == 'interior']
        self._wain_push(rows, 'Wainscot on selected walls only')

    def _wain_all(self):
        self._wain_push([(w, w.wainscot_off, False) for w in self._wain_scene_walls()
                         + self._wain_selected_walls()], 'Wainscot on all walls')

    def _wain_none(self):
        self._wain_push([(w, w.wainscot_off, True) for w in self._wain_scene_walls()],
                        'Clear wainscot from all walls')

    def _add_wainscot_menu(self, menu, selected):
        """Right-click on a wall: choose which walls get the building wainscot."""
        from items import WallItem as _WI
        sel = [i for i in selected if isinstance(i, _WI)]
        if not sel:
            return
        menu.addSeparator()
        wm = menu.addMenu('&Wainscot')
        all_on = all(not w.wainscot_off for w in sel)
        a_here = wm.addAction(('Wainscot on this wall' if len(sel) == 1
                               else f'Wainscot on these {len(sel)} walls'))
        a_here.setCheckable(True)
        a_here.setChecked(all_on)
        a_here.triggered.connect(lambda _=False, on=not all_on: self._wain_set_selected(on))
        a_only = wm.addAction('Only the selected walls get wainscot')
        a_only.triggered.connect(self._wain_only_selected)
        wm.addSeparator()
        wm.addAction('Apply to all walls').triggered.connect(self._wain_all)
        wm.addAction('Clear from all walls').triggered.connect(self._wain_none)
        if not self._est_wain_on.isChecked():
            wm.addSeparator()
            hint = wm.addAction('(Turn on Wainscot in the Estimator to see it)')
            hint.setEnabled(False)

    def _est_sync_wain_scope(self):
        """Dock control state from the walls: All exterior walls / Selected walls only."""
        cb = getattr(self, '_est_wain_scope', None)
        if cb is None:
            return
        walls = self._wain_scene_walls()
        off = [w for w in walls if w.wainscot_off]
        cb.blockSignals(True)
        try:
            cb.setCurrentIndex(1 if off else 0)
            cb.setItemText(1, f'Selected walls only ({len(walls) - len(off)} of {len(walls)})'
                           if off else 'Selected walls only')
        finally:
            cb.blockSignals(False)

    def _est_on_wain_scope(self, _idx=None):
        mode = self._est_wain_scope.currentData()
        if mode == 'selected':
            if not self._wain_selected_walls():
                QMessageBox.information(
                    self, 'Wainscot walls',
                    'Select the walls that should get wainscot on the plan first '
                    '(Ctrl+click for several), then choose Selected walls only.')
                self._est_sync_wain_scope()
                return
            self._wain_only_selected()
        else:
            self._wain_all()

    def _est_wain_state(self) -> dict:
        import wainscot_catalog as wc
        mid = str(self._est_wain_mat.currentData() or wc.DEFAULT_MATERIAL)
        name = wc.color_name(mid, self._est_wain_color.currentData())
        return {
            'on': bool(self._est_wain_on.isChecked()),
            'height_ft': wc.clamp_height_ft(self._est_wain_ht.value()),
            'material': mid, 'color': name,
        }

    def _est_set_wain(self, on=False, height_ft=3.0, material=None, color=None):
        """Set the wainscot widgets without firing a recalculation."""
        import wainscot_catalog as wc
        if isinstance(on, str):
            on = on.strip().lower() in ('1', 'true', 'yes', 'on')
        mid = wc.material(material)['id'] if material else wc.DEFAULT_MATERIAL
        self._est_wain_on.blockSignals(True)
        self._est_wain_mat.blockSignals(True)
        try:
            self._est_wain_on.setChecked(bool(on))
            i = self._est_wain_mat.findData(mid)
            self._est_wain_mat.setCurrentIndex(max(0, i))
        finally:
            self._est_wain_on.blockSignals(False)
            self._est_wain_mat.blockSignals(False)
        self._est_wain_fill_colors(keep=color)
        self._est_wain_ht.blockSignals(True)
        self._est_wain_ht.setValue(wc.clamp_height_ft(height_ft))
        self._est_wain_ht.blockSignals(False)
        self._est_sync_wain_rows()

    def _est_optional_settings_kwargs(self) -> dict:
        """Pass qb-r7 pole-barn fields only when EstimatorSettings defines them."""
        extra = {
            'pb_band_size': self._est_pb_band_size_value(),
            'pb_hole_dia_in': self._est_pb_hole_dia_value(),
            'pb_bags_per_hole': self._est_pb_bags_value(),
            'pb_roof_color': self._est_pb_color_hex('roof'),
            'pb_wall_color': self._est_pb_color_hex('wall'),
            'pb_trim_color': self._est_pb_color_hex('trim'),
            'pb_wainscot': bool(self._est_pb_wainscot.isChecked())
                if hasattr(self, '_est_pb_wainscot') else False,
            'pb_wainscot_height_ft': float(self._est_pb_wainscot_ht.value())
                if hasattr(self, '_est_pb_wainscot_ht') else 3.0,
            'pb_wainscot_color': self._est_pb_color_hex('wainscot'),
            'pb_attached_or_heated': bool(self._est_pb_attached_heated.isChecked())
                if hasattr(self, '_est_pb_attached_heated') else False,
            'wainscot_on': self._est_wain_state()['on']
                if hasattr(self, '_est_wain_on') else False,
            'wainscot_height_ft': self._est_wain_state()['height_ft']
                if hasattr(self, '_est_wain_on') else 3.0,
            'wainscot_material': self._est_wain_state()['material']
                if hasattr(self, '_est_wain_on') else 'stone_veneer',
            'wainscot_color': self._est_wain_state()['color']
                if hasattr(self, '_est_wain_on') else '',
            'ground_snow_psf': float(self._est_ground_snow_value()),
            'deck_material': self._deck_opt('material'),
            'deck_comp_style': self._deck_opt('comp_style'),
            'deck_comp_color': self._deck_opt('comp_color'),
            'deck_cover': self._deck_opt('cover'),
            'deck_cover_roofing': self._deck_opt('cover_roofing'),
            'deck_cover_pitch': float(self._deck_opt('cover_pitch')),
            # TODO(qb-r15): passed only when EstimatorSettings defines the field.
            'prefer_2ply_beams': self._est_prefer_2ply_beams_value(),
        }
        fields = getattr(EstimatorSettings, '__dataclass_fields__', {}) or {}
        return {k: v for k, v in extra.items() if k in fields}

    @staticmethod
    def _finish_not_in_list(fin, pole_barn: bool) -> bool:
        """True when this wall finish still has a part the material list does
        not read. The house list reads thickness_in, metal cladding (with its
        color) and metal / stone wainscot; door styles are read on every
        path. A pole barn list reads none of the per-wall finish keys."""
        from metal_palette import WallFinish
        if fin == WallFinish():
            return False
        if pole_barn:
            return True
        if fin.cladding in ('stone', 'concrete', 'plain'):
            return True
        if fin.color and fin.cladding != 'metal':
            return True            # a color on a wall that is not metal panel
        if fin.wainscot not in ('none', 'metal', 'stone'):
            return True
        return False

    def _port_finish_notice(self) -> str:
        """Owner notice when the drawing uses wall finishes that the material
        list does not read yet. Empty for ordinary drawings."""
        from items import WallItem as _W
        report = getattr(self, '_estimator_report', None)
        pole_barn = getattr(report, 'list_style', '') == 'pole_barn'
        walls = doors = 0
        for it in self._canvas.scene().items():
            if isinstance(it, _W) and self._finish_not_in_list(it.finish, pole_barn):
                walls += 1
        if not (walls or doors):
            return ''
        bits = []
        if walls:
            bits.append(f'{walls} wall(s) with a finish')
        if doors:
            bits.append(f'{doors} door(s) with a style')
        return ('Some wall finishes / door styles are not yet in the material list '
                f'({", ".join(bits)}). Check those walls and doors by hand.')

    def _sync_port_notice(self) -> str:
        """Put the finishes/styles notice on the report so render_material_list
        includes it, without editing estimator.py. Returns the notice or ''."""
        report = getattr(self, '_estimator_report', None)
        msg = self._port_finish_notice() if report is not None else ''
        if report is None:
            return msg
        marker = 'Some wall finishes / door styles are not yet in the material list'
        report.warnings = [w for w in (report.warnings or []) if marker not in str(w)]
        if msg:
            report.warnings.append(msg)
        return msg

    def _est_warnings_text(self, missing_from: str | None = None) -> str:
        report = getattr(self, '_estimator_report', None)
        self._sync_port_notice()
        warns = list(getattr(report, 'warnings', []) or []) if report is not None else []
        if missing_from is not None:
            def norm(t):
                return _plain_hyphens(str(t)).replace('\u00d7', 'x')
            have = norm(missing_from)
            warns = [w for w in warns if norm(w) not in have]
        if not warns:
            return ''
        return 'Warnings\n' + '\n'.join(f'- {w}' for w in warns) + '\n'

    def _est_refresh_warnings(self) -> None:
        lab = getattr(self, '_est_warnings', None)
        if lab is None:
            return
        self._sync_port_notice()
        report = getattr(self, '_estimator_report', None)
        warns = list(getattr(report, 'warnings', []) or []) if report is not None else []
        if warns:
            lab.setText('\n'.join(str(w) for w in warns))
            lab.show()
        else:
            lab.clear()
            lab.hide()

    def _est_emit_load_warnings(self, warnings: list[str]) -> None:
        self._est_load_warnings = list(warnings)
        status = getattr(self, '_status', None)
        if not warnings:
            if status is not None:
                status.clearMessage()
            return
        line = ' '.join(warnings)
        _log.warning(line)
        if status is not None:
            status.showMessage(line)

    def _est_reset_type_defaults(self):
        """House defaults for project type and ceiling height.

        Official .acad files often have no estimator block, so a previous
        Start-a-pole-barn session must not keep Barn column height (144 in)
        when the user opens a house or finishes drawing.
        """
        was = getattr(self, '_est_loading', False)
        self._est_loading = True
        try:
            if hasattr(self, '_est_bldg_type'):
                self._est_bldg_type.blockSignals(True)
                _combo_set_text(self._est_bldg_type, 'House - Single Story')
                self._est_bldg_type.blockSignals(False)
                self._est_on_type_changed(self._est_bldg_type.currentText())
            if hasattr(self, '_est_ceil_ht'):
                self._est_ceil_ht.setValue(8.0)
        finally:
            self._est_loading = was

    def _est_reset_supply_defaults(self):
        'EstimatorSettings defaults: concrete auto, manufactured trusses, 115 mph Exp B, SP #2.'
        was = getattr(self, '_est_loading', False)
        self._est_loading = True
        try:
            self._est_set_concrete_supply('auto')
            self._est_set_truss_source('bought')
            self._est_set_wind_speed(WIND_SPEED_DEFAULT)
            self._est_set_wind_exposure(WIND_EXPOSURE_DEFAULT)
            self._est_set_ground_snow(GROUND_SNOW_DEFAULT)
            self._est_set_prefer_2ply_beams(False)
            self._est_set_lumber_species(LUMBER_SPECIES_DEFAULT)
            self._est_set_pb_band_size('')
            self._est_set_pb_hole_dia(0.0)
            self._est_set_pb_bags(0.0)
            self._est_set_wain()
            self._est_set_drywall_in(self._est_drywall_wall, 0.0)
            self._est_set_drywall_in(self._est_drywall_ceiling, 0.0)
            self._est_set_roof_framing(ROOF_FRAMING_NEW_DEFAULT)
            self._est_set_stick_roof_style(STICK_ROOF_STYLE_NEW_DEFAULT)
            # New roof: 1.5 ft, set explicitly so the new file saves it.
            self._est_set_rafter_overhang_ft(RAFTER_OVERHANG_DEFAULT_FT)
            self._est_overhang_in_file = True
            self._est_cathedral.setChecked(False)
        finally:
            self._est_loading = was
        self._est_emit_load_warnings([])

    def _est_write_settings_to_file(self, path: str) -> None:
        """Rewrite only the estimator block of an existing file (atomic).

        Save no longer calls this: the estimator block is filled by the save
        hook ``_est_fill_project`` and written with the drawing in one pass.
        """
        import json
        if not path:
            return
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return
            est = dict(data.get('estimator') or {})
            data['estimator'] = self._est_fill_block(est, keep_keys=set(est))
            project_io.atomic_write_json(path, data, keep_backup=False)
        except (OSError, json.JSONDecodeError, TypeError, ValueError,
                project_io.ProjectSaveError) as exc:
            _log.warning('estimator settings not written to %s: %s', path, exc)
            return

    def _est_fill_project(self, project: dict) -> None:
        """Save hook: rebuild the estimator block inside the project dict."""
        prev = project.get('estimator')
        base = ({k: v for k, v in prev.items() if k not in _EST_MANAGED_KEYS}
                if isinstance(prev, dict) else {})
        project['estimator'] = self._est_fill_block(base)

    def _est_fill_block(self, est: dict, keep_keys=()) -> dict:
        """Write the estimator widgets' values into ``est`` and return it."""
        est['concrete_supply'] = self._est_concrete_supply_value()
        est['truss_source'] = self._est_truss_source_value()
        est['wind_speed_mph'] = self._est_wind_speed_value()
        est['wind_exposure'] = self._est_wind_exposure_value()
        est['ground_snow_psf'] = self._est_ground_snow_value()
        est['prefer_2ply_beams'] = self._est_prefer_2ply_beams_value()
        est['lumber_species'] = self._est_lumber_species_value()
        est['roof_framing'] = (
            'truss' if self._est_roof_system.currentText().startswith('Truss')
            else 'stick')
        est['stick_roof_style'] = (
            'hip' if self._est_stick_style.currentText().startswith('Hip')
            else 'gable')
        # Old files with no overhang field stay field-free unless the
        # user moves the eave off the legacy 24 in.
        if ('rafter_overhang_ft' in est
                or getattr(self, '_est_overhang_in_file', True)
                or self._est_rafter_overhang.value() != RAFTER_OVERHANG_LEGACY_IN):
            est['rafter_overhang_ft'] = self._est_rafter_overhang.value() / 12.0
        # B4-13: old files with no roof field stay field-free (old default off)
        # unless the user ticks it; new projects and files that had it save it.
        # Option a (owner 12:53): written only when the box differs from the
        # type default (_est_type_roof_default) or the file already had it, so
        # an unchanged re-save adds no bytes and reopens the same.
        if EST_B2_ROOF_RULE_ON_OPEN:
            _rkey = _PROJECT_TYPE_KEY.get(
                self._est_bldg_type.currentText(), 'building') \
                if hasattr(self, '_est_bldg_type') else 'building'
            if (getattr(self, '_est_roof_in_file', False)
                    or self._est_chk_roof.isChecked() != _est_type_roof_default(_rkey)):
                est['include_roof'] = bool(self._est_chk_roof.isChecked())
        elif getattr(self, '_est_roof_in_file', False) or self._est_chk_roof.isChecked():
            est['include_roof'] = bool(self._est_chk_roof.isChecked())
        # OWNER5 (GC-17 P1-B0): Include: Siding is always saved, so a pole
        # barn's wall metal is on the list when the file reopens. Old files
        # with no key open as before.
        est['include_siding'] = bool(self._est_chk_siding.isChecked())
        # B4-6: same rule for the Materials foundation. Old files stay field-free
        # while the combo shows the old default; new projects save it.
        _fdn_txt = self._est_foundation.currentText()
        if (getattr(self, '_est_fdn_in_file', False)
                or _fdn_txt != _EST_FOUNDATION_LABELS[_EST_FOUNDATION_WHEN_MISSING]):
            est['foundation_label'] = _fdn_txt
        est['pb_band_size'] = self._est_pb_band_size_value()
        est['pb_hole_dia_in'] = self._est_pb_hole_dia_value()
        est['pb_bags_per_hole'] = self._est_pb_bags_value()
        wall_in = self._est_drywall_in_value(self._est_drywall_wall)
        ceil_in = self._est_drywall_in_value(self._est_drywall_ceiling)
        if wall_in:
            est['drywall_wall_in'] = wall_in
        else:
            est.pop('drywall_wall_in', None)
        if ceil_in:
            est['drywall_ceiling_in'] = ceil_in
        else:
            est.pop('drywall_ceiling_in', None)
        if hasattr(self, '_est_bldg_type'):
            est['building_type'] = _PROJECT_TYPE_KEY.get(
                self._est_bldg_type.currentText(), 'building')
            est['building_type_label'] = self._est_bldg_type.currentText()
        if hasattr(self, '_est_ceil_ht'):
            est['ceiling_ht_ft'] = self._est_ceil_ht.value()
        if hasattr(self, '_est_pb_col_ht'):
            est['pb_col_height_ft'] = self._est_pb_col_ht.value()
        # Per-building metal colors: write only on pole-barn projects so
        # house files stay free of the new keys until the type is a barn.
        bkey_w = _PROJECT_TYPE_KEY.get(
            self._est_bldg_type.currentText(), 'building') if hasattr(
                self, '_est_bldg_type') else 'building'
        # B3 GC 12:00: 'Attached or heated' only when on (barns only).
        if not (bkey_w == 'pole_barn'
                and getattr(self, '_est_pb_attached_heated', None) is not None
                and self._est_pb_attached_heated.isChecked()):
            est.pop('pb_attached_or_heated', None)
        if bkey_w == 'pole_barn' and hasattr(self, '_est_pb_roof_color'):
            est['pb_roof_color'] = self._est_pb_color_hex('roof')
            est['pb_wall_color'] = self._est_pb_color_hex('wall')
            est['pb_trim_color'] = self._est_pb_color_hex('trim')
            if hasattr(self, '_est_pb_wainscot'):
                est['pb_wainscot'] = bool(self._est_pb_wainscot.isChecked())
                est['pb_wainscot_height_ft'] = float(self._est_pb_wainscot_ht.value())
                est['pb_wainscot_color'] = self._est_pb_color_hex('wainscot')
            # Written only when on, so old bytes stay the same.
            if (hasattr(self, '_est_pb_attached_heated')
                    and self._est_pb_attached_heated.isChecked()):
                est['pb_attached_or_heated'] = True
        # Building wainscot: keys only when it is on and the project is
        # not a pole barn, so old and wainscot-free files stay byte-identical.
        for k in ('wainscot_on', 'wainscot_height_ft',
                  'wainscot_material', 'wainscot_color'):
            est.pop(k, None)
        if (bkey_w != 'pole_barn' and hasattr(self, '_est_wain_on')
                and self._est_wain_on.isChecked()):
            wst = self._est_wain_state()
            est['wainscot_on'] = True
            est['wainscot_height_ft'] = wst['height_ft']
            est['wainscot_material'] = wst['material']
            est['wainscot_color'] = wst['color']
        for k in ('deck_surface', 'deck_cover'):
            est.pop(k, None)
        if self._deck_opt('material') == 'composite':
            est['deck_surface'] = {'material': 'composite',
                                   'style': self._deck_opt('comp_style'),
                                   'color': self._deck_opt('comp_color')}
        if self._deck_opt('cover') != 'none':
            est['deck_cover'] = {'style': self._deck_opt('cover'),
                                 'roofing': self._deck_opt('cover_roofing'),
                                 'pitch': float(self._deck_opt('cover_pitch'))}
        # Owner t929u: 3D siding / trim colours. Written only when picked, so
        # old files (no key = follow the colour preset) stay byte-identical.
        for k in ('siding_color', 'trim_color'):
            est.pop(k, None)
            v = (getattr(self, '_house_colors', None) or {}).get(k)
            if _valid_hex(v):
                est[k] = v
        # Hillside walk: building picks (3D siding look, lower-level stone, walkout).
        for k in _PLAN_BLDG_DEFAULT:
            est.pop(k, None)
            v = self._plan_bldg_get(k)
            if v and k != 'siding_pick':
                est[k] = dict(v) if isinstance(v, dict) else v
        # Bug 3: the project's siding choice (Materials / 3D / Building), written
        # when it is not the default or the file already had it.
        cur = str(self._est_siding_type.currentData() or '')
        if cur in SIDING_BY_ID and (cur != 'vinyl_lap4' or self._plan_bldg_get('siding_pick')):
            est['siding_pick'] = cur
        # Pitch, floor system, crawl height, plates, joist size (CQ-02).
        # Defaults stay out of old files unless the file already had them.
        self._project_settings().to_estimator_block(
            est, keep_keys=set(keep_keys) | set(getattr(self, '_est_ps_in_file', ())))
        return est

    def _est_read_settings_from_file(self, path: str) -> None:
        import json
        self._house_colors = _read_house_colors(path)
        self._plan_bldg = _read_plan_bldg(path)
        supply, source = 'auto', 'bought'
        warnings: list[str] = []
        wind_mph, expo = WIND_SPEED_DEFAULT, WIND_EXPOSURE_DEFAULT
        species = LUMBER_SPECIES_DEFAULT
        snow = GROUND_SNOW_DEFAULT
        prefer_2ply = False
        band, hole, bags = '', 0.0, 0.0
        dw_wall, dw_ceil = 0.0, 0.0
        type_label = None
        ceil_ht = None
        pb_col_ht = None
        pb_roof_c = pb_wall_c = pb_trim_c = None
        pb_wain = pb_wain_h = pb_wain_c = None
        pb_ah = None
        wain_cfg = {}
        # Missing roof_framing (old files) maps to stick, the d7bd24f default.
        roof_framing = 'stick'
        # Missing stick_roof_style maps to gable (d7bd24f default path).
        stick_style = 'gable'
        overhang_ft = RAFTER_OVERHANG_LEGACY_FT
        overhang_in_file = False
        roof_inc = None          # B4-13: absent = old default (off), set by the caller
        siding_inc = None        # OWNER5: absent = as before (the type rule)
        old_pb_siding = False    # OWNER6: old pole barn file with no siding key
        fdn_label = None         # B4-6: absent = old default (Posts), set by the caller
        # Missing keys (old files) = the fresh-window widget defaults.
        proj_set, proj_present = ProjectSettings(), set()
        proj_frost_saved = False
        if path:
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                est = data.get('estimator') or {}
                if est.get('concrete_supply') in ('auto', 'ready_mix', 'bags'):
                    supply = est['concrete_supply']
                if est.get('truss_source') in ('bought', 'site_built'):
                    source = est['truss_source']
                if 'wind_speed_mph' in est:
                    wind_mph, warn = parse_wind_speed(est.get('wind_speed_mph'))
                    if warn:
                        warnings.append(warn)
                if 'wind_exposure' in est:
                    expo, warn = parse_wind_exposure(est.get('wind_exposure'))
                    if warn:
                        warnings.append(warn)
                if 'ground_snow_psf' in est:
                    snow, warn = parse_ground_snow(est.get('ground_snow_psf'))
                    if warn:
                        warnings.append(warn)
                if 'prefer_2ply_beams' in est:
                    prefer_2ply = _as_pref_2ply(est.get('prefer_2ply_beams'))
                if 'lumber_species' in est:
                    species, warn = parse_lumber_species(est.get('lumber_species'))
                    if warn:
                        warnings.append(warn)
                if 'pb_band_size' in est:
                    band, warn = parse_pb_band_size(
                        est.get('pb_band_size'),
                        allowed=self._est_allowed_pb_band_sizes(),
                    )
                    if warn:
                        warnings.append(warn)
                if 'pb_hole_dia_in' in est:
                    hole, warn = parse_pb_hole_dia(
                        est.get('pb_hole_dia_in'),
                        lo=self._est_pb_hole_dia.minimum(),
                        hi=self._est_pb_hole_dia.maximum(),
                    )
                    if warn:
                        warnings.append(warn)
                if 'pb_bags_per_hole' in est:
                    bags, warn = parse_pb_bags_per_hole(
                        est.get('pb_bags_per_hole'),
                        lo=self._est_pb_bags.minimum(),
                        hi=self._est_pb_bags.maximum(),
                    )
                    if warn:
                        warnings.append(warn)
                if 'drywall_wall_in' in est:
                    dw_wall, warn = parse_drywall_in(est.get('drywall_wall_in'))
                    if warn:
                        warnings.append(warn)
                if 'drywall_ceiling_in' in est:
                    dw_ceil, warn = parse_drywall_in(est.get('drywall_ceiling_in'))
                    if warn:
                        warnings.append(warn)
                if est.get('building_type_label'):
                    type_label = est.get('building_type_label')
                elif est.get('building_type'):
                    type_label = next(
                        (lab for lab, key in _PROJECT_TYPE_KEY.items()
                         if key == est.get('building_type')),
                        None)
                if 'ceiling_ht_ft' in est:
                    try:
                        ceil_ht = float(est.get('ceiling_ht_ft'))
                    except (TypeError, ValueError):
                        ceil_ht = None
                if 'pb_col_height_ft' in est:
                    try:
                        pb_col_ht = float(est.get('pb_col_height_ft'))
                    except (TypeError, ValueError):
                        pb_col_ht = None
                if 'pb_roof_color' in est:
                    pb_roof_c = est.get('pb_roof_color')
                if 'pb_wall_color' in est:
                    pb_wall_c = est.get('pb_wall_color')
                if 'pb_trim_color' in est:
                    pb_trim_c = est.get('pb_trim_color')
                if 'pb_wainscot' in est:
                    pb_wain = est.get('pb_wainscot')
                # Missing key (old files) = off.
                pb_ah = est.get('pb_attached_or_heated', False)
                if 'pb_wainscot_height_ft' in est:
                    pb_wain_h = est.get('pb_wainscot_height_ft')
                if 'pb_wainscot_color' in est:
                    pb_wain_c = est.get('pb_wainscot_color')
                if est.get('wainscot_on'):
                    wain_cfg = {
                        'on': True,
                        'height_ft': est.get('wainscot_height_ft', 3.0),
                        'material': est.get('wainscot_material'),
                        'color': est.get('wainscot_color'),
                    }
                roof_framing = roof_framing_from_acad(data)
                stick_style = stick_roof_style_from_acad(data)
                overhang_ft = rafter_overhang_from_acad(data)
                overhang_in_file = 'rafter_overhang_ft' in est
                if 'include_roof' in est:
                    roof_inc = bool(est.get('include_roof'))
                if 'include_siding' in est:
                    siding_inc = bool(est.get('include_siding'))
                elif str(est.get('building_type') or '').lower() == 'pole_barn':
                    # OWNER6 (GC item 5): a barn saved before the key existed
                    # lists its wall metal (its siding), as a new barn does;
                    # it must never re-save as include_siding false.
                    old_pb_siding = True
                if isinstance(est.get('foundation_label'), str):
                    fdn_label = est.get('foundation_label')
                proj_set, proj_present, ps_warn = ProjectSettings.from_estimator_block(est)
                proj_frost_saved = frost_depth_saved(est)
                warnings.extend(ps_warn)
            except (OSError, json.JSONDecodeError, TypeError, AttributeError) as exc:
                _log.warning('estimator settings not read from %s: %s', path, exc)
        was = getattr(self, '_est_loading', False)
        self._est_loading = True
        try:
            self._est_set_concrete_supply(supply)
            self._est_set_truss_source(source)
            self._est_set_wind_speed(wind_mph)
            self._est_set_wind_exposure(expo)
            self._est_set_ground_snow(snow)
            self._est_set_prefer_2ply_beams(prefer_2ply)
            self._est_set_lumber_species(species)
            self._est_set_pb_band_size(band)
            self._est_set_pb_hole_dia(hole)
            self._est_set_pb_bags(bags)
            if type_label and hasattr(self, '_est_bldg_type'):
                self._est_bldg_type.blockSignals(True)
                _combo_set_text(self._est_bldg_type, type_label)
                self._est_bldg_type.blockSignals(False)
                self._est_on_type_changed(self._est_bldg_type.currentText())
            if ceil_ht is not None and hasattr(self, '_est_ceil_ht'):
                self._est_ceil_ht.setValue(ceil_ht)
            if pb_col_ht is not None and hasattr(self, '_est_pb_col_ht'):
                self._est_pb_col_ht.setValue(pb_col_ht)
            # Missing color keys leave the combo defaults (old files unchanged).
            if pb_roof_c is not None:
                self._est_set_pb_color('roof', pb_roof_c)
            if pb_wall_c is not None:
                self._est_set_pb_color('wall', pb_wall_c)
            if pb_trim_c is not None:
                self._est_set_pb_color('trim', pb_trim_c)
            # Missing wainscot keys leave the option off (old files unchanged).
            if pb_wain is not None:
                self._est_set_pb_wainscot(pb_wain)
            # Missing key or no file = off (a detached, unheated barn).
            self._est_set_pb_attached_heated(False if pb_ah is None else pb_ah)
            if pb_wain_h is not None:
                self._est_set_pb_wainscot_ht(pb_wain_h)
            if pb_wain_c is not None:
                self._est_set_pb_color('wainscot', pb_wain_c)
            self._est_sync_pb_wainscot_rows()
            # No wainscot keys (old files): the building wainscot is off.
            self._est_set_wain(**({'on': wain_cfg['on'],
                                   'height_ft': wain_cfg['height_ft'],
                                   'material': wain_cfg['material'],
                                   'color': wain_cfg['color']} if wain_cfg else {}))
            self._est_set_drywall_in(self._est_drywall_wall, dw_wall)
            self._est_set_drywall_in(self._est_drywall_ceiling, dw_ceil)
            self._est_set_roof_framing(roof_framing)
            self._est_set_stick_roof_style(stick_style)
            self._est_set_rafter_overhang_ft(overhang_ft)
            self._est_overhang_in_file = overhang_in_file
            if roof_inc is not None:
                self._est_chk_roof.setChecked(roof_inc)      # a saved value wins
            self._est_roof_in_file = roof_inc is not None
            if siding_inc is not None:                         # a saved value wins
                if siding_inc:
                    self._est_chk_siding.setEnabled(True)
                self._est_chk_siding.setChecked(siding_inc)
            elif old_pb_siding:
                self._est_chk_siding.setEnabled(True)
                self._est_chk_siding.setChecked(True)
            if fdn_label is not None and self._est_foundation.findText(fdn_label) >= 0:
                self._est_foundation.blockSignals(True)       # keep the file's 3D key
                self._est_foundation.setCurrentText(fdn_label)
                self._est_foundation.blockSignals(False)
            self._est_fdn_in_file = fdn_label is not None
            self._est_apply_project_settings(proj_set)
            self._est_ps_in_file = set(proj_present)
            sp = self._plan_bldg_get('siding_pick')       # hillside walk bug 3
            if sp in SIDING_BY_ID:
                self._est_pick_data(self._est_siding_type, sp)
            self._est_frost_saved = proj_frost_saved  # B3 GC 14:27
        finally:
            self._est_loading = was
        self._est_emit_load_warnings(warnings)

    def _est_open_old_roof_defaults(self):
        """Ruling (b) open path (EST_B2_ROOF_RULE_ON_OPEN False).

        B4-13: a file without the saved roof field keeps the old default (off)
        so old takeoffs stay identical; a saved value (include_roof) is
        applied next and always wins. B2's Roofing and roof-extras boxes also
        take their old-file default (off, as in 0671be9). Garage/shed files
        still get their roof boxes from the type rule, as in base.
        """
        self._est_chk_roof.setChecked(EST_ROOF_DEFAULT_OLD_FILE)
        self._est_chk_roofing.setChecked(EST_ROOFING_DEFAULT_OLD_FILE)
        self._est_chk_roof_extras.setChecked(EST_ROOFING_DEFAULT_OLD_FILE)

    def _est_install_settings_io(self):
        'Persist concrete, truss, and design-wind settings in the .acad file.'
        canvas = self._canvas
        if getattr(canvas, '_int4_est_io', False):
            return
        orig_save = canvas.save_project
        orig_open = canvas.open_project
        orig_new = canvas.new_project

        # The estimator block is written in the same atomic write as the
        # drawing (one file write per save; CQ-04).
        canvas.add_save_hook(self._est_fill_project)

        def save_project(force_dialog=False):
            ok = orig_save(force_dialog=force_dialog)
            if ok:
                self._est_settings_dirty = False
                self._sync_title()
            return ok

        def open_project(path=None, *, as_template=False):
            ok = orig_open(path, as_template=as_template)
            if ok:
                # Drop leftover pole-barn / type settings from the previous
                # drawing, then apply any estimator block saved in this file.
                self._est_reset_type_defaults()
                if not EST_B2_ROOF_RULE_ON_OPEN:
                    self._est_open_old_roof_defaults()
                # Option a (owner 12:53): the reset above ran the House type
                # rule; the file's saved type (read next) re-runs it, and a
                # saved include_roof still wins.
                # B4-6: same for the foundation (old default Posts; no signal,
                # so the file's saved 3D foundation key is kept).
                _old = _EST_FOUNDATION_LABELS[_EST_FOUNDATION_WHEN_MISSING]
                if self._est_foundation.findText(_old) >= 0:
                    self._est_foundation.blockSignals(True)
                    self._est_foundation.setCurrentText(_old)
                    self._est_foundation.blockSignals(False)
                self._est_settings_dirty = False
                _read_p = path if as_template else canvas.project_path; self._est_read_settings_from_file(_read_p)
                self._deck_opts_read(_read_p)
                self._est_refresh_preset_blurb()
                self._schedule_stealth_reprime()
                self._sync_title()
                self._after_plan_loaded(opened=True)
            return ok

        def new_project(*args, **kwargs):
            result = orig_new(*args, **kwargs)
            self._est_ps_in_file = set()
            self._est_reset_section_rows()
            self._est_reset_type_defaults()
            # cq-fix-integ: a NEW project gets B2's house roof boxes (the load
            # path no longer applies them; see _est_apply_type_layout).
            self._est_apply_type_roof_rule(
                _PROJECT_TYPE_KEY.get(self._est_bldg_type.currentText(), 'building'))
            # B4-13: NEW projects (File > New, Start a house) list roof framing.
            self._est_chk_roof.setChecked(EST_ROOF_DEFAULT_NEW_PROJECT)
            # Option a: the field is saved only when it differs from the type
            # default; (b) saved it on every new file.
            self._est_roof_in_file = not EST_B2_ROOF_RULE_ON_OPEN
            # B4-6 (owner 10:25): new houses start on a block crawl (Footer &
            # CMU, R403.1 perimeter) at the 30 in crawl default.
            _new = _EST_FOUNDATION_LABELS[_HOUSE_DEFAULT_FOUNDATION]
            if self._est_foundation.findText(_new) >= 0:
                self._est_foundation.blockSignals(True)
                self._est_foundation.setCurrentText(_new)
                self._est_foundation.blockSignals(False)
            if hasattr(self, '_est_crawl_ht'):
                self._est_crawl_ht.setValue(30.0)
            self._est_fdn_in_file = True
            if hasattr(self, '_canvas'):
                self._canvas._project_foundation = None
            self._deck_opts = dict(_DECK_OPTS_DEFAULT)
            # Walk #43 bug 4: File > New must reset building properties so the
            # previous plan's roof style/material, siding, stone accent, walkout
            # and glass gable do not carry over into a new blank plan.
            _was_ld = getattr(self, '_est_loading', False)
            self._est_loading = True
            try:
                self._plan_bldg = dict(_PLAN_BLDG_DEFAULT)
                if hasattr(self, '_est_siding_type'):
                    self._est_pick_data(self._est_siding_type, 'vinyl_lap4')
                if hasattr(self, '_est_roof_material'):
                    self._est_roof_material.blockSignals(True)
                    self._est_roof_material.setCurrentText('Shingles')
                    self._est_roof_material.blockSignals(False)
            finally:
                self._est_loading = _was_ld
            self._est_settings_dirty = False
            self._est_reset_supply_defaults()
            self._est_refresh_preset_blurb()
            self._schedule_stealth_reprime()
            self._sync_title()
            self._after_plan_loaded(opened=False)
            return result

        canvas.save_project = save_project
        canvas.open_project = open_project
        canvas.new_project = new_project
        canvas._int4_est_io = True

    def _after_plan_loaded(self, opened: bool) -> None:
        """Cape Cod walk bugs 13 / 14: Open and New start on All floors (the floor left
        picked from the last drawing, e.g. Basement, used to come up); the floors the file
        has are in the floor switcher; in All floors each floor's room names sit in their
        own band so stacked rooms do not print over each other (items.RoomItem); and the
        properties panel shows the Building properties of the plan just loaded (it kept
        the last file's state, hidden, until something was picked and dropped)."""
        try:
            if hasattr(self, '_cmb_plan_floor'):
                if opened:
                    from items import parse_story
                    stories = {parse_story(getattr(it, 'story', 1), 1)
                               for it in self._canvas.scene().items()
                               if hasattr(it, 'story') and hasattr(it, 'to_dict')}
                    for st in sorted(stories):
                        self._ensure_tb_floor(st)
                if self._cmb_plan_floor.currentIndex() != 0:
                    self._cmb_plan_floor.setCurrentIndex(0)
                else:
                    self._sync_draw_elev_to_floor(None)
            self._on_selection_changed(self._canvas.scene().selectedItems())
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._after_plan_loaded')

    def _est_set_roof_framing(self, framing: str) -> None:
        """Set the Roof system combo from a stick/truss value."""
        key = normalize_roof_framing(framing)
        label = 'Trusses' if key == 'truss' else 'Stick built'
        self._est_roof_system.setCurrentText(label)
        self._est_on_roof_system_changed(self._est_roof_system.currentText())

    def _est_set_stick_roof_style(self, style: str) -> None:
        """Set the stick Gable/Hip combo. Does not touch truss type."""
        key = normalize_stick_roof_style(style)
        self._est_stick_style.setCurrentText('Hip' if key == 'hip' else 'Gable')
        if hasattr(self, '_canvas'):
            self._sync_scene_roof_style()

    def _est_sync_overhang_preset(self) -> None:
        """Point the 1/2/3 ft combo at the spinbox, or Custom."""
        combo = getattr(self, '_est_overhang_preset', None)
        spin = getattr(self, '_est_rafter_overhang', None)
        if combo is None or spin is None:
            return
        inches = int(spin.value())
        label = {12: '1 ft', 24: '2 ft', 36: '3 ft'}.get(inches, 'Custom')
        was = combo.blockSignals(True)
        combo.setCurrentText(label)
        combo.blockSignals(was)

    def _est_set_rafter_overhang_ft(self, feet) -> None:
        """Load a saved or preset overhang, including values that are not 1/2/3 ft."""
        try:
            inches = int(round(float(feet) * 12.0))
        except (TypeError, ValueError):
            return
        self._est_rafter_overhang.setValue(max(12, min(96, inches)))
        self._est_sync_overhang_preset()

    def _est_on_overhang_preset(self, text: str) -> None:
        if getattr(self, '_est_loading', False):
            return
        key = (text or '').strip().lower()
        inches = {'1 ft': 12, '2 ft': 24, '3 ft': 36}.get(key)
        if inches is not None:
            self._est_rafter_overhang.setValue(inches)

    def _est_pick_data(self, combo, data):
        idx = combo.findData(data)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    def _est_set_surface(self, kind):
        if kind == 'plywood':
            for label in ('Advantech 4×8 T&G', 'Plywood / OSB'):
                if self._est_deck_type.findText(label) >= 0:
                    self._est_deck_type.setCurrentText(label)
                    return
        else:
            if self._est_deck_type.findText('Deck boards') >= 0:
                self._est_deck_type.setCurrentText('Deck boards')

    def _est_set_siding_family(self, fam):
        fallback = {
            'hardie': 'hardie_lap', 'wood': 'wood_lap', 'masonry': 'brick',
            'brick': 'brick', 'stone': 'stone', 'stucco': 'stucco',
        }.get(str(fam), 'vinyl_lap4')
        self._est_pick_data(self._est_siding_type, fallback)

    def _est_set_ceiling_r(self, r_value):
        text = self._est_ceiling_insul.currentText().lower()
        if 'cellulose' in text:
            label = 'Blow-in cellulose (R-30)'
        elif 'fiberglass' in text:
            label = 'Blow-in fiberglass (R-30)'
        else:
            label = f'Batt R-{int(r_value)}'
        if self._est_ceiling_insul.findText(label) < 0:
            label = f'Batt R-{int(r_value)}'
        if self._est_ceiling_insul.findText(label) >= 0:
            self._est_ceiling_insul.setCurrentText(label)

    def _est_set_attic(self, method):
        method = str(method or 'batt')
        if method in ('blow_cellulose', 'cellulose'):
            label = 'Blow-in cellulose (R-30)'
        elif method in ('blow_fiberglass', 'fiberglass'):
            label = 'Blow-in fiberglass (R-30)'
        else:
            import re
            match = re.search(r'R-(\d+)', self._est_ceiling_insul.currentText())
            r_value = int(match.group(1)) if match else 38
            label = f'Batt R-{r_value}'
        if self._est_ceiling_insul.findText(label) >= 0:
            self._est_ceiling_insul.setCurrentText(label)

    def _est_floor_system_value(self) -> str:
        key = _PROJECT_TYPE_KEY.get(self._est_bldg_type.currentText(), 'building')
        return self._project_settings().floor_system_for(key in _ENCLOSED_KEYS)

    def _project_settings(self) -> ProjectSettings:
        """The project's building settings (pitch, floor, crawl, plates, joist).

        The estimator and the 3D model both read this object; the Materials
        widgets are its editor and the .acad estimator block its storage."""
        try:
            pitch = int(self._est_pitch.currentText().split('/')[0])
        except (TypeError, ValueError):
            pitch = ProjectSettings.roof_pitch
        return ProjectSettings(
            roof_pitch=pitch,
            floor_system=str(self._est_floor_system.currentData() or ''),
            crawl_space_ht_in=float(self._est_crawl_ht.value()),
            plate_count={'Single (1)': 1, 'Double (2)': 2}.get(
                self._est_plates.currentText(), 2),
            joist_size=self._est_joist_sz.currentText(),
            # No Materials widget yet (B1/B6): kept from the file. B3 10:29.
            frost_depth_in=float(getattr(self, '_est_frost_depth_in',
                                         ProjectSettings.frost_depth_in)),
        )

    def _est_apply_project_settings(self, ps: ProjectSettings) -> None:
        """Put a ProjectSettings into the Materials widgets (file open)."""
        if self._est_pitch.findText(ps.pitch_text) >= 0:
            self._est_pitch.setCurrentText(ps.pitch_text)
        self._est_pick_data(self._est_floor_system, ps.floor_system)
        self._est_crawl_ht.setValue(float(ps.crawl_space_ht_in))
        self._est_plates.setCurrentText(ps.plates_text)
        if self._est_joist_sz.findText(ps.joist_size) >= 0:
            self._est_joist_sz.setCurrentText(ps.joist_size)
        self._est_frost_depth_in = float(ps.frost_depth_in)  # B3 10:29

    def _est_decking_value(self) -> str:
        data = self._est_deck_type.currentData()
        if data in ('plywood', 'deck_board'):
            return data
        text = self._est_deck_type.currentText()
        if 'Advantech' in text or 'Plywood' in text:
            return 'plywood'
        return 'deck_board'

    def _est_siding_fields(self):
        data = self._est_siding_type.currentData()
        choice = SIDING_BY_ID.get(data) if data else None
        if not choice:
            return 'vinyl', ''
        fam = choice['family']
        if choice['id'] == 'stone':
            fam = 'stone'
        elif choice['id'] == 'stucco':
            fam = 'stucco'
        return fam, choice['id']

    def _est_insul_fields(self):
        import re
        text = self._est_ceiling_insul.currentText()
        match = re.search(r'R-(\d+)', text)
        r_value = int(match.group(1)) if match else 38
        low = text.lower()
        if 'cellulose' in low:
            method = 'blow_cellulose'
        elif 'fiberglass' in low:
            method = 'blow_fiberglass'
        else:
            method = 'batt'
        wall = 'R-15' if '15' in self._est_wall_insul.currentText() else 'R-13'
        return r_value, method, wall

    def _est_viewer_siding(self) -> str:
        data = self._est_siding_type.currentData()
        ov = self._plan_bldg_get('siding_3d')
        # Hillside walk bug 3: a 3D-only look (Dutch lap, shake...) picked over this
        # estimator siding is kept until the estimator siding itself changes.
        if isinstance(ov, dict) and ov.get('over') == str(data or ''):
            from viewer3d import SIDING_BY_ID as _VSID
            if ov.get('viewer') in _VSID:
                return ov['viewer']
        choice = SIDING_BY_ID.get(data) if data else None
        return choice['viewer'] if choice else 'lap4'

    # ── Building picks (hillside walk 2026-12-16) ─────────────────────────────

    def _plan_bldg_get(self, key):
        return (getattr(self, '_plan_bldg', None) or {}).get(key)

    def _plan_bldg_set(self, key, value):
        cur = dict(getattr(self, '_plan_bldg', None) or _PLAN_BLDG_DEFAULT)
        if cur.get(key) == value:
            return False
        cur[key] = value
        self._plan_bldg = cur
        self._est_settings_dirty = True      # saved with the .acad: Save prompt
        try:
            self._sync_title()
        except RuntimeError:
            pass
        if key == 'roof_style_3d':
            self._warn_dormers_on_flat_roof()    # Colonial walk bug 7
        return True

    def _siding_from_3d(self, sid):
        """Hillside walk bug 3: a siding look picked in 3D (or in the Building
        properties) is the project's siding. An estimator siding with that look is
        selected (the takeoff follows); a 3D-only look is kept over the current
        estimator siding. Both are saved with the plan."""
        from viewer3d import SIDING_BY_ID as _VSID
        if sid not in _VSID:
            return False
        if sid == self._est_viewer_siding():
            return False
        cur = str(self._est_siding_type.currentData() or '')
        match = [c['id'] for c in SIDING_CHOICES if c.get('viewer') == sid]
        # Cape Cod walk bug 8: the look's own material first (Cedar shake is wood
        # shingles; vinyl shake stays a pick in Materials and is kept if chosen there).
        pref = _VIEWER_SIDING_PREF.get(sid)
        if pref in match:
            match = [pref] + [m for m in match if m != pref]
        if match:
            if cur not in match:
                self._est_pick_data(self._est_siding_type, match[0])
            self._plan_bldg_set('siding_3d', None)
            self._est_settings_dirty = True
            self._sync_title()
        else:
            self._plan_bldg_set('siding_3d', {'viewer': sid, 'over': cur})
        self._fill_prop_bldg()
        return True

    def _plan_stone_accent(self) -> str:
        import wainscot_catalog as wc
        wst = self._est_wain_state() if hasattr(self, '_est_wain_on') else {'on': False}
        mat_id = str(wc.material(wst.get('material'))['id']) if wst.get('on') else ''
        stone_wain = bool(wst.get('on')) and 'stone' in mat_id
        metal_wain = bool(wst.get('on')) and mat_id == 'metal_panel'
        lower = self._plan_bldg_get('stone_accent') == 'lower'
        if stone_wain and lower:
            return 'both'
        if metal_wain and not lower:
            return 'metal_wainscot'
        return 'lower' if lower else ('wainscot' if stone_wain else 'none')

    def _set_plan_stone_accent(self, key):
        """Want 3: wainscot / stone accent. Wainscot = stone veneer or metal panel
        (takeoff + 3D); lower level = stone on exposed basement walls (3D)."""
        key = str(key or 'none')
        if key not in {k for k, _l in STONE_ACCENTS}:
            return
        self._plan_bldg_set('stone_accent', 'lower' if key in ('lower', 'both') else None)
        if hasattr(self, '_est_wain_on'):
            wst = self._est_wain_state()
            if key in ('wainscot', 'both'):
                if not (wst['on'] and 'stone' in str(wst['material'])):
                    self._est_set_wain(True, wst['height_ft'] or 3.0, 'stone_veneer')
                    self._est_mark_settings_dirty()
                    self._est_on_materials_changed()
            elif key == 'metal_wainscot':
                if not (wst['on'] and str(wst['material']) == 'metal_panel'):
                    self._est_set_wain(True, wst['height_ft'] or 3.0, 'metal_panel', 'Charcoal Gray')
                    self._est_mark_settings_dirty()
                    self._est_on_materials_changed()
            elif wst['on'] and ('stone' in str(wst['material']) or str(wst['material']) == 'metal_panel'):
                self._est_set_wain(False, wst['height_ft'], wst['material'], wst['color'])
                self._est_mark_settings_dirty()
                self._est_on_materials_changed()
        self._fill_prop_bldg()
        self._sync_open_3d(reset=False)

    def _plan_roof_material(self) -> str:
        from viewer3d import ROOF_MATERIAL_IDS as _RMIDS, DEFAULT_ROOF_MATERIAL as _DRM
        rm = self._plan_bldg_get('roof_material')
        if rm in _RMIDS:
            return rm
        return _DRM

    def _set_plan_roof_material(self, key, rebuild_3d=True):
        from viewer3d import ROOF_MATERIAL_IDS as _RMIDS, DEFAULT_ROOF_MATERIAL as _DRM
        key = str(key or _DRM)
        if key not in _RMIDS:
            return
        self._plan_bldg_set('roof_material', None if key == _DRM else key)
        self._fill_prop_bldg()
        dlg = getattr(self, '_viewer3d_dialog', None)
        if dlg is not None and hasattr(dlg, 'set_roof_material'):
            try:
                dlg.set_roof_material(key)
            except RuntimeError:
                pass
        if rebuild_3d:
            self._sync_open_3d(reset=False)
        try:
            self._est_refresh_job_blurb()
        except (RuntimeError, AttributeError):
            pass

    def _roof_material_picked_in_3d(self, key):
        if getattr(self, '_3d_rebuilding', False):
            return
        self._set_plan_roof_material(key, rebuild_3d=False)

    def _plan_roof_style(self) -> str:
        rs = self._plan_bldg_get('roof_style_3d')
        if rs in _BLDG_ROOF_PICK_KEYS:
            return rs
        return 'hip' if self._est_stick_style.currentText().startswith('Hip') else 'gable'

    def _takeoff_gable_hip(self, key) -> bool:
        """Gable / Hip into the Materials roof: the stick style, and on a truss roof
        the truss type (Hip, or back to the common Fink from Hip)."""
        changed = False
        want = 'Hip' if key == 'hip' else 'Gable'
        if self._est_stick_style.currentText() != want:
            self._est_set_stick_roof_style(key)
            changed = True
        sysc = getattr(self, '_est_roof_system', None)
        tt = getattr(self, '_est_truss_type', None)
        if sysc is not None and tt is not None and sysc.currentText().startswith('Truss'):
            cur = tt.currentText()
            if key == 'hip' and cur != 'Hip':
                tt.setCurrentText('Hip')
                changed = True
            elif key == 'gable' and cur == 'Hip':
                tt.setCurrentText('Fink (common)')
                changed = True
        return changed

    def _set_plan_roof_style(self, key, rebuild_3d=True):
        """Hillside walk bug 5: one roof style for the building, saved with the plan.
        Gable / Hip also set the takeoff's roof style; Shed / Flat / Gambrel / Mansard
        are 3D roof shapes (drawn Roof pieces keep their own Gable / Hip)."""
        key = str(key or '').lower()
        if key not in {k for k, _l in ROOF_STYLE_CHOICES}:
            return False
        if key in ('gable', 'hip'):
            # Cape Cod walk bug 10: Hip is remembered as the building's pick so drawn
            # roof pieces build hipped in 3D; Gable clears it.
            self._plan_bldg_set('roof_style_3d', 'hip' if key == 'hip' else None)
            if self._takeoff_gable_hip(key):
                self._est_mark_settings_dirty()
                self._est_on_materials_changed()
        else:
            self._plan_bldg_set('roof_style_3d', key)
        self._fill_prop_bldg()
        if rebuild_3d:
            self._sync_open_3d(reset=False)
        return True

    def _set_plan_walkout(self, key):
        from viewer3d import WALKOUT_CHOICES
        key = str(key or 'auto')
        if key not in {k for k, _l in WALKOUT_CHOICES}:
            return
        self._plan_bldg_set('walkout', None if key == 'auto' else key)
        self._sync_open_3d(reset=False)

    def _set_plan_glass_gable(self, key):
        """A-frame walk bug 8: glass gable end (window wall) on none / front / both gables."""
        key = str(key or 'none')
        if key not in ('none', 'front', 'both'):
            return
        self._plan_bldg_set('glass_gable', None if key == 'none' else key)
        self._fill_prop_bldg()
        self._sync_open_3d(reset=False)

    def _sync_scene_roof_style(self):
        """Cape Cod walk bug 10: drawn roof pieces that follow the building show its
        style on the plan (hip lines, shed high wall ...)."""
        try:
            sc = self._canvas.scene()
            # drawn pieces follow only a picked building style (as in 3D)
            st = self._plan_bldg_get('roof_style_3d') or 'gable'
            if getattr(sc, '_denncad_roof_style', None) != st:
                sc._denncad_roof_style = st
                sc.update()
        except Exception:
            _crash_log.note_swallowed('mainwindow._sync_scene_roof_style')

    def _fill_prop_bldg(self):
        self._sync_scene_roof_style()
        fr = getattr(self, '_prop_bldg_frame', None)
        if fr is None:
            return
        for cmb, val in ((self._prop_bldg_siding, self._est_viewer_siding()),
                         (self._prop_bldg_roof, self._plan_roof_style()),
                         (self._prop_bldg_roof_mat, self._plan_roof_material()),
                         (self._prop_bldg_stone, self._plan_stone_accent()),
                         (self._prop_bldg_walkout, self._plan_bldg_get('walkout') or 'auto'),
                         (self._prop_bldg_glass, self._plan_bldg_get('glass_gable') or 'none')):
            j = cmb.findData(val)
            if j >= 0 and j != cmb.currentIndex():
                cmb.blockSignals(True)
                cmb.setCurrentIndex(j)
                cmb.blockSignals(False)

    def _build_est_settings(self) -> 'EstimatorSettings':
        """Build an EstimatorSettings from current dock values."""
        stock_map   = {
            '8,10,12,16 ft':          [8, 10, 12, 16],
            '8,10,12,14,16 ft':       [8, 10, 12, 14, 16],
            '8,10,12,14,16,18,20 ft': [8, 10, 12, 14, 16, 18, 20],
        }
        stud_sp_map = {'16" o.c.': 16, '24" o.c.': 24}
        pitch_map   = {'3/12': 3, '4/12': 4, '5/12': 5,
                       '6/12': 6, '8/12': 8, '12/12': 12}
        plates_map  = {'Single (1)': 1, 'Double (2)': 2}
        fdn_map     = {
            'Posts (4x4)':          ('posts', '4x4'),
            'Posts (6x6)':          ('posts', '6x6'),
            'Footer & CMU Block':   ('footer_block', '4x4'),
            'Concrete Pad (Slab)':  ('slab', '4x4'),
            'Poured Concrete Wall': ('concrete_wall', '4x4'),
        }
        pb_cladding_map = {
            'Metal panels': 'metal', 'Board & batten': 'board_batten',
            'LP SmartSide': 'lp_smartside', 'Shingles': 'shingles',
        }
        pb_skirt_map = {
            'Pressure-treated skirt board': 'pt_skirt',
            'Concrete grade beam': 'grade_beam', 'None': 'none',
        }
        pb_floor_map = {
            'Full concrete floor': 'concrete', 'Gravel floor': 'gravel', 'None': 'none',
        }
        btype_raw = self._est_bldg_type.currentText()
        btype_key = _PROJECT_TYPE_KEY.get(btype_raw, 'building')
        num_stories = 2 if btype_raw in _TWO_STORY_LABELS else 1
        pb_truss_map = {'4 ft': 4.0, '8 ft': 8.0, '10 ft': 10.0, '12 ft': 12.0}
        pb_girt_map  = {'24" o.c.': 24.0, '36" o.c.': 36.0, '48" o.c.': 48.0, '60" o.c.': 60.0}
        pb_purlin_map = {'24" o.c.': 24.0, '36" o.c.': 36.0}
        d_specs, w_specs = self._est_get_openings()
        ps = self._project_settings()
        settings = EstimatorSettings(
            post_spacing_x_ft  = self._est_post_sx.value(),
            post_spacing_y_ft  = self._est_post_sy.value(),
            post_height_ft     = self._est_post_ht.value(),
            joist_size         = ps.joist_size,
            floor_system       = self._est_floor_system_value(),
            decking_type       = self._est_decking_value(),
            deck_board_width   = self._est_brd_width.value(),
            waste_pct          = self._est_waste.value(),
            surface_mode       = _SURFACE_MODE_KEY.get(
                self._est_surface_mode.currentText(), 'walls'),
            rail_cap_size      = ('2x8' if '2x8' in self._est_rail_cap.currentText()
                                  else '2x6'),
            stud_spacing       = stud_sp_map.get(self._est_stud_sp.currentText(), 16),
            stud_size          = self._est_stud_sz.currentText(),
            plate_count        = ps.plate_count,
            ceiling_ht_ft      = self._est_ceil_ht.value(),
            roof_pitch         = ps.roof_pitch,
            rafter_spacing     = int(float(self._est_rafter_sp.currentText().split('"')[0])),
            rafter_overhang_ft = self._est_rafter_overhang.value() / 12.0,
            roof_framing       = ('truss' if self._est_roof_system.currentText().startswith('Truss') else 'stick'),
            cathedral_ceiling  = self._est_cathedral.isChecked(),
            stick_roof_style   = ('hip' if self._est_stick_style.currentText().startswith('Hip') else 'gable'),
            truss_type         = _TRUSS_TYPE_KEY.get(self._est_truss_type.currentText(), 'fink'),
            truss_spacing_in   = _truss_spacing_in(self._est_truss_sp.currentText()),
            footing_dia_in     = self._est_footing_dia_in(),
            footing_depth_in   = int(self._est_ftg_depth.value()),
            concrete_supply    = self._est_concrete_supply_value(),
            truss_source       = self._est_truss_source_value(),
            building_sections  = self._est_get_sections(),
            door_specs         = d_specs,
            window_specs       = w_specs,
            door_count         = sum(s['qty'] for s in d_specs),
            window_count       = sum(s['qty'] for s in w_specs),
            foundation_type    = fdn_map.get(self._est_foundation.currentText(), ('posts','4x4'))[0],
            post_size          = fdn_map.get(self._est_foundation.currentText(), ('posts','4x4'))[1],
            crawl_space_ht_in  = ps.crawl_space_ht_in,
            building_type      = btype_key,
            attached_structure = (hasattr(self, '_est_bldg_type') and
                                  self._est_bldg_type.currentText() == 'Garage - Attached'),
            num_stories        = num_stories,
            include_fixtures   = self._est_chk_fixtures.isChecked(),
            os_post_size       = self._est_os_post_size.currentText(),
            os_post_height_ft  = self._est_os_post_ht.value(),
            os_post_spacing_ft = self._est_os_post_sp.value(),
            os_beam_size       = self._est_os_beam.currentText(),
            os_rafter_size     = self._est_os_rafter.currentText(),
            os_rafter_spacing_in = float(self._est_os_rafter_sp.currentText().split('"')[0]),
            os_slat_spacing_in = self._est_os_slat_sp.value(),
            os_roof_type       = _OS_ROOF_MAP.get(self._est_os_roof.currentText(), 'open'),
            pb_col_size        = self._est_pb_col_size.currentText(),
            pb_col_spacing_ft  = self._est_pb_col_sp.value(),
            pb_col_embed_ft    = self._est_pb_col_embed.value(),
            pb_col_height_ft   = self._est_pb_col_ht.value(),
            pb_girt_spacing_in = pb_girt_map.get(self._est_pb_girt_sp.currentText(), 36.0),
            pb_truss_spacing_ft= pb_truss_map.get(self._est_pb_truss_sp.currentText(), 4.0),
            pb_purlin_spacing_in=pb_purlin_map.get(self._est_pb_purlin_sp.currentText(), 24.0),
            pb_roof_cladding   = pb_cladding_map.get(self._est_pb_roof_type.currentText(), 'metal'),
            pb_wall_cladding   = pb_cladding_map.get(self._est_pb_siding.currentText(), 'metal'),
            pb_skirt_type      = pb_skirt_map.get(self._est_pb_skirt.currentText(), 'pt_skirt'),
            pb_floor_type      = pb_floor_map.get(self._est_pb_slab.currentText(), 'gravel'),
            **self._est_optional_settings_kwargs(),
            include_substructure = self._est_chk_substructure.isChecked(),
            include_decking    = self._est_chk_decking.isChecked(),
            include_walls      = self._est_chk_walls.isChecked(),
            include_hardware   = self._est_chk_hardware.isChecked(),
            include_concrete   = self._est_chk_concrete.isChecked(),
            include_roof       = self._est_chk_roof.isChecked(),
            include_finish     = self._est_chk_finish.isChecked(),
            include_electrical = self._est_chk_electrical.isChecked(),
            include_drywall    = self._est_chk_drywall.isChecked(),
            drywall_wall_in    = self._est_drywall_in_value(self._est_drywall_wall),
            drywall_ceiling_in = self._est_drywall_in_value(self._est_drywall_ceiling),
            include_insulation = self._est_chk_insulation.isChecked(),
            include_flooring   = self._est_chk_flooring.isChecked(),
            include_doors_windows = self._est_chk_doors_windows.isChecked(),
            include_siding     = self._est_chk_siding.isChecked(),
            include_roofing    = self._est_chk_roofing.isChecked(),
            include_roof_extras = self._est_chk_roof_extras.isChecked(),
            include_trim       = self._est_chk_trim.isChecked(),
            include_plumbing   = self._est_chk_plumbing.isChecked(),
            include_hvac       = self._est_chk_hvac.isChecked(),
            flooring_type      = self._est_flooring_type.currentText().split()[0].lower(),
            siding_type        = self._est_siding_fields()[0],
            siding_profile     = self._est_siding_fields()[1],
            roofing_type       = self._est_roofing_type.currentText().lower(),
            roof_material      = ('metal' if 'Metal' in self._est_roof_material.currentText()
                                  else 'shingles'),
            wall_material      = ('metal' if 'Metal' in self._est_wall_material.currentText()
                                  else 'siding'),
            ceiling_insul_r    = self._est_insul_fields()[0],
            attic_insul        = self._est_insul_fields()[1],
            wall_insul         = self._est_insul_fields()[2],
            stock_lengths_ft   = stock_map.get(self._est_stock.currentText(),
                                           [8, 10, 12, 14, 16]),  # B3 GC 11:32
        )
        # Frost depth for footing depth / block courses (2024 IRC R403.1.4.1).
        settings.frost_depth_in = float(ps.frost_depth_in)  # B3 10:29
        # B3 GC 12:54: the takeoff warns on every job with footings until a
        # frost depth is set for the job (frost_depth_in saved in the file).
        # B3 GC 14:27: only a usable saved value (> 0, <= 120 in) counts.
        settings.frost_depth_set = bool(getattr(self, '_est_frost_saved', False))
        setattr(settings, 'ground_snow_psf', float(self._est_ground_snow_value()))
        self._est_apply_prefer_2ply_beams(settings)
        return settings

    def _act_run_code_check(self):
        self._run_code_check(show_summary=True)

    def _fill_code_table(self, issues):
        """Populate the Code Check Results table with wrap, size, and full-text tooltips."""
        from PySide6.QtGui import QColor
        tbl = self._code_table
        tbl.setRowCount(0)
        sev_colors = {
            'OK':    QColor('#1a3a1a'),
            'WARN':  QColor('#3a3210'),
            'ERROR': QColor('#3a1518'),
        }

        def _cell(text: str) -> QTableWidgetItem:
            item = QTableWidgetItem(text)
            item.setToolTip(text)
            return item

        for issue in issues:
            row = tbl.rowCount()
            tbl.insertRow(row)
            tbl.setItem(row, 0, _cell(_plain_hyphens(
                f'{issue.element} - {issue.location}')))
            tbl.setItem(row, 1, _cell(issue.required))
            tbl.setItem(row, 2, _cell(issue.provided))
            status_item = _cell(issue.severity)
            bg = sev_colors.get(issue.severity, QColor('#1a1a1a'))
            status_item.setBackground(bg)
            tbl.setItem(row, 3, status_item)
        tbl.resizeRowsToContents()
        hdr = tbl.horizontalHeader()
        for col in (1, 2):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
            tbl.resizeColumnToContents(col)
            # Stretch afterwards so a narrow dock still wraps instead of eliding.
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
        tbl.resizeRowsToContents()

    def _run_code_check(self, show_summary: bool = True):

        """Run CodeChecker on current scene and populate compliance table."""
        from PySide6.QtGui import QColor
        item_dicts = self._collect_item_dicts()
        settings   = self._build_est_settings()
        ky         = self._build_ky_settings()

        report = CodeChecker().run(item_dicts, settings, ky)
        from app_defaults import span_table_note
        from estimator import IRC_EDITION, RAFTER_CITE
        note = span_table_note(ky)
        if note:
            grade = lumber_species_grade(ky.get('lumber_species'))
            report.add(
                'Span tables', 'loads', note,
                f'2024 IRC R802.4.1(1), 20 psf roof live load, {grade}',
                (f"snow {ky.get('ground_snow_psf')} psf, "
                 f"floor {ky.get('floor_live_psf')} psf, "
                 f"deck {ky.get('deck_live_psf')} psf, "
                 f"dead {ky.get('dead_load_psf')} psf"),
                'WARN')
        for warn in getattr(self, '_est_load_warnings', []) or []:
            report.add(
                'Project settings', 'loaded file', warn,
                'A recognized design-wind or lumber-species value',
                warn,
                'WARN')
        self._code_report = report

        self._fill_code_table(report.issues)

        if show_summary:
            errors   = len(report.errors())
            warnings = len(report.warnings())
            ok_count = len(report.ok_items())
            from app_defaults import DISCLAIMER
            QMessageBox.information(
                self, 'Code Check Complete (2024 IRC)',
                f'{errors} ERROR(s)   {warnings} WARNING(s)   {ok_count} PASSING\n\n'
                f'Results are on the Results page, under Code check.\n'
                f'Auto-draw missing fixes the items that can be drawn.\n\n'
                f'{DISCLAIMER}'
            )
        return report

    def _est_export_code_csv(self):
        """Export the last code compliance report to a CSV file."""
        if not self._store_ok():
            return
        if not self._code_report:
            QMessageBox.information(self, 'Code Check', 'Run Code Check first.')
            return
        path = choose_file_path(
            self, 'Export Code Report', 'CSV Files (*.csv);;All Files (*)',
            save=True)
        if not path:
            return
        if not path.lower().endswith('.csv'):
            path += '.csv'
        with open(path, 'w', newline='', encoding='utf-8') as f:
            f.write(self._code_report.to_csv())
        QMessageBox.information(self, 'Code Check', f'Saved: {path}')

    def _act_auto_draw_missing(self):
        """Run a code check if needed, then auto-draw any fixable elements."""
        if not self._code_report:
            self._run_code_check(show_summary=False)
        if not self._code_report:
            return

        fixable = [i for i in self._code_report.issues if i.auto_fixable]
        if not fixable:
            QMessageBox.information(
                self, 'Auto-Draw Missing Elements',
                'Nothing to auto-draw right now.\n\n'
                'This tool adds missing deck/floor BLOCKING and BEAMS that the '
                '2024 IRC code check flags. It needs Joist-Fill areas on the '
                'drawing (use the Joist tool), and only fills in blocking and '
                'beams - other items (headers, footings, joist sizes) are '
                'upgraded manually.')
            return

        from auto_draw import AutoDrawEngine
        settings = self._build_est_settings()
        drawn    = AutoDrawEngine().run(self._canvas, self._code_report, settings)

        QMessageBox.information(
            self, 'Auto-Draw Complete',
            f'{drawn} element(s) added to the drawing.\n'
            f'Use Ctrl+Z to undo all auto-drawn items at once.')
        self._run_code_check(show_summary=False)   # refresh table, no extra dialog

    def _refresh_layers_ui(self):
        if not hasattr(self, '_layer_tbl'):
            return
        layers = self._canvas.get_layers()
        active = self._canvas._active_layer
        tbl    = self._layer_tbl
        tbl.blockSignals(True)
        tbl.setRowCount(0)
        for i, layer in enumerate(layers):
            tbl.insertRow(i)
            tbl.setRowHeight(i, 22)

            v = QTableWidgetItem()
            v.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            v.setCheckState(Qt.CheckState.Checked if layer['visible']
                            else Qt.CheckState.Unchecked)
            v.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            tbl.setItem(i, 0, v)

            lk = QTableWidgetItem()
            lk.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            lk.setCheckState(Qt.CheckState.Checked if layer['locked']
                             else Qt.CheckState.Unchecked)
            lk.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            tbl.setItem(i, 1, lk)

            nm = QTableWidgetItem(layer['name'])
            nm.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            if i == active:
                f = nm.font(); f.setBold(True); nm.setFont(f)
            tbl.setItem(i, 2, nm)

        tbl.blockSignals(False)
        tbl.selectRow(active)

        if hasattr(self, '_layer_combo'):
            self._layer_combo.blockSignals(True)
            self._layer_combo.clear()
            for layer in layers:
                self._layer_combo.addItem(layer['name'])
            self._layer_combo.setCurrentIndex(active)
            self._layer_combo.blockSignals(False)

    def _on_layer_row_changed(self, row: int):
        if hasattr(self, '_btn_del_layer'):
            self._btn_del_layer.setEnabled(row > 0)   # CP-UI-034
            self._btn_ren_layer.setEnabled(row >= 0)
        if row < 0:
            return
        self._canvas.set_active_layer(row)
        tbl = self._layer_tbl
        tbl.blockSignals(True)
        for i in range(tbl.rowCount()):
            nm = tbl.item(i, 2)
            if nm:
                f = nm.font(); f.setBold(i == row); nm.setFont(f)
        tbl.blockSignals(False)
        if hasattr(self, '_layer_combo'):
            self._layer_combo.blockSignals(True)
            self._layer_combo.setCurrentIndex(row)
            self._layer_combo.blockSignals(False)

    def _on_layer_item_changed(self, item: QTableWidgetItem):
        row = item.row()
        col = item.column()
        if col == 0:
            self._canvas.set_layer_visible(row,
                item.checkState() == Qt.CheckState.Checked)
        elif col == 1:
            self._canvas.set_layer_locked(row,
                item.checkState() == Qt.CheckState.Checked)

    def _layer_name_taken(self, name: str, skip_row: int = -1) -> bool:
        """CP-UI-034: layer names are unique (case does not count)."""
        want = name.strip().casefold()
        for i, layer in enumerate(self._canvas.get_layers()):
            if i != skip_row and str(layer.get('name', '')).strip().casefold() == want:
                QMessageBox.information(
                    self, 'Layer name in use',
                    f'There is already a layer called \u201c{layer.get("name")}\u201d. '
                    'Pick another name.')
                return True
        return False

    def _act_add_layer(self):
        name, ok = QInputDialog.getText(
            self, 'Add Layer', 'Layer name:',
            text=f'Layer {len(self._canvas.get_layers())}')
        if ok and name.strip() and not self._layer_name_taken(name):
            self._canvas.add_layer(name.strip())

    def _act_del_layer(self):
        row = self._layer_tbl.currentRow()
        if row < 0:
            QMessageBox.information(self, 'Delete Layer',
                                    'Pick the layer to remove first.')
            return
        if row == 0:
            QMessageBox.information(self, 'Delete Layer',
                                    'Layer 0 is the base layer and cannot be removed.')
            return
        layer_name = self._canvas.get_layers()[row]['name']
        if (QMessageBox.question(
                self, 'Delete Layer',
                f'Remove \u201c{layer_name}\u201d? Items on it will move to Layer 0.',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                == QMessageBox.StandardButton.Yes):
            self._canvas.delete_layer(row)

    def _act_ren_layer(self):
        row = self._layer_tbl.currentRow()
        if row < 0:
            return
        old  = self._canvas.get_layers()[row]['name']
        name, ok = QInputDialog.getText(self, 'Rename Layer', 'New name:', text=old)
        if ok and name.strip() and not self._layer_name_taken(name, skip_row=row):
            self._canvas.rename_layer(row, name.strip())

    # ── Properties dock ──────────────────────────────────────────────────────────

    def _on_selection_changed(self, items: list):
        from items import (RoomItem, RoofItem, ShapeItem, TextItem, DoorItem as _DoorItem,
                           CasedOpeningItem as _CasedItem,
                           WindowItem as _WinItem, WallItem as _WallItem,
                           PostItem as _PostItem, JoistFillItem as _JoistItem,
                           DimensionItem as _DimItem)
        from fixtures import FixtureItem as _FixItem
        self._props_updating = True
        try:
            bf = getattr(self, '_prop_bldg_frame', None)
            if bf is not None:
                bf.setVisible(not items)
                if not items:
                    self._fill_prop_bldg()
            if not items:
                self._prop_info.setText('No selection')
                self._prop_pos_frame.setVisible(False)
                self._prop_size_frame.setVisible(False)
                self._prop_cased_frame.setVisible(False)
                self._hide_port_frames()
                self._prop_pitch_frame.setVisible(False)
                self._prop_elev_frame.setVisible(False)
                self._prop_text_frame.setVisible(False)
                self._prop_line_frame.setVisible(False)
                self._prop_bearing_frame.setVisible(False)
                self._prop_rotation_frame.setVisible(False)
                self._btn_lock.setText('Lock')
                self._btn_lock.setEnabled(False)
                return

            if len(items) == 1:
                item = items[0]
                self._prop_info.setText(
                    item.info_str() if hasattr(item, 'info_str')
                    else type(item).__name__)

                # Position (a wall or line shows its start and end, CP-UI-039)
                p = item.pos() + self._prop_start_offset(item)
                self._prop_x.setValue(p.x())
                self._prop_y.setValue(p.y())
                self._fill_prop_ends(item)
                self._prop_pos_frame.setVisible(True)

                # Size
                self._prop_pitch_frame.setVisible(False)
                self._prop_cased_frame.setVisible(False)
                self._hide_port_frames()
                if isinstance(item, RoomItem):
                    r = item.rect()
                    self._prop_w.setValue(r.width())
                    self._prop_h.setValue(r.height())
                    self._prop_size_frame.setVisible(True)
                    self._show_flat_pitch(False)
                    rp = getattr(item, 'roof_pitch', None)
                    label = f'{int(round(float(rp)))}/12' if rp else 'Same as building'
                    idx = self._prop_pitch.findText(label)
                    self._prop_pitch.setCurrentIndex(idx if idx >= 0 else 0)
                    self._prop_roof_pitch_spin.setVisible(False)
                    self._prop_roof_pitch_spin_lbl.setVisible(False)
                    self._prop_pitch_frame.setVisible(True)
                    self._fill_prop_ridge(item)
                    vis, ceil_val = room_ceiling_combo_state(item)
                    self._prop_ceiling.blockSignals(True)
                    self._prop_ceiling.setCurrentText(
                        'Cathedral' if ceil_val == 'cathedral' else 'Flat')
                    self._prop_ceiling.blockSignals(False)
                    self._prop_ceiling_lbl.setVisible(vis)
                    self._prop_ceiling.setVisible(vis)
                elif isinstance(item, RoofItem):
                    r = item.rect()
                    self._prop_w.setValue(r.width())
                    self._prop_h.setValue(r.height())
                    self._prop_size_frame.setVisible(True)
                    label = f'{int(round(float(item.pitch)))}/12'
                    idx = self._prop_pitch.findText(label)
                    self._prop_pitch.setCurrentIndex(idx if idx >= 0 else 1)
                    is_flat = (not getattr(item, 'dormer', False)
                               and item.effective_style() == 'flat')
                    self._prop_roof_pitch_spin.blockSignals(True)
                    self._prop_roof_pitch_spin.setValue(float(item.pitch))
                    self._prop_roof_pitch_spin.blockSignals(False)
                    self._prop_roof_pitch_spin.setVisible(not is_flat)
                    self._prop_roof_pitch_spin_lbl.setVisible(not is_flat)
                    self._prop_pitch_frame.setVisible(True)
                    self._show_flat_pitch(is_flat)
                    self._prop_ceiling_lbl.setVisible(False)
                    self._prop_ceiling.setVisible(False)
                    self._fill_prop_ridge(item)              # hidden on a drawn roof
                elif isinstance(item, ShapeItem):
                    self._prop_w.setValue(item.w)
                    self._prop_h.setValue(item.h)
                    self._prop_size_frame.setVisible(True)
                elif isinstance(item, _FixItem):
                    self._prop_w.setValue(item._w)
                    self._prop_h.setValue(item._h)
                    self._prop_size_frame.setVisible(True)
                elif isinstance(item, _DoorItem):
                    self._prop_w.setValue(item.door_width)
                    self._prop_h.setValue(item.door_height)
                    self._prop_size_frame.setVisible(True)
                elif isinstance(item, _WinItem):
                    import math as _mwin
                    self._prop_w.setValue(round(_mwin.hypot(item.dx, item.dy), 2))
                    self._prop_h.setValue(item.win_height)
                    self._prop_size_frame.setVisible(True)
                elif isinstance(item, _PostItem):
                    self._prop_w.setValue(item.post_size)
                    self._prop_h.setValue(item.post_size)
                    self._prop_size_frame.setVisible(True)
                elif isinstance(item, _JoistItem):
                    self._prop_w.setValue(item.w)
                    self._prop_h.setValue(item.h)
                    self._prop_size_frame.setVisible(True)
                elif isinstance(item, _CasedItem):
                    self._prop_w.setValue(item.width_in)
                    self._prop_h.setValue(item.wall_thickness_in)
                    self._prop_size_frame.setVisible(True)
                    self._prop_show_header.blockSignals(True)
                    self._prop_show_header.setChecked(bool(item.show_header))
                    self._prop_show_header.blockSignals(False)
                    self._prop_cased_thick.setText(
                        f'Wall thickness {item.wall_thickness_in:g}" '
                        '(from the host wall)')
                    self._prop_cased_frame.setVisible(True)
                else:
                    self._prop_size_frame.setVisible(False)
                self._set_size_fields_inches(isinstance(item, (_DoorItem, _WinItem, _CasedItem)))

                self._fill_port_frames(item)
                self._fill_prop_elev(item)

                # Rotation
                import math as _math
                from items import DoorItem as _DoorItem, WindowItem as _WinItem, CasedOpeningItem as _CasedItem
                if isinstance(item, (_DoorItem, _FixItem, _CasedItem)):
                    self._prop_rotation.setValue(item.rotation())
                    self._prop_rotation_frame.setVisible(True)
                elif isinstance(item, _WinItem):
                    angle = _math.degrees(_math.atan2(item.dy, item.dx))
                    self._prop_rotation.setValue(round(angle, 1))
                    self._prop_rotation_frame.setVisible(True)
                else:
                    self._prop_rotation_frame.setVisible(False)
                # A door or window on a wall (or a Room-tool room edge, Colonial walk
                # carry-over 1) takes its angle from that wall.
                _hosted = (self._opening_host_angle(item) is not None
                           if isinstance(item, (_DoorItem, _WinItem)) else False)
                # Lake house walk N5: the box always takes clicks and typing (it was
                # disabled for a window on a wall). On a wall, 180 deg turns the opening to
                # face the other way; the arrows step a half turn there.
                self._prop_rotation.setEnabled(True)
                self._prop_rotation.setSingleStep(180.0 if _hosted else 15.0)
                self._prop_rotation.setToolTip(
                    'This opening sits on a wall and follows its angle: step the arrows (a '
                    '180° half turn) to turn it around in place. Typing another angle asks '
                    'to Detach it from the wall first.' if _hosted else '')

                # Line / wall length
                from items import LineItem as _LineItem, _ft as _ft_fn
                import math as _mlen
                if isinstance(item, (_LineItem, _WallItem)):
                    ln = item.line()
                    p  = item.pos()
                    L  = QLineF(p.x() + ln.x1(), p.y() + ln.y1(),
                                p.x() + ln.x2(), p.y() + ln.y2()).length()
                    self._prop_line_length.setText(_ft_fn(L / 12))
                    self._prop_line_frame.setVisible(True)
                elif isinstance(item, _DimItem):
                    L = _mlen.hypot(item.dx, item.dy)
                    self._prop_line_length.setText(_ft_fn(L / 12))
                    self._prop_line_frame.setVisible(True)
                else:
                    self._prop_line_frame.setVisible(False)

                if isinstance(item, _WallItem):
                    flag = getattr(item, 'bearing', None)
                    if flag is True:
                        self._prop_bearing.setCheckState(Qt.CheckState.Checked)
                    elif flag is False:
                        self._prop_bearing.setCheckState(Qt.CheckState.Unchecked)
                    else:
                        self._prop_bearing.setCheckState(Qt.CheckState.PartiallyChecked)
                    self._prop_bearing_frame.setVisible(True)
                else:
                    self._prop_bearing_frame.setVisible(False)

                # Text
                if isinstance(item, TextItem):
                    self._prop_text_edit.setText(item.text)
                    self._prop_font_size.setValue(item.font_size)
                    self._prop_text_frame.setVisible(True)
                else:
                    self._prop_text_frame.setVisible(False)

                # Lock button
                lk = getattr(item, '_locked', False)
                self._btn_lock.setText('Unlock' if lk else 'Lock')
                self._btn_lock.setEnabled(True)
                self._sync_lock_fields(lk)

            else:
                lines = [f'{len(items)} item(s) selected']
                for it in items[:5]:
                    if hasattr(it, 'info_str'):
                        lines.append('  ' + it.info_str().split('\n')[0])
                if len(items) > 5:
                    lines.append(f'  … +{len(items) - 5} more')
                self._prop_info.setText('\n'.join(lines))
                self._prop_pos_frame.setVisible(False)
                self._prop_size_frame.setVisible(False)
                self._prop_cased_frame.setVisible(False)
                self._hide_port_frames()
                if all(isinstance(it, _WallItem) for it in items):
                    # Port item 4: one finish for every selected wall.
                    self._fill_prop_wall_finish_walls(list(items))
                self._prop_pitch_frame.setVisible(False)
                self._prop_elev_frame.setVisible(False)
                self._prop_text_frame.setVisible(False)
                self._prop_line_frame.setVisible(False)
                self._prop_bearing_frame.setVisible(False)
                self._prop_rotation_frame.setVisible(False)

                # Lock button
                any_locked = any(getattr(it, '_locked', False) for it in items)
                self._btn_lock.setText('Unlock' if any_locked else 'Lock')
                self._btn_lock.setEnabled(True)
        finally:
            self._props_updating = False
            if hasattr(self, '_est_mark_selected_rooms'):
                self._est_mark_selected_rooms(items)
            self._sync_roof_pitch_overlay()

    # ── Premier Plan Studio port: Properties frames ──────────────────────────

    def _on_canvas_notice(self, text: str):
        status = getattr(self, '_status', None)
        if status is not None and text:
            status.showMessage(text, 12000)
            stack = self._canvas._undo_stack
            mark = stack.index()
            settling = getattr(stack, 'settling', None)
            if callable(settling) and settling():
                # Raised while a command is being pushed: the index is about
                # to move up by one, and that move must not wipe the notice.
                mark += 1
            self._notice_undo_index = mark

    def _on_host_notice_stack(self, idx: int):
        """Clear a hosting status-bar notice once the command is undone."""
        mark = getattr(self, '_notice_undo_index', None)
        if mark is None or idx == mark:
            return
        status = getattr(self, '_status', None)
        if status is not None:
            status.clearMessage()
        self._notice_undo_index = None

    def _hide_port_frames(self):
        for frame in getattr(self, '_port_prop_frames', []):
            frame.setVisible(False)

    def _fill_port_frames(self, item):
        self._hide_port_frames()
        self._fill_prop_host(item)
        self._fill_prop_door_style(item)
        self._fill_prop_window(item)
        self._fill_prop_wall_finish(item)
        self._fill_prop_joist(item)

    def _fill_prop_joist(self, item):
        from items import JoistFillItem as _J
        if not isinstance(item, _J):
            return
        for combo, val in ((self._prop_jspacing, float(item.spacing)),
                           (self._prop_jdir, item.direction)):
            combo.blockSignals(True)
            idx = combo.findData(val)
            if idx < 0 and combo is self._prop_jspacing:
                combo.addItem(f'{val:g}" on center', val)   # a spacing from the file
                idx = combo.count() - 1
            combo.setCurrentIndex(max(idx, 0))
            combo.blockSignals(False)
        self._prop_joist_frame.setVisible(True)

    def _prop_commit_joist(self, *_):
        """CP-UI-042: change a joist fill's spacing or run; one undo step."""
        if self._props_updating:
            return
        from items import JoistFillItem as _J
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], _J):
            return
        item = items[0]
        if self._locked_edit_blocked(item):
            return
        new = (float(self._prop_jspacing.currentData() or item.spacing),
               self._prop_jdir.currentData() or item.direction)
        old = (float(item.spacing), item.direction)
        if new == old:
            return

        def _set(st, it=item):
            it.spacing, it.direction = float(st[0]), st[1]
            it.update()

        _a = lambda: _set(new)
        _r = lambda: _set(old)
        _a()
        self._canvas._undo_stack.push(_PropCmd('Joist spacing', _a, _r))
        self._on_selection_changed([item])

    # Cladding choices offered for a wall (metal panel siding: item 5).
    _PORT_CLADDING_KEYS = ('metal', 'siding', 'stone', 'concrete', 'plain')

    def _fill_cladding_combo(self):
        from metal_palette import CLADDING as _CL
        self._prop_wclad.clear()
        self._prop_wclad.addItem('Not set', None)
        for k in self._PORT_CLADDING_KEYS:
            self._prop_wclad.addItem(_CL[k], k)

    _WFIN_MIXED = '__mixed__'

    def _fill_prop_wall_finish(self, item):
        from items import WallItem as _WI
        if isinstance(item, _WI):
            self._fill_prop_wall_finish_walls([item])

    def _set_combo_mixed(self, combo, mixed: bool):
        """Add or drop a '(mixed)' entry that shows walls disagreeing."""
        i = combo.findData(self._WFIN_MIXED)
        if mixed and i < 0:
            combo.addItem('(mixed)', self._WFIN_MIXED)
            i = combo.count() - 1
        elif not mixed and i >= 0:
            combo.removeItem(i)
            return
        if mixed:
            combo.setCurrentIndex(i)

    def _fill_prop_wall_finish_walls(self, walls):
        """Show the finish of one wall, or of several (fields that differ show
        '(mixed)' and are left alone unless the owner changes them)."""
        from metal_palette import CLADDING as _CL
        prev = self._props_updating
        self._props_updating = True
        try:
            fins = [w.finish for w in walls]
            tops = [max(12.0, float(w.height_in or 96.0) - 6.0) for w in walls]

            def same(vals):
                return all(v == vals[0] for v in vals)

            th = [f.thickness_in for f in fins]
            tt = [w.type_thickness_in() for w in walls]
            self._prop_wthick.setSpecialValueText(
                f'Wall type ({tt[0]:g}")' if same(tt) else 'Wall type')
            mixed_t = not same(th)
            if mixed_t:
                self._prop_wthick.setSpecialValueText('(mixed)')
            self._prop_wthick.setValue(
                float(th[0]) if (th[0] is not None and not mixed_t)
                else self._prop_wthick.minimum())

            def fill(combo, vals, none_index=0, extra=None):
                self._set_combo_mixed(combo, False)
                if not same(vals):
                    self._set_combo_mixed(combo, True)
                    return
                v = vals[0]
                i = combo.findData(v) if v else none_index
                if i < 0 and v:
                    combo.addItem((extra or {}).get(v, v), v)
                    i = combo.count() - 1
                combo.setCurrentIndex(max(0, i))

            fill(self._prop_wcolor, [f.color for f in fins])
            fill(self._prop_wclad, [f.cladding for f in fins], extra=_CL)
            self._prop_wwain_h.setMaximum(min(tops))
            fill(self._prop_wwain, [f.wainscot or 'none' for f in fins])
            hs = [f.wainscot_height_in for f in fins]
            self._prop_wwain_h.setValue(
                float(hs[0]) if (hs[0] is not None and same(hs))
                else min(36.0, min(tops)))
            fill(self._prop_wwain_c, [f.wainscot_color for f in fins])
            fill(self._prop_wstone, [f.stone_style for f in fins])
            self._sync_wainscot_rows(walls)
            self._wfin_shown = self._wfin_read()
        finally:
            self._props_updating = prev
        self._prop_wfin_frame.setVisible(True)

    def _fill_prop_wall_finish_extra(self, item):
        """Kept for callers of the single-wall fill."""
        self._sync_wainscot_rows([item])

    def _sync_wainscot_rows(self, walls):
        if not isinstance(walls, (list, tuple)):
            walls = [walls]
        wain = [w.finish.wainscot or 'none' for w in walls]
        clad = [w.finish.cladding for w in walls]
        cur_w = self._prop_wwain.currentData()
        any_wain = (cur_w not in (None, 'none', self._WFIN_MIXED)
                    or (cur_w == self._WFIN_MIXED and any(x != 'none' for x in wain)))
        metal = (cur_w == 'metal'
                 or (cur_w == self._WFIN_MIXED and 'metal' in wain))
        stone = (cur_w == 'stone' or self._prop_wclad.currentData() == 'stone'
                 or (cur_w == self._WFIN_MIXED and 'stone' in wain)
                 or (self._prop_wclad.currentData() == self._WFIN_MIXED and 'stone' in clad))
        for w in (self._prop_wwain_h, self._prop_wwain_h_lbl):
            w.setVisible(any_wain)
        for w in (self._prop_wwain_c, self._prop_wwain_c_lbl):
            w.setVisible(metal)
        for w in (self._prop_wstone, self._prop_wstone_lbl):
            w.setVisible(stone)

    def _wfin_read(self) -> dict:
        t = float(self._prop_wthick.value())
        return {
            'thickness_in': (None if t <= self._prop_wthick.minimum() + 1e-6
                             else max(2.0, t)),
            'color': self._prop_wcolor.currentData() or None,
            'cladding': self._prop_wclad.currentData() or None,
            'wainscot': self._prop_wwain.currentData() or 'none',
            'wainscot_height_in': float(self._prop_wwain_h.value()),
            'wainscot_color': self._prop_wwain_c.currentData() or None,
            'stone_style': self._prop_wstone.currentData() or None,
        }

    def _wall_finish_from_props(self, item, changed=None):
        """The wall's finish with the changed fields applied. `changed`
        defaults to every field (single wall)."""
        import dataclasses
        from wall_finish import finish_from_wall_dict
        cur = self._wfin_read()
        if changed is None:
            changed = set(cur)
        upd = {k: cur[k] for k in changed if cur[k] != self._WFIN_MIXED}
        f = dataclasses.replace(item.finish, **upd)
        if f.wainscot == 'none':
            f = dataclasses.replace(f, wainscot_height_in=None, wainscot_color=None)
        elif f.wainscot != 'metal':
            f = dataclasses.replace(f, wainscot_color=None)
        if not (f.wainscot == 'stone' or f.cladding == 'stone'):
            f = dataclasses.replace(f, stone_style=None)
        # Same rules as loading a file (height kept inside the wall).
        return finish_from_wall_dict(f.to_dict(), float(item.height_in or 96.0))

    def _prop_commit_wall_finish(self, *_):
        if self._props_updating:
            return
        from items import WallItem as _WI
        walls = list(self._canvas.scene().selectedItems())
        if not walls or not all(isinstance(w, _WI) for w in walls):
            return
        cur = self._wfin_read()
        shown = getattr(self, '_wfin_shown', None) or {}
        changed = {k for k in cur if cur[k] != shown.get(k)}
        if not changed:
            return
        rows = []
        for w in walls:
            new = self._wall_finish_from_props(w, changed)
            if new != w.finish:
                rows.append((w, w.finish, new))
        if not rows:
            self._wfin_shown = cur
            return

        def _a(r=rows):
            for w, _o, n in r:
                w.set_finish(n)

        def _r(r=rows):
            for w, o, _n in r:
                w.set_finish(o)

        _a()
        text = 'Wall finish' if len(rows) == 1 else f'Wall finish ({len(rows)} walls)'
        # CP-UI-059: clicking a spin arrow 4 times on the same walls is one
        # undo step, not four.
        key = ('wall_finish', tuple(sorted(changed)), tuple(id(w) for w, _o, _n in rows))
        self._canvas._undo_stack.push(_PropCmd(text, _a, _r, merge_key=key))
        self._wfin_shown = cur
        self._sync_wainscot_rows(walls)
        if len(walls) == 1 and hasattr(self, '_prop_info'):
            self._prop_info.setText(walls[0].info_str())

    def _fill_prop_door_style(self, item):
        from items import DoorItem as _D
        if not isinstance(item, _D):
            return
        prev = self._props_updating
        self._props_updating = True
        try:
            for combo, val in ((self._prop_dstyle, item.door_style),
                               (self._prop_dtype, item.kind_of_door()),
                               (self._prop_dswing, item.swing),
                               (self._prop_ddir, item.direction)):
                i = combo.findData(val)
                combo.setCurrentIndex(max(0, i))
        finally:
            self._props_updating = prev
        # Lake house walk N3: pocket and sliding doors (and overhead) have no hinge hand.
        swing = item.style_obj().has_swing and item.kind_of_door() not in ('pocket', 'slider')
        for w in (self._prop_dswing, self._prop_dswing_lbl):
            w.setVisible(swing)
        # Overhead has a track side (in/out) but no hinge hand. Colonial walk bug 10:
        # pocket and sliding doors slide in the wall, so they have no Opens in / out either.
        opens = item.door_style != 'open' and item.kind_of_door() not in ('pocket', 'slider')
        for w in (self._prop_ddir, self._prop_ddir_lbl):
            w.setVisible(opens)
        overhead = item.door_style == 'overhead'
        for w in (self._prop_dopen, self._prop_dopen_lbl):
            w.setVisible(overhead)
        if overhead:
            prev = self._props_updating
            self._props_updating = True
            try:
                self._prop_dopen.setValue(int(round(float(item.open_frac) * 100.0)))
            finally:
                self._props_updating = prev
        self._prop_dstyle_frame.setVisible(True)
        self._fill_prop_door_access(item)

    _FDN_ACCESS_KIND = {'Footer & CMU Block': 'crawl', 'Concrete Pad (Slab)': 'slab',
                        'Poured Concrete Wall': 'poured'}

    def _sync_access_foundation(self, *_):
        """The plan's default stair rise follows the Estimator's foundation (same as 3D and the takeoff)."""
        import items as _items
        try:
            txt = self._est_foundation.currentText()
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._sync_access_foundation')
            txt = ''
        _items.set_access_foundation(self._FDN_ACCESS_KIND.get(txt, 'piers' if txt.startswith('Posts') else 'slab'))
        try:
            self._canvas.scene().update()
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._sync_access_foundation')
            pass

    def _fill_prop_door_access(self, item):
        prev = self._props_updating
        self._props_updating = True
        try:
            import items as _items
            self._sync_access_foundation()
            thr = -__import__('door_access3d').grade_for(_items.ACCESS_FOUNDATION)
            self._prop_dacc_panel.load(item.access, item.door_width, thr, item.direction == 'out')
        finally:
            self._props_updating = prev
        # Lake house walk N3: an interior door (rooms on both sides) has no exterior
        # access block, unless access was already added to it (so it can be removed).
        # Colonial walk bug 8: nor does the garage-to-house door (it opens into the garage).
        show = True
        try:
            if ((item.on_interior_partition() or item.garage_to_house())
                    and item._access_layout() is None):
                show = False
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._fill_prop_door_access')
        self._prop_dacc_frame.setVisible(show)

    def _door_access_apply(self, item, changes, label):
        """One undoable edit of a door's access keys."""
        old = item.access_state()
        st = dict(item.access)
        st.update(changes)
        new = tuple(sorted(st.items()))
        if new == old:
            return False

        def _a(it=item, s=new):
            it.restore_access_state(s)
            self._refresh_door_access_views(it)

        def _r(it=item, s=old):
            it.restore_access_state(s)
            self._refresh_door_access_views(it)

        _a()
        self._canvas._undo_stack.push(_PropCmd(label, _a, _r))
        return True

    def _refresh_door_access_views(self, item):
        try:
            item.prepareGeometryChange()
            item.update()
            sel = self._canvas.scene().selectedItems()
            if len(sel) == 1 and sel[0] is item:
                self._fill_prop_door_access(item)
        except RuntimeError:
            pass

    def _door_access_action(self, item, act):
        """'add_stairs' / 'add_porch' / 'add_deck' / 'add_awning' and the matching 'remove_*'."""
        from door_access_panel import awning_keys, kind_keys, reset_keys
        verb, _s, what = act.partition('_')
        a = item.access
        if verb == 'add':
            if what == 'awning':
                ch = {'awning': 'lean_to'} if a.get('awning', 'none') == 'none' else {}
            else:
                if a.get('access') == what:
                    return
                ch = reset_keys(kind_keys())          # a fresh platform: its own sizes and options
                ch['access'] = what
                if what == 'stairs':
                    ch['lattice'] = 1
            label = f'Add {what}'
        else:
            if what == 'awning':
                ch = reset_keys(awning_keys())
            else:
                if a.get('access') != what:
                    return
                ch = reset_keys(kind_keys())
            label = f'Remove {what}'
        if self._door_access_apply(item, ch, label):
            self._canvas.scene().update()

    def _prop_door_access_button(self, act):
        items = self._canvas.scene().selectedItems()
        from items import DoorItem as _D
        if len(items) == 1 and isinstance(items[0], _D):
            self._door_access_action(items[0], act)

    def _prop_commit_door_access(self, *_):
        if self._props_updating:
            return
        from items import DoorItem as _D
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], _D):
            return
        item = items[0]
        if self._door_access_apply(item, self._prop_dacc_panel.values(), 'Door access'):
            self._fill_prop_door_access(item)

    def _prop_commit_door_type(self, *_):
        """Barndo walk bug 6: Properties door type, one undo step."""
        if self._props_updating:
            return
        from items import DoorItem as _D
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], _D):
            return
        self._set_door_type([items[0]], self._prop_dtype.currentData() or 'single')
        self._fill_prop_door_style(items[0])

    def _set_door_type(self, doors, kind):
        """Set the type on doors as one undo step (Properties and Style…)."""
        olds = [(d, d.type_state()) for d in doors]

        def _a(ds=tuple(doors), k=kind):
            for d in ds:
                d.set_door_type(k)

        def _r(st=tuple(olds)):
            for d, s in st:
                d.restore_type_state(s)

        _a()
        if any(d.type_state() != s for d, s in olds):
            self._canvas._undo_stack.push(_PropCmd('Door type', _a, _r))

    def _prop_commit_door_style(self, *_):
        if self._props_updating:
            return
        from items import DoorItem as _D
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], _D):
            return
        item = items[0]
        new = (self._prop_dstyle.currentData() or 'interior',
               self._prop_dswing.currentData() or 'left',
               self._prop_ddir.currentData() or 'in')
        old = item.style_state()
        if new == old:
            return

        def _a(it=item, st=new):
            it.restore_style_state(st)

        def _r(it=item, st=old):
            it.restore_style_state(st)

        _a()
        self._canvas._undo_stack.push(_PropCmd('Door style', _a, _r))
        self._fill_prop_door_style(item)

    def _prop_commit_door_open(self, *_):
        """Overhead door position (0-100 % open), one undo step per change; 3D shows it on the next
        Save / Refresh 3D like every other plan edit."""
        if self._props_updating:
            return
        from items import DoorItem as _D
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], _D):
            return
        item = items[0]
        new = min(max(self._prop_dopen.value() / 100.0, 0.0), 1.0)
        old = float(item.open_frac)
        if abs(new - old) < 1e-9:
            return

        def _a(it=item, v=new):
            it.set_open_frac(v)
            self._mark_3d_stale()

        def _r(it=item, v=old):
            it.set_open_frac(v)
            self._mark_3d_stale()

        _a()
        self._canvas._undo_stack.push(_PropCmd('Door open', _a, _r, merge_key=('door_open', id(item))))

    def _fill_prop_host(self, item):
        from items import DoorItem as _D, WindowItem as _W, _ft as _ft_fn
        if not isinstance(item, (_D, _W)):
            return
        if item.wall_id and item.host_wall() is not None:
            wall = item.host_wall()
            x1, y1, x2, y2 = wall.scene_line()
            import math as _m
            self._prop_host_info.setText(
                f'Follows a {_ft_fn(_m.hypot(x2 - x1, y2 - y1) / 12)} wall')
            self._prop_host_offset.setValue(float(item.offset_in))
            self._prop_host_offset.setEnabled(True)
            self._prop_host_detach.setEnabled(True)
        elif self._opening_room_edge(item) is not None:
            # Cape Cod walk bug 5: a door or window on a Room-tool room edge is on a wall
            # (the room's wall); it was reported as "Not on a wall".
            room, length = self._opening_room_edge(item)
            name = (getattr(room, 'label', '') or '').strip() or 'room'
            self._prop_host_info.setText(
                f'On the {name} wall ({_ft_fn(length / 12)} room edge). '
                'Room edges are walls in 3D and the takeoff.')
            # Tudor walk bug 6: the Offset slides it along the room wall (it ignored edits).
            off = self._room_edge_offset(item)
            self._prop_host_offset.setValue(off[0] if off else 0.0)
            self._prop_host_offset.setEnabled(off is not None)
            self._prop_host_detach.setEnabled(False)
        else:
            self._prop_host_info.setText(
                'Not on a wall. Place it on a wall to make it follow the wall.')
            self._prop_host_offset.setValue(0.0)
            self._prop_host_offset.setEnabled(False)
            self._prop_host_detach.setEnabled(False)
        try:
            if isinstance(item, _D) and item.garage_to_house():
                # Colonial walk bug 8: say why it is a solid exterior-grade door.
                self._prop_host_info.setText(
                    self._prop_host_info.text() + ' Garage to house: solid or 20-minute '
                    'fire-rated, self-closing door (IRC R302.5.1); no porch or stoop.')
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._fill_prop_host')
        self._prop_host_frame.setVisible(True)

    def _opening_room_edge(self, item):
        """(room, edge length) when a door or window sits on a Room-tool room edge."""
        from items import DoorItem as _D
        if isinstance(item, _D):
            mid = item.mapToScene(float(item.door_width) / 2.0, 0.0)
        else:
            mid = item.mapToScene(float(item.dx) / 2.0, float(item.dy) / 2.0)
        from items import parse_story as _ps
        hit = self._canvas._nearest_room_edge_hit(mid, 3.0, _ps(getattr(item, 'story', 1), 1))
        if hit is None or hit[8] is None:
            return None
        return hit[8], float(hit[4])

    def _opening_ends(self, item):
        from items import DoorItem as _D
        if isinstance(item, _D):
            return item.mapToScene(0.0, 0.0), item.mapToScene(float(item.door_width), 0.0)
        return item.mapToScene(0.0, 0.0), item.mapToScene(float(item.dx), float(item.dy))

    def _room_edge_offset(self, item):
        """Tudor walk bug 6: (offset, edge length, width, ux, uy) of a door / window on a
        Room-tool room edge: inches from the edge's start to the opening's near edge."""
        from items import parse_story as _ps
        a, b = self._opening_ends(item)
        mid = (a + b) / 2.0
        hit = self._canvas._nearest_room_edge_hit(mid, 3.0, _ps(getattr(item, 'story', 1), 1))
        if hit is None or hit[8] is None:
            return None
        ux, uy, length, x1, y1 = float(hit[2]), float(hit[3]), float(hit[4]), float(hit[5]), float(hit[6])
        ta = (a.x() - x1) * ux + (a.y() - y1) * uy
        tb = (b.x() - x1) * ux + (b.y() - y1) * uy
        return (min(ta, tb), length, abs(tb - ta), ux, uy)

    def _commit_room_edge_offset(self, item):
        """Slide a door / window along its room edge to the typed Offset (one undo)."""
        off = self._room_edge_offset(item)
        if off is None:
            return
        cur, length, width, ux, uy = off
        new = float(self._prop_host_offset.value())
        new = max(0.0, min(new, max(0.0, length - width)))
        if abs(new - cur) < 1e-6:
            self._props_updating = True
            self._prop_host_offset.setValue(cur)
            self._props_updating = False
            return
        old_pos = item.pos()
        new_pos = old_pos + QPointF(ux * (new - cur), uy * (new - cur))

        def _a(it=item, p=new_pos):
            it.setPos(p)
            it.update()

        def _r(it=item, p=old_pos):
            it.setPos(p)
            it.update()

        _a()
        self._canvas._undo_stack.push(_PropCmd('Slide opening', _a, _r))
        self._props_updating = True
        self._prop_host_offset.setValue(new)
        self._props_updating = False

    def _selected_hosted_opening(self):
        from items import DoorItem as _D, WindowItem as _W
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], (_D, _W)):
            return None
        return items[0] if items[0].wall_id else None

    def _prop_commit_host_offset(self):
        if self._props_updating:
            return
        item = self._selected_hosted_opening()
        if item is None:
            from items import DoorItem as _D, WindowItem as _W
            sel = self._canvas.scene().selectedItems()
            if (len(sel) == 1 and isinstance(sel[0], (_D, _W))
                    and not self._locked_edit_blocked(sel[0])):
                self._commit_room_edge_offset(sel[0])     # Tudor walk bug 6
            return
        if self._locked_edit_blocked(item):
            return
        new = float(self._prop_host_offset.value())
        if abs(new - float(item.offset_in)) < 1e-6:
            return
        before = item.host_state()

        def _a(it=item, off=new):
            it.offset_in = off
            it._host_pref = None
            it.apply_host_pose()

        def _r(it=item, hs=before):
            it.restore_host_state(hs)

        _a()
        self._canvas._undo_stack.push(_PropCmd('Slide opening', _a, _r))
        self._props_updating = True
        self._prop_host_offset.setValue(float(item.offset_in))
        self._props_updating = False

    def _prop_host_detach_clicked(self):
        item = self._selected_hosted_opening()
        if item is None:
            return
        before = item.host_state()

        def _a(it=item):
            it.detach_from_wall()

        def _r(it=item, hs=before):
            it.restore_host_state(hs)

        _a()
        self._canvas._undo_stack.push(_PropCmd('Detach from wall', _a, _r))
        self._on_selection_changed([item])

    def _prop_commit_xy(self):
        if self._props_updating:
            return
        items = self._canvas.scene().selectedItems()
        if len(items) != 1:
            return
        item = items[0]
        if self._locked_edit_blocked(item):
            return
        old  = item.pos()
        new  = (QPointF(self._prop_x.value(), self._prop_y.value())
                - self._prop_start_offset(item))
        if old != new:
            self._canvas._undo_stack.push(_MoveCmd([(item, old, new)]))

    @staticmethod
    def _prop_start_offset(item) -> QPointF:
        """CP-UI-039: X/Y of a wall or line is its start point, not pos()."""
        from items import WallItem as _W, LineItem as _L
        if isinstance(item, (_W, _L)):
            return QPointF(item.line().p1())
        return QPointF(0, 0)

    def _fill_prop_ends(self, item):
        from items import WallItem as _W, LineItem as _L, _ft as _ft_fn
        form = getattr(self, '_prop_pos_form', None)
        if form is None:
            return
        is_seg = isinstance(item, (_W, _L))
        for fld, plain, start in ((self._prop_x, 'X:', 'Start X:'),
                                  (self._prop_y, 'Y:', 'Start Y:')):
            lbl = form.labelForField(fld)
            if lbl is not None:
                lbl.setText(start if is_seg else plain)
        form.setRowVisible(self._prop_end_lbl, is_seg)
        if is_seg:
            e = item.mapToScene(item.line().p2())
            self._prop_end_lbl.setText(
                f'X {_ft_fn(e.x() / 12)},  Y {_ft_fn(e.y() / 12)}')

    def _prop_commit_pitch(self, *_):
        if self._props_updating:
            return
        from items import RoomItem, RoofItem
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], (RoomItem, RoofItem)):
            return
        item = items[0]
        is_roof = isinstance(item, RoofItem)
        text = self._prop_pitch.currentText()
        new = None
        if text and text != 'Same as building':
            try:
                new = int(text.split('/')[0])
            except (TypeError, ValueError):
                new = None
        elif is_roof:
            try:
                new = int(self._canvas._est_roof_pitch)
            except (TypeError, ValueError):
                new = 4
        old = item.pitch if is_roof else getattr(item, 'roof_pitch', None)
        if old == new or (old is not None and new is not None and int(old) == int(new)):
            return

        def _write(it, v, roof=is_roof):
            if roof:
                it.pitch = int(v) if v else 4
            else:
                it.roof_pitch = v
            it.update()
            sel = self._canvas.scene().selectedItems()
            if len(sel) != 1 or sel[0] is not it:
                return
            if roof:
                label = f'{int(it.pitch)}/12'
            else:
                label = f'{int(v)}/12' if v else 'Same as building'
            idx = self._prop_pitch.findText(label)
            self._props_updating = True
            try:
                self._prop_pitch.setCurrentIndex(idx if idx >= 0 else 0)
                if roof and hasattr(self, '_prop_roof_pitch_spin'):
                    self._prop_roof_pitch_spin.blockSignals(True)
                    self._prop_roof_pitch_spin.setValue(float(it.pitch))
                    self._prop_roof_pitch_spin.blockSignals(False)
            finally:
                self._props_updating = False
            if roof:
                self._sync_roof_pitch_overlay()

        def _a(it=item, v=new):
            _write(it, v)

        def _r(it=item, v=old):
            _write(it, v)

        _a()
        self._canvas._undo_stack.push(_PropCmd('Roof pitch', _a, _r))

    def _activate_roof_section_preset(self, key: str):
        """Activate TOOL_ROOF for one of the 8 left-panel Roof Section presets."""
        from roof_sections import preset_by_key
        preset = preset_by_key(key)
        for k, btn in getattr(self, '_roof_section_btns', {}).items():
            btn.blockSignals(True)
            btn.setChecked(k == preset['key'])
            btn.blockSignals(False)
        self._canvas._roof_style = preset['key']
        self._canvas._roof_dormer = False
        # Batch 52 (Walk #54 bug 3): the next dragged section uses the pitch the
        # Roof pitch toolbar shows, instead of silently switching to the preset's
        # default (Gable showed 4/12 but drew 6/12).
        self._canvas._roof_pitch = self._toolbar_roof_pitch(preset['default_pitch'])
        self._set_tool(TOOL_ROOF)

    def _toolbar_roof_pitch(self, fallback: float) -> float:
        cmb = getattr(self, '_cmb_roof_pitch', None)
        try:
            txt = str(cmb.currentText() if cmb is not None else '').split('/')[0].strip()
            return float(txt)
        except (TypeError, ValueError):
            return float(fallback)

    def _on_roof_snap_toggled(self, checked: bool):
        self._canvas.roof_snap_enabled = bool(checked)

    def _rotate_selected_roof_section(self):
        self._canvas._rotate_selection(90.0)
        self._sync_roof_pitch_overlay()
        self._refresh_3d_if_open()

    def _refresh_3d_if_open(self):
        """Trigger live 3D refresh if a 3D viewer window is currently open."""
        try:
            v = getattr(self, '_viewer3d', None)
            if v is not None and v.isVisible():
                self._tb_refresh_3d()
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._refresh_3d_if_open')

    def _apply_roof_pitch_value(self, value: float):
        """Apply a pitch value (0..24) to the selected RoofItem and keep both
        Properties panel and on-drawing pitch overlay strictly synchronized."""
        if self._props_updating:
            return
        from items import RoofItem
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], RoofItem):
            return
        item = items[0]
        v = max(0.0, min(24.0, round(float(value), 2)))
        new_p = int(round(v)) if abs(v - round(v)) < 1e-6 else v
        old_p = item.pitch
        if abs(float(old_p) - float(new_p)) < 1e-6:
            return

        def _write(it, pv):
            it.pitch = pv
            it.update()
            self._props_updating = True
            try:
                if hasattr(self, '_prop_roof_pitch_spin'):
                    if not (self._prop_roof_pitch_spin.hasFocus() and abs(self._prop_roof_pitch_spin.value() - float(pv)) < 1e-6):
                        self._prop_roof_pitch_spin.blockSignals(True)
                        self._prop_roof_pitch_spin.setValue(float(pv))
                        self._prop_roof_pitch_spin.blockSignals(False)
                if hasattr(self, '_roof_overlay_pitch'):
                    if not (self._roof_overlay_pitch.hasFocus() and abs(self._roof_overlay_pitch.value() - float(pv)) < 1e-6):
                        self._roof_overlay_pitch.blockSignals(True)
                        self._roof_overlay_pitch.setValue(float(pv))
                        self._roof_overlay_pitch.blockSignals(False)
                label = f'{int(round(float(pv)))}/12'
                idx = self._prop_pitch.findText(label)
                if idx >= 0:
                    self._prop_pitch.setCurrentIndex(idx)
            finally:
                self._props_updating = False
            self._sync_roof_pitch_overlay()
            self._refresh_3d_if_open()

        def _a(it=item, pv=new_p):
            _write(it, pv)

        def _r(it=item, pv=old_p):
            _write(it, pv)

        _a()
        self._canvas._undo_stack.push(_PropCmd('Roof pitch', _a, _r))

    def _on_prop_roof_pitch_spin_changed(self, value: float):
        self._apply_roof_pitch_value(value)

    def _on_overlay_roof_pitch_changed(self, value: float):
        self._apply_roof_pitch_value(value)

    def _sync_roof_pitch_overlay(self):
        """Show and anchor the on-drawing pitch bar when a single RoofItem is selected."""
        ov = getattr(self, '_roof_pitch_overlay', None)
        if ov is None:
            return
        from items import RoofItem
        from roof_sections import section_display_name
        sel = self._canvas.scene().selectedItems()
        if len(sel) != 1 or not isinstance(sel[0], RoofItem):
            ov.setVisible(False)
            return
        item = sel[0]
        is_flat = (not getattr(item, 'dormer', False) and item.effective_style() == 'flat')
        self._roof_overlay_lbl.setText(section_display_name(item.effective_style()))
        self._roof_overlay_pitch.setVisible(not is_flat)
        if not is_flat:
            if not (self._roof_overlay_pitch.hasFocus() and abs(self._roof_overlay_pitch.value() - float(item.pitch)) < 1e-6):
                self._roof_overlay_pitch.blockSignals(True)
                self._roof_overlay_pitch.setValue(float(item.pitch))
                self._roof_overlay_pitch.blockSignals(False)
        ov.adjustSize()
        # Anchor near the top-center of the selected roof section in viewport coords
        r = item.rect()
        sc_pt = item.mapToScene(QPointF(r.center().x(), r.top()))
        vp_pt = self._canvas.mapFromScene(sc_pt)
        vp = self._canvas.viewport()
        x = max(6, min(vp.width() - ov.width() - 6, vp_pt.x() - ov.width() // 2))
        y = max(6, min(vp.height() - ov.height() - 6, vp_pt.y() - ov.height() - 8))
        ov.move(x, y)
        ov.setVisible(True)
        ov.raise_()
        self._sync_open_3d(reset=False)

    def _fill_prop_ridge(self, item):
        """Tudor walk gap: the Ridge row shows for an enclosed story-1 room."""
        from items import RoomItem as _R
        show = (isinstance(item, _R)
                and getattr(item, 'kind', None) not in ('Deck', 'Porch', 'Patio'))
        self._prop_room_ridge.blockSignals(True)
        i = self._prop_room_ridge.findData(getattr(item, 'ridge_dir', None) if show else None)
        self._prop_room_ridge.setCurrentIndex(i if i >= 0 else 0)
        self._prop_room_ridge.blockSignals(False)
        self._prop_room_ridge.setVisible(show)
        self._prop_room_ridge_lbl.setVisible(show)

    def _prop_commit_ridge(self, *_):
        """Tudor walk gap: set a room's ridge direction (one undo step; 3D goes stale)."""
        if self._props_updating:
            return
        from items import RoomItem as _R
        sel = self._canvas.scene().selectedItems()
        if len(sel) != 1 or not isinstance(sel[0], _R) or self._locked_edit_blocked(sel[0]):
            return
        item = sel[0]
        new = self._prop_room_ridge.currentData()
        old = getattr(item, 'ridge_dir', None)
        if new == old:
            return

        def _w(it, v):
            it.ridge_dir = v
            it.update()
            if self._canvas.scene().selectedItems() == [it]:
                self._fill_prop_ridge(it)

        _w(item, new)
        self._canvas._undo_stack.push(_PropCmd('Roof ridge', lambda it=item, v=new: _w(it, v),
                                               lambda it=item, v=old: _w(it, v)))
        self._sync_open_3d(reset=False)

    def _prop_commit_ceiling(self, *_):
        """Persist per-room ceiling_type (cathedral only written on save)."""
        if self._props_updating:
            return
        from items import RoomItem, CEILING_TYPE_DEFAULT
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], RoomItem):
            return
        item = items[0]
        text = (self._prop_ceiling.currentText() or 'Flat').strip().lower()
        new = 'cathedral' if text.startswith('cathedral') else 'flat'
        old = getattr(item, 'ceiling_type', CEILING_TYPE_DEFAULT) or 'flat'
        if old == new:
            return

        def _write(it, v):
            it.ceiling_type = v
            it.update()
            sel = self._canvas.scene().selectedItems()
            if len(sel) != 1 or sel[0] is not it:
                return
            self._props_updating = True
            try:
                self._prop_ceiling.setCurrentText(
                    'Cathedral' if v == 'cathedral' else 'Flat')
            finally:
                self._props_updating = False

        def _a(it=item, v=new):
            _write(it, v)

        def _r(it=item, v=old):
            _write(it, v)

        _a()
        self._canvas._undo_stack.push(_PropCmd('Ceiling', _a, _r))
        self._sync_open_3d(reset=False)

    def _fill_prop_elev(self, item):
        from items import RoomItem, RoofItem, WallItem
        if not isinstance(item, (RoomItem, WallItem, RoofItem)):
            self._prop_elev_frame.setVisible(False)
            return
        from items import parse_story, story_to_index
        story = parse_story(getattr(item, 'story', 1), 1)
        self._prop_story.setCurrentIndex(story_to_index(story))
        self._prop_room_preset_lbl.setVisible(False)
        self._prop_room_preset.setVisible(False)
        hint = self._upper_floor_hint(item) if not isinstance(item, RoofItem) else ''
        self._prop_floor_hint.setText(hint)
        self._prop_floor_hint.setVisible(bool(hint))
        if isinstance(item, RoomItem):
            self._prop_elev_lbl.setText('Floor:')
            self._prop_elev.setValue(float(item.elev_in or 0))
            # Room wall height (owner walk Dec 16): walls follow the room, Auto = building
            open_air = getattr(item, 'kind', None) in ('Deck', 'Porch', 'Patio')
            self._prop_elev_h_lbl.setText('Height:')
            self._prop_elev_h.set_limits(0.0, PROP_MAX_WALL_HEIGHT_IN, 'Room wall height')
            self._prop_elev_h.setValue(float(getattr(item, 'height_in', None) or 0))
            self._prop_h_row.setVisible(not open_air)
            self._prop_room_preset_lbl.setVisible(not open_air)
            self._prop_room_preset.setVisible(not open_air)
            self._fill_prop_room_preset(item)
            self._prop_ridge_row.setVisible(False)
            self._fill_prop_deck_height(item)
        elif isinstance(item, WallItem):
            self._prop_elev_lbl.setText('Base:')
            self._prop_elev.setValue(float(item.elev_in or 0))
            self._prop_elev_h_lbl.setText('Height:')
            self._prop_elev_h.set_limits(0.0, PROP_MAX_WALL_HEIGHT_IN, 'Wall height')
            self._prop_elev_h.setValue(float(item.height_in or 0))
            self._prop_h_row.setVisible(True)
            self._prop_ridge_row.setVisible(False)
            self._fill_prop_deck_height(None)
        else:
            self._prop_elev_lbl.setText('Plate:')
            self._prop_elev.setValue(float(item.plate_in or 0))
            self._prop_elev_h_lbl.setText('Peak:')
            self._prop_elev_h.set_limits(0.0, PROP_MAX_PEAK_IN, 'Roof peak')
            self._prop_elev_h.setValue(float(item.peak_in or 0))
            self._prop_ridge.setCurrentIndex(1 if item.ridge == 'x' else 0)
            span = item.rect().height() if item.ridge == 'x' else item.rect().width()
            at = 0.0 if item.ridge_at is None else float(item.ridge_at) * span
            self._prop_ridge_at.set_limits(
                0.0, max(1.0, span) * PROP_MAX_RIDGE_SPAN_FACTOR, 'Ridge position')
            self._prop_ridge_at.setValue(at)
            self._prop_overhang.setValue(float(item.overhang_in or 0))
            j = self._prop_roof_style.findData(getattr(item, 'roof_style', '') or '')
            self._prop_roof_style.blockSignals(True)
            self._prop_roof_style.setCurrentIndex(max(0, j))
            self._prop_roof_style.blockSignals(False)
            self._prop_roof_dormer.blockSignals(True)
            self._prop_roof_dormer.setChecked(bool(getattr(item, 'dormer', False)))
            self._prop_roof_dormer.blockSignals(False)
            self._prop_h_row.setVisible(True)
            self._prop_ridge_row.setVisible(True)
            self._fill_prop_deck_height(None)
        self._prop_elev_frame.setVisible(True)

    def _set_deck_height_field_error(self, msg: str | None):
        box = getattr(self, '_prop_deck_height', None)
        if box is None:
            return
        if msg:
            box.setStyleSheet('QLineEdit { border: 2px solid #c04040; }')
            status = getattr(self, '_status', None)
            if status is not None:
                status.showMessage(msg)
            return
        box.setStyleSheet('')
        status = getattr(self, '_status', None)
        if status is not None:
            cur = status.currentMessage() or ''
            if (cur.startswith('Cannot read deck height')
                    or cur.startswith('over 20 ft')
                    or cur.startswith('Porch height "')):
                status.clearMessage()


    def _fill_prop_kind(self, item):
        from items import RoomItem
        if not hasattr(self, '_prop_kind'):
            return
        import takeoff_rules as dd
        show = isinstance(item, RoomItem)
        self._prop_kind_lbl.setVisible(show)
        self._prop_kind.setVisible(show)
        k = dd.effective_kind(item.to_dict()) if show else 'Room'
        self._prop_kind.blockSignals(True)
        self._prop_kind.setCurrentText(k)
        self._prop_kind.blockSignals(False)
        # option rows only for a saved Deck / Porch Kind (a name-only legacy deck has no options)
        deckish = show and getattr(item, 'kind', None) in ('Deck', 'Porch')
        cov = getattr(self, '_prop_deck_cover', None)
        if cov is not None:
            self._prop_deck_cover_lbl.setVisible(deckish)
            cov.setVisible(deckish)
            self._fill_prop_deck_cover(item if deckish else None)
        for key, (lbl, c) in self._prop_deck_opts.items():
            lbl.setVisible(deckish)
            c.setVisible(deckish)
            v = getattr(item, key, None) if show else None
            c.blockSignals(True)
            c.setCurrentText(str(int(v)) if key == 'joist_spacing' and v else (str(v) if v else c.itemText(0)))
            c.blockSignals(False)

    def _room_cover_cfg(self, item):
        """H-plan walk bug 4: the cover a deck / porch room shows and gets in 3D and the
        estimate: its own cover when it has one, else the plan-wide Deck cover."""
        from items import room_deck_cover
        own = room_deck_cover(getattr(item, 'deck_cover', None)) if item is not None else None
        if own is not None:
            return own
        return {'style': self._deck_opt('cover'), 'roofing': self._deck_opt('cover_roofing'),
                'pitch': float(self._deck_opt('cover_pitch'))}

    def _fill_prop_deck_cover(self, item=None):
        cov = getattr(self, '_prop_deck_cover', None)
        if cov is None:
            return
        import deck_cover as _dcv
        # H-plan walk bug 4: the field shows the selected deck / porch's own cover (a Deck
        # cover set on the deck showed up on the porch: one plan-wide value for both).
        if item is None or getattr(item, 'kind', None) not in ('Deck', 'Porch'):
            item = self._prop_selected_deckish()
        cfg = self._room_cover_cfg(item)
        cov.blockSignals(True)
        cov.setCurrentIndex(_dcv.choice_index(cfg['style'], cfg['roofing']))
        cov.blockSignals(False)

    def _deckish_room_count(self):
        from items import RoomItem
        return sum(1 for r in self._canvas.scene().items()
                   if isinstance(r, RoomItem) and getattr(r, 'kind', None) in ('Deck', 'Porch')
                   and not getattr(r, '_plan_ghost', False))

    def _prop_selected_deckish(self):
        item = self._prop_selected_room()
        if item is not None and getattr(item, 'kind', None) in ('Deck', 'Porch'):
            return item
        return None

    def _prop_commit_deck_cover(self, index):
        """Properties > Cover on a selected Deck / Porch sets that room's own cover (one
        undo step) when the plan has more than one deck / porch, so a cover picked on the
        deck no longer shows up on the porch. With one deck / porch (or none selected) it is
        the plan-wide Deck cover as before (the right-click Deck cover menu stays plan-wide)."""
        import deck_cover as _dcv
        from items import room_deck_cover
        item = self._prop_selected_deckish()
        if item is None or (room_deck_cover(getattr(item, 'deck_cover', None)) is None
                            and self._deckish_room_count() <= 1):
            self._set_deck_opts(**_dcv.choice_kw(index))
            return
        kw = _dcv.choice_kw(index)
        cur = self._room_cover_cfg(item)
        new = _dcv.norm({'style': kw['cover'], 'roofing': kw.get('cover_roofing', cur['roofing']),
                         'pitch': cur['pitch']})
        if room_deck_cover(getattr(item, 'deck_cover', None)) == new:
            return
        self._prop_set_room_attr(item, 'deck_cover', new, 'Cover')
        self._est_on_materials_option_edited()
        self._refresh_3d_from_plan(throttle=False, force=True)
        self._fill_prop_deck_cover()

    def _add_deck_cover_menu(self, menu):
        """Plan right-click: Deck cover submenu (same choices and data as the 3D menu)."""
        import deck_cover as _dcv
        # Parented QMenu objects, kept on the menu: PySide can drop a bare addMenu(str) wrapper.
        sub = QMenu('Deck cover (awning / pergola)', menu)
        menu.addMenu(sub)
        menu._deck_cover_sub = sub
        self._fill_deck_cover_menu(sub)
        return sub

    def _fill_deck_cover_menu(self, sub):
        import deck_cover as _dcv
        sub.clear()
        cur = _dcv.choice_index(self._deck_opt('cover'), self._deck_opt('cover_roofing'))
        for i, (label, _st, _rf) in enumerate(_dcv.CHOICES):
            a = sub.addAction(label)
            a.setCheckable(True)
            a.setChecked(i == cur)
            a.triggered.connect(lambda _v=False, k=_dcv.choice_kw(i): self._set_deck_opts(**k))
        pm = QMenu('Awning pitch', sub)
        sub.addMenu(pm)
        sub._pitch_sub = pm
        for pv in _dcv.PITCHES:
            a = pm.addAction(f'{pv:g} in 12')
            a.setCheckable(True)
            a.setChecked(abs(float(self._deck_opt('cover_pitch')) - pv) < 1e-6)
            a.triggered.connect(lambda _v=False, p=pv: self._set_deck_opts(cover_pitch=p))
        pm.setEnabled(self._deck_opt('cover') == 'awning')
        return sub

    def _prop_selected_room(self):
        from items import RoomItem
        items = self._canvas.scene().selectedItems()
        if len(items) == 1 and isinstance(items[0], RoomItem):
            return items[0]
        return None

    def _prop_selected_roofs(self):
        from items import RoofItem
        return [i for i in self._canvas.scene().selectedItems() if isinstance(i, RoofItem)]

    def _set_items_attr(self, items, key, value, name):
        """One undo step setting key on every item (Cape Cod walk: roof style, dormer,
        window type)."""
        items = [i for i in items if getattr(i, key, None) != value]
        if not items:
            return False
        olds = [(i, getattr(i, key, None)) for i in items]

        def _apply(pairs):
            for it, v in pairs:
                setattr(it, key, v)
                it.update()
            sel = self._canvas.scene().selectedItems()
            if len(sel) == 1:
                self._on_selection_changed(sel)

        new_pairs = [(i, value) for i in items]
        _apply(new_pairs)
        self._canvas._undo_stack.push(_PropCmd(name, lambda p=new_pairs: _apply(p),
                                               lambda p=olds: _apply(p)))
        self._sync_open_3d(reset=False)
        return True

    def _set_roof_piece_attr(self, roofs, key, value, name):
        if getattr(self, '_props_updating', False):
            return False
        return self._set_items_attr(roofs, key, value, name)

    def _act_roof_style_pick(self, key):
        """Cape Cod walk want 1 (House toolbar / plan menu Roof style): the selected
        roof pieces get the style; with no roof piece selected it is the building's."""
        roofs = self._prop_selected_roofs()
        if roofs:
            self._set_items_attr(roofs, 'roof_style', key or '', 'Roof style')
            self._status.showMessage(
                f'Roof style {key or "same as building"} on {len(roofs)} roof piece(s).', 6000)
            return True
        if key:
            self._set_plan_roof_style(key)
            n = self._clear_piece_roof_styles()
            self._status.showMessage(
                f'Building roof style: {key}.'
                + (f' {n} roof piece(s) now follow it.' if n else ''), 6000)
            return True
        return False

    def _clear_piece_roof_styles(self) -> int:
        """Barndo walk bug 1: a building roof style picked with no roof piece selected
        (House toolbar, plan right-click, Building properties) is the whole building's:
        drawn pieces that carried their own style go back to Same as building (one undo
        step), so the plan and 3D both show the pick. Dormers keep their own style."""
        try:
            pcs = [it for it in self._canvas.scene().items()
                   if getattr(it, 'item_type', None) == 'roof'
                   and not getattr(it, 'dormer', False)
                   and getattr(it, 'roof_style', '')]
        except RuntimeError:
            return 0
        if not pcs:
            return 0
        self._set_items_attr(pcs, 'roof_style', '', 'Roof style')
        return len(pcs)

    def _fill_roof_style_menu(self, sub):
        sub.clear()
        roofs = self._prop_selected_roofs()
        cur = (getattr(roofs[0], 'roof_style', '') if roofs else self._plan_roof_style())
        if roofs:
            a = sub.addAction('Same as building')
            a.setCheckable(True)
            a.setChecked(not cur)
            a.triggered.connect(lambda _v=False: self._act_roof_style_pick(''))
        for k, lab in ROOF_STYLE_CHOICES:
            a = sub.addAction(lab)
            a.setCheckable(True)
            a.setChecked(cur == k)
            a.triggered.connect(lambda _v=False, k=k: self._act_roof_style_pick(k))
        sub.addSeparator()
        sub.addAction('Dormer tool (drag on a roof)', self._act_dormer_tool)

    def _act_dormer_tool(self):
        """Cape Cod walk want 5: the Roof tool drawing dormers. Drag a small rectangle
        on a roof with its front on the eave side; 3D builds the dormer on that roof."""
        self._set_tool(TOOL_ROOF)
        self._canvas._roof_dormer = True
        self._status.showMessage(
            'Dormer: drag a rectangle on the roof, front edge on the eave side. 3D builds '
            'a gable dormer with a window on that roof. Esc ends the tool.', 8000)

    def _prop_set_room_attr(self, item, key, new, name):
        old = getattr(item, key, None)
        if old == new:
            return

        def _a(it=item, v=new):
            setattr(it, key, v)
            it.update()

        def _r(it=item, v=old):
            setattr(it, key, v)
            it.update()
        _a()
        self._canvas._undo_stack.push(_PropCmd(name, _a, _r))
        self._fill_prop_deck_height(item)

    def _prop_commit_kind(self):
        item = self._prop_selected_room()
        if item is None or getattr(self, '_props_updating', False):
            return
        kind = self._prop_kind.currentText()
        if kind == 'Garage':
            self._prop_set_room_garage(item)
            return
        self._prop_set_room_attr(item, 'kind', kind, 'Kind')

    def _prop_set_room_garage(self, item):
        """Cape Cod walk want 3: Kind Garage. One undo step sets the Kind, the garage wall
        height (10 ft default) when the room has none, and the name Garage when it has none."""
        old = (getattr(item, 'kind', None), getattr(item, 'height_in', None), item.label)
        new_h = old[1] if old[1] else float(GARAGE_DEFAULT_FT * 12)
        new_label = item.label if (item.label or '').strip() else 'Garage'
        new = ('Garage', new_h, new_label)
        if new == old:
            return

        def _w(it, st):
            it.kind, it.height_in, it.label = st
            it.update()
            sel = self._canvas.scene().selectedItems()
            if len(sel) == 1 and sel[0] is it:
                self._on_selection_changed(sel)

        _w(item, new)
        self._canvas._undo_stack.push(_PropCmd('Kind', lambda it=item, st=new: _w(it, st),
                                               lambda it=item, st=old: _w(it, st)))
        self._sync_open_3d(reset=False)

    def _prop_commit_deck_opt(self, key):
        item = self._prop_selected_room()
        if item is None:
            return
        v = self._prop_deck_opts[key][1].currentText()
        if key == 'joist_spacing':
            v = float(v)
        self._prop_set_room_attr(item, key, v, key)
        if key in ('decking', 'joist_spacing', 'joist_dir', 'decking_dir', 'attachment'):
            self._canvas._deck_tool_opts = dict(getattr(self._canvas, '_deck_tool_opts', None) or {},
                                                **{key: v})

    def _fill_prop_deck_height(self, item):
        from items import RoomItem, is_deck_or_porch_label, _ft
        self._fill_prop_kind(item)          # Kind combo and the Deck / Porch option rows
        kind = getattr(item, 'kind', None)
        show = isinstance(item, RoomItem) and (
            kind in ('Deck', 'Porch')
            or (kind is None and (
                is_deck_or_porch_label(getattr(item, 'label', ''))
                or getattr(item, 'deck_height_in', None) is not None)))
        self._prop_deck_height_lbl.setVisible(show)
        self._prop_deck_height.setVisible(show)
        if not show:
            self._set_deck_height_field_error(None)
            return
        self._set_deck_height_field_error(None)
        inches = getattr(item, 'deck_height_in', None)
        self._prop_deck_height.blockSignals(True)
        if inches is None and kind in ('Deck', 'Porch'):
            # Kind decks are designed at the default height; show it, not a blank.
            from takeoff_rules import DECK_DEFAULT_HEIGHT_IN
            self._prop_deck_height.setText(_ft(DECK_DEFAULT_HEIGHT_IN / 12.0))
        elif inches is None:
            self._prop_deck_height.clear()
        else:
            self._prop_deck_height.setText(_ft(float(inches) / 12.0))
        self._prop_deck_height.blockSignals(False)

    def _prop_deck_height_value(self):
        inches, _err = parse_deck_height_in(self._prop_deck_height.text())
        return inches

    def _prop_commit_deck_height(self):
        if getattr(self, '_props_updating', False):
            return
        from items import RoomItem
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], RoomItem):
            return
        item = items[0]
        new, err = parse_deck_height_in(self._prop_deck_height.text())
        self._set_deck_height_field_error(err)
        if err:
            # Leave the stored value alone. Keep the typed text and the
            # red border so the operator can fix it; do not push undo.
            return
        old = getattr(item, 'deck_height_in', None)
        if old is None and new is not None and getattr(item, 'kind', None) in ('Deck', 'Porch'):
            from takeoff_rules import DECK_DEFAULT_HEIGHT_IN
            if abs(float(new) - DECK_DEFAULT_HEIGHT_IN) < 0.01:
                new = None              # the shown default, not an edit: no undo step
        if old == new or (old is None and new is None):
            if not err:
                self._props_updating = True
                try:
                    self._fill_prop_deck_height(item)
                finally:
                    self._props_updating = False
            return
        if old is not None and new is not None and abs(float(old) - float(new)) < 0.01:
            self._props_updating = True
            try:
                self._fill_prop_deck_height(item)
            finally:
                self._props_updating = False
            return

        def _a(it=item, v=new):
            it.deck_height_in = v
            it.update()

        def _r(it=item, v=old):
            it.deck_height_in = v
            it.update()

        _a()
        self._canvas._undo_stack.push(_PropCmd('Deck height', _a, _r))
        if hasattr(item, 'info_str'):
            self._prop_info.setText(item.info_str())
        self._props_updating = True
        try:
            self._fill_prop_deck_height(item)
        finally:
            self._props_updating = False
        if new is not None and float(new) < 0.5:
            # S5: 0 is allowed (at grade) but says what it does.
            self._status.showMessage(
                'Deck height 0: the surface is at grade, so no raised framing, stairs or '
                'guard are built. Enter a height above 0 for a raised deck.', 10000)

    def _refresh_properties_after_edit(self, *_):
        """Refresh the Properties panel after an undoable edit (handle drag)."""
        if self._props_updating:
            return
        if not hasattr(self, '_canvas'):
            return
        items = self._canvas.scene().selectedItems()
        if items:
            self._on_selection_changed(items)

    def _fill_prop_room_preset(self, item):
        c = self._prop_room_preset
        h = getattr(item, 'height_in', None)
        idx = 0
        if not h:
            idx = 1
        elif _room_item_is_garage(item):
            # Cape Cod walk bug 1: only a garage room shows a Garage preset. A living
            # room typed at 9 ft is a 9 ft room (Custom / as typed), not "Garage 9 ft".
            j = c.findData(float(h))
            idx = j if j >= 2 else 0
        c.blockSignals(True)
        c.setCurrentIndex(idx)
        c.blockSignals(False)

    def _prop_commit_room_preset(self):
        """Walls preset on a Room: Garage 9-15 ft (10 ft default) or the building walls.
        One undo step; a room with no name is named Garage."""
        item = self._prop_selected_room()
        data = self._prop_room_preset.currentData()
        if item is None or data is None:
            return
        new_h = float(data) if data else None
        old = (getattr(item, 'height_in', None), item.label)
        new_label = item.label
        if new_h and not (item.label or '').strip():
            new_label = 'Garage'
        new = (new_h, new_label)
        if new == old:
            return

        def _w(it, st):
            it.height_in, it.label = st
            it.update()
            sel = self._canvas.scene().selectedItems()
            if len(sel) == 1 and sel[0] is it:
                self._on_selection_changed(sel)

        def _a(it=item, st=new):
            _w(it, st)

        def _r(it=item, st=old):
            _w(it, st)
        _a()
        self._canvas._undo_stack.push(_PropCmd('Room walls', _a, _r))
        self._sync_open_3d(reset=False)

    def _prop_commit_elev(self, *_):
        # WallItem is a line, not a rect. Calling item.rect() here raised
        # AttributeError inside the combo's currentIndexChanged slot;
        # Python 3.14 + PyQt6 then abort in Qt6Core (0xc0000409).
        if self._props_updating:
            return
        try:
            self._queue_prop_commit_elev()
        except Exception:
            import traceback
            traceback.print_exc()

    def _queue_prop_commit_elev(self):
        from items import RoomItem, RoofItem, WallItem, parse_story, index_to_story
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], (RoomItem, WallItem, RoofItem)):
            return
        item = items[0]
        old = (
            parse_story(getattr(item, 'story', 1), 1),
            getattr(item, 'elev_in', None),
            getattr(item, 'height_in', None),
            getattr(item, 'plate_in', None),
            getattr(item, 'peak_in', None),
            getattr(item, 'ridge', 'y'),
            getattr(item, 'ridge_at', None),
            getattr(item, 'overhang_in', None),
        )
        story = index_to_story(self._prop_story.currentIndex())
        elev = self._prop_elev.value()
        height = self._prop_elev_h.value()
        if isinstance(item, RoofItem):
            ridge = 'x' if self._prop_ridge.currentIndex() == 1 else 'y'
            span = item.rect().height() if ridge == 'x' else item.rect().width()
            at_in = self._prop_ridge_at.value()
            ridge_at = None if at_in < 1.0 or span < 1.0 else at_in / span
            if ridge_at is not None and 0.0 <= ridge_at <= 1.0:
                ridge_at = min(0.92, max(0.08, ridge_at))
            overhang = self._prop_overhang.value()
            new = (
                story, None, None,
                elev if elev > 1.0 else None,
                height if height > 1.0 else None,
                ridge,
                ridge_at,
                overhang if overhang > 0.5 else None,
            )
        elif isinstance(item, WallItem):
            new = (
                story,
                elev if elev > 0.5 or story != 1 else None,
                height if height > 1.0 else None,
                None, None, 'y', None, None,
            )
        else:
            new = (
                story,
                elev if elev > 0.5 or story != 1 else None,
                height if height > 1.0 else None,      # room wall height (None = building)
                None, None, 'y', None, None,
            )
        # Colonial walk bug 2: on an upper floor, 0 / Auto / an empty Floor box goes back
        # to Auto (stands on the room below) instead of a typed 0 in; a new height typed
        # is a typed (fixed) floor. Room and wall only.
        old_auto = getattr(item, '_elev_auto', None)
        new_auto = old_auto
        if not isinstance(item, RoofItem):
            if story >= 2 and elev < 0.5:
                new_auto = True
                if new[1] is not None and new[1] < 0.5:
                    new = (new[0], None) + tuple(new[2:])
            elif story >= 2:
                own = getattr(item, 'elev_in', None)
                if own is None or abs(float(own) - float(elev)) > 0.5 or old[0] != story:
                    new_auto = False
            else:
                new_auto = None
        if new == old and new_auto == old_auto:
            return
        # Lake house walk carry-over 1: rooms / walls on the floor above that stand on
        # this room (Auto) move with its new top (a 9 ft Living lifts the 2nd floor to 9 ft).
        ups = self._upper_floor_restack(item, new) if isinstance(item, RoomItem) else []

        def _write(it, state):
            (st, ev, ht, plate, peak, rd, at, oh) = state
            it.story = st
            if hasattr(it, 'elev_in'):
                it.elev_in = ev
            if hasattr(it, 'height_in'):
                it.height_in = ht
            if hasattr(it, 'plate_in'):
                it.plate_in = plate
            if hasattr(it, 'peak_in'):
                it.peak_in = peak
            if hasattr(it, 'ridge'):
                it.ridge = rd or 'y'
                it._ridge_saved = True     # set in the panel: saved, 'y' too
            if hasattr(it, 'ridge_at'):
                it.ridge_at = at
            if hasattr(it, 'overhang_in'):
                it.overhang_in = oh
            it.update()
            sel = self._canvas.scene().selectedItems()
            if len(sel) == 1 and sel[0] is it:
                self._props_updating = True
                try:
                    self._prop_info.setText(it.info_str())
                finally:
                    self._props_updating = False

        def _a(it=item, state=new, au=new_auto):
            it._elev_auto = au
            _write(it, state)
            for u, _oz, nz in ups:
                u.elev_in = nz
                u.update()
            self._resync_auto_upper_floors()

        def _r(it=item, state=old, au=old_auto):
            it._elev_auto = au
            _write(it, state)
            for u, oz, _nz in ups:
                u.elev_in = oz
                u.update()
            self._resync_auto_upper_floors()

        def _apply():
            try:
                if item.scene() is None:
                    return
                _a()
                self._canvas._undo_stack.push(_PropCmd('Elevation', _a, _r))
                self._sync_open_3d(reset=False)
            except Exception:
                import traceback
                traceback.print_exc()

        # Leave the combo's currentIndexChanged stack before mutating
        # the item or rebuilding 3D (cq-r3 A).
        QTimer.singleShot(0, _apply)

    def _set_size_fields_inches(self, opening):
        """Tudor walk bug 4: a door / window / cased opening is sized in inches, like its
        Sill: a bare 36 in W is 36 in (3'-0"), never 36 ft. Rooms, roofs and the rest keep
        the feet default (View > Bare numbers are inches)."""
        for box, what in ((self._prop_w, 'Width'), (self._prop_h, 'Height')):
            box._bare_inches = bool(opening)
            if opening:
                box.setToolTip(f'{what} in inches (36 = 3\'-0"); type 3\' for feet. '
                               'It has to fit its wall.')
            else:
                box.setToolTip('')

    def _opening_run_in(self, item):
        """Inches of wall the opening can use: its host wall's length, else the
        Room-tool room edge it sits on. None off a wall (items.opening_run_in, shared
        with the Door / Window tools' first placement)."""
        from items import opening_run_in
        return opening_run_in(item, self._canvas.scene().items())

    def _opening_fit_problem(self, item, new_w, kind='Door'):
        """Why a typed opening width cannot be used ('' when it fits)."""
        from items import _ft
        from items import opening_fit_text
        run = self._opening_run_in(item)
        if run is not None and new_w > run + 0.5:
            # Victorian walk bug 4: name the wall it does not fit, not the 20 ft cap
            return opening_fit_text(kind, new_w, run) + '; the width was not changed.'
        if new_w > OPENING_MAX_W_IN + 1e-6:
            return (f'{kind} width {_ft(new_w / 12.0)} is more than {_ft(OPENING_MAX_W_IN / 12.0)}. '
                    'Type inches (36 = 3\'-0") or feet with a mark (3\').')
        return ''

    def _refuse_opening_size(self, problem, ow, oh):
        self._props_updating = True
        try:
            self._prop_w.setValue(ow)
            self._prop_h.setValue(oh)
        finally:
            self._props_updating = False
        try:
            from rulers import mark_length_field
            mark_length_field(self._prop_w, False, self._prop_w.text(), problem)
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._refuse_opening_size')
        self._status.showMessage(problem, 9000)

    def _prop_commit_wh(self):
        if self._props_updating:
            return
        from items    import RoomItem, RoofItem, ShapeItem, DoorItem as _DoorItem, CasedOpeningItem as _CasedItem, WindowItem as _WinItem, PostItem as _PostItem, JoistFillItem as _JoistItem
        from fixtures import FixtureItem as _FixItem
        items = self._canvas.scene().selectedItems()
        if len(items) != 1:
            return
        item = items[0]
        if self._locked_edit_blocked(item):
            return
        nw, nh = self._prop_w.value(), self._prop_h.value()
        if isinstance(item, (RoomItem, RoofItem)):
            r = item.rect()
            ow, oh = r.width(), r.height()
            if ow != nw or oh != nh:
                def _a(item=item, nw=nw, nh=nh): item.setRect(0, 0, nw, nh); item.update()
                def _r(item=item, ow=ow, oh=oh): item.setRect(0, 0, ow, oh); item.update()
                _a()  # apply immediately
                self._canvas._undo_stack.push(_PropCmd('Resize', _a, _r))
        elif isinstance(item, ShapeItem):
            ow, oh = item.w, item.h
            if ow != nw or oh != nh:
                def _a(item=item, nw=nw, nh=nh): item.w = nw; item.h = nh; item.update()
                def _r(item=item, ow=ow, oh=oh): item.w = ow; item.h = oh; item.update()
                _a()  # apply immediately
                self._canvas._undo_stack.push(_PropCmd('Resize', _a, _r))
        elif isinstance(item, _FixItem):
            ow, oh = item._w, item._h
            if ow != nw or oh != nh:
                def _a(item=item, nw=nw, nh=nh):
                    item.prepareGeometryChange()
                    item._w = nw; item._h = nh
                    item._update_transform_origin()
                    item.update()
                def _r(item=item, ow=ow, oh=oh):
                    item.prepareGeometryChange()
                    item._w = ow; item._h = oh
                    item._update_transform_origin()
                    item.update()
                _a()  # apply immediately
                self._canvas._undo_stack.push(_PropCmd('Resize', _a, _r))
        elif isinstance(item, _DoorItem):
            ow, oh = item.door_width, item.door_height
            prob = self._opening_fit_problem(item, nw, 'Door') if abs(nw - ow) > 1e-6 else ''
            if prob:
                self._refuse_opening_size(prob, ow, oh)       # Tudor walk bug 4
                return
            if ow != nw or oh != nh:
                host = item.host_state()
                def _a(it=item, nw=nw, nh=nh):
                    it.prepareGeometryChange(); it.door_width = nw; it.door_height = nh; it.update()
                    if it.wall_id:
                        it.refresh_host_from_pose(); it.apply_host_pose()
                def _r(it=item, ow=ow, oh=oh, hs=host):
                    it.prepareGeometryChange(); it.door_width = ow; it.door_height = oh; it.update()
                    it.restore_host_state(hs)
                _a()
                self._canvas._undo_stack.push(_PropCmd('Resize door', _a, _r))
        elif isinstance(item, _CasedItem):
            from items import clamp_cased_width
            nw = clamp_cased_width(nw)
            ow = item.width_in
            if ow != nw:
                def _a(it=item, nw=nw):
                    it.prepareGeometryChange(); it.width_in = nw; it._refresh_host_walls(); it.update()
                def _r(it=item, ow=ow):
                    it.prepareGeometryChange(); it.width_in = ow; it._refresh_host_walls(); it.update()
                _a()
                self._canvas._undo_stack.push(_PropCmd('Resize cased opening', _a, _r))
                self._prop_w.blockSignals(True)
                self._prop_w.setValue(nw)
                self._prop_w.blockSignals(False)
        elif isinstance(item, _WinItem):
            import math as _mw
            old_len = _mw.hypot(item.dx, item.dy)
            oh = item.win_height
            prob = (self._opening_fit_problem(item, nw, 'Window')
                    if abs(old_len - nw) > 1e-6 else '')
            if prob:
                self._refuse_opening_size(prob, old_len, oh)  # Tudor walk bug 4
                return
            if abs(old_len - nw) > 1e-6 or oh != nh:
                if old_len < 0.1:
                    ndx, ndy = nw, 0.0
                else:
                    ndx, ndy = item.dx / old_len * nw, item.dy / old_len * nw
                odx, ody = item.dx, item.dy
                host = item.host_state()
                def _a(it=item, dx=ndx, dy=ndy, h=nh):
                    it.prepareGeometryChange(); it.dx = dx; it.dy = dy; it.win_height = h; it.update()
                    if it.wall_id:
                        it.refresh_host_from_pose(); it.apply_host_pose()
                def _r(it=item, dx=odx, dy=ody, h=oh, hs=host):
                    it.prepareGeometryChange(); it.dx = dx; it.dy = dy; it.win_height = h; it.update()
                    it.restore_host_state(hs)
                _a()
                self._canvas._undo_stack.push(_PropCmd('Resize window', _a, _r))
        elif isinstance(item, _PostItem):
            old = float(item.post_size)
            if abs(nw - old) > 1e-6:
                new = max(1.5, float(nw))
            elif abs(nh - old) > 1e-6:
                new = max(1.5, float(nh))
            else:
                new = old
            if abs(new - old) > 1e-6:
                def _a(it=item, sz=new):
                    it.prepareGeometryChange(); it.post_size = sz; it.update()
                def _r(it=item, sz=old):
                    it.prepareGeometryChange(); it.post_size = sz; it.update()
                _a()
                self._canvas._undo_stack.push(_PropCmd('Resize post', _a, _r))
                self._props_updating = True
                self._prop_w.setValue(new)
                self._prop_h.setValue(new)
                self._props_updating = False
        elif isinstance(item, _JoistItem):
            ow, oh = float(item.w), float(item.h)
            if ow != nw or oh != nh:
                def _a(it=item, nw=nw, nh=nh):
                    it.prepareGeometryChange(); it.w = max(1.5, float(nw)); it.h = max(1.5, float(nh)); it.update()
                def _r(it=item, ow=ow, oh=oh):
                    it.prepareGeometryChange(); it.w = ow; it.h = oh; it.update()
                _a()
                self._canvas._undo_stack.push(_PropCmd('Resize joist fill', _a, _r))
        if hasattr(item, 'info_str'):
            self._prop_info.setText(item.info_str())

    def _prop_commit_text(self):
        if self._props_updating:
            return
        from items import TextItem
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], TextItem):
            return
        item     = items[0]
        old_text = item.text
        new_text = self._prop_text_edit.text()
        if old_text != new_text:
            def _a(item=item, t=new_text): item.text = t; item.update()
            def _r(item=item, t=old_text): item.text = t; item.update()
            _a()  # apply immediately
            self._canvas._undo_stack.push(_PropCmd('Edit Text', _a, _r))

    def _prop_commit_font(self):
        if self._props_updating:
            return
        from items import TextItem
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], TextItem):
            return
        item     = items[0]
        old_size = item.font_size
        new_size = int(self._prop_font_size.value())
        if old_size != new_size:
            def _a(item=item, s=new_size): item.font_size = s; item.update()
            def _r(item=item, s=old_size): item.font_size = s; item.update()
            _a()  # apply immediately
            self._canvas._undo_stack.push(_PropCmd('Font Size', _a, _r))

    # ── helpers ───────────────────────────────────────────────────────────────

    def _prop_plan_undo(self, which='undo'):
        """Colonial walk bug 11: undo / redo the plan from a Properties box and show the
        selection's values again."""
        st = self._canvas._undo_stack
        if which == 'redo':
            if st.canRedo():
                st.redo()
        elif st.canUndo():
            st.undo()
        try:
            self._on_selection_changed(self._canvas.scene().selectedItems())
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._prop_plan_undo')

    def _opening_host_angle(self, item):
        """Colonial walk carry-over 1: ('wall' | 'edge', angle of the wall or Room-tool room
        edge a door / window sits on, in degrees) or None for a free opening."""
        import math as _m
        from items import DoorItem as _D, WindowItem as _W
        if not isinstance(item, (_D, _W)):
            return None
        if getattr(item, 'wall_id', None):
            wall = item.host_wall() if hasattr(item, 'host_wall') else None
            if wall is not None:
                try:
                    return 'wall', float(wall.host_geom().angle_deg)
                except Exception:
                    _crash_log.note_swallowed('mainwindow.MainWindow._opening_host_angle')
            return 'wall', float(item._host_angle())
        try:
            if isinstance(item, _D):
                mid = item.mapToScene(float(item.door_width) / 2.0, 0.0)
            else:
                mid = item.mapToScene(float(item.dx) / 2.0, float(item.dy) / 2.0)
            from items import parse_story as _ps
            hit = self._canvas._nearest_room_edge_hit(mid, 3.0, _ps(getattr(item, 'story', 1), 1))
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._opening_host_angle')
            hit = None
        if hit is None or len(hit) < 9 or hit[8] is None:
            return None
        return 'edge', _m.degrees(_m.atan2(hit[3], hit[2]))

    @staticmethod
    def _opening_angle(item):
        import math as _m
        from items import WindowItem as _W
        if isinstance(item, _W):
            return _m.degrees(_m.atan2(item.dy, item.dx))
        return float(item.rotation())

    def _ask_detach_to_rotate(self, item, angle, flip):
        """Colonial walk carry-over 1: True when the owner wants the opening off its wall
        and turned to angle. QMessageBox.question so tests and headless runs can answer it."""
        from items import DoorItem as _D
        kind = 'door' if isinstance(item, _D) else 'window'
        r = QMessageBox.question(
            self, 'Turn off the wall?',
            f'This {kind} sits on a wall and lines up with it.\n\n'
            f'Type {flip:g}° to turn it around on the wall (a half turn, 180°: it stays '
            f'where it is and faces the other way).\n\n'
            f'Detach it from the wall and turn it to {angle:g}°?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        return r == QMessageBox.StandardButton.Yes

    def _prop_commit_rotation(self):
        # A-frame walk bug 1: the Detach question steals focus from the Angle box, and
        # that focus-out fires editingFinished again while the first question is still
        # open, so one Enter asked twice (No had to be clicked twice). One at a time.
        if self._props_updating or getattr(self, '_rotation_committing', False):
            return
        self._rotation_committing = True
        try:
            self._prop_commit_rotation_once()
        finally:
            self._rotation_committing = False

    def _prop_commit_rotation_once(self):
        import math as _math
        from items    import DoorItem as _DoorItem, WindowItem as _WinItem, CasedOpeningItem as _CasedItem
        from fixtures import FixtureItem as _FixItem
        items = self._canvas.scene().selectedItems()
        if len(items) != 1:
            return
        item  = items[0]
        if self._locked_edit_blocked(item):
            return
        angle = float(self._prop_rotation.value())
        host = self._opening_host_angle(item)
        if host is not None:
            # Colonial walk carry-over 1 / bug 4: a door or window on a wall or a Room-tool
            # room edge never silently leaves it. A half turn flips it in place (same
            # stretch of wall, faces the other way, one undo step); any other angle asks
            # to Detach and turns it about its own centre (no 2.5 ft slide).
            cur = self._opening_angle(item)
            turn = (angle - cur) % 360.0
            if min(turn, 360.0 - turn) < 1.0:
                self._show_opening_angle(item)
                return
            if abs(turn - 180.0) < 1.0:
                self._turn_opening_on_host(item, host[0])
                self._show_opening_angle(item)
                return
            flip = round(((cur + 180.0) + 180.0) % 360.0 - 180.0, 1)
            if flip == -180.0:
                flip = 180.0
            if self._ask_detach_to_rotate(item, angle, flip):
                self._detach_and_rotate(item, angle)
            elif hasattr(self, '_status'):
                self._status.showMessage(
                    f'Kept on its wall. It follows the wall: {flip:g}° (a 180° half turn) turns '
                    'it around in place; Detach it from the wall to turn it to another angle.',
                    10000)
            self._show_opening_angle(item)
            return
        if isinstance(item, (_DoorItem, _FixItem, _CasedItem)):
            old = item.rotation()
            if old != angle:
                def _a(it=item, a=angle): it.setRotation(a)
                def _r(it=item, a=old):   it.setRotation(a)
                _a()
                self._canvas._undo_stack.push(_PropCmd('Rotate', _a, _r))
        elif isinstance(item, _WinItem):
            old_dx, old_dy = item.dx, item.dy
            L = _math.hypot(old_dx, old_dy)
            if L < 0.1:
                return
            new_dx = L * _math.cos(_math.radians(angle))
            new_dy = L * _math.sin(_math.radians(angle))
            if (old_dx, old_dy) != (new_dx, new_dy):
                def _a(it=item, dx=new_dx, dy=new_dy):
                    it.prepareGeometryChange(); it.dx = dx; it.dy = dy; it.update()
                def _r(it=item, dx=old_dx, dy=old_dy):
                    it.prepareGeometryChange(); it.dx = dx; it.dy = dy; it.update()
                _a()
                self._canvas._undo_stack.push(_PropCmd('Rotate', _a, _r))

    def _show_opening_angle(self, item):
        self._props_updating = True
        try:
            self._prop_rotation.setValue(round(self._opening_angle(item), 1))
        finally:
            self._props_updating = False

    @staticmethod
    def _opening_pose(item):
        from items import WindowItem as _W
        if isinstance(item, _W):
            return (QPointF(item.pos()), float(item.dx), float(item.dy), None)
        return (QPointF(item.pos()), None, None, float(item.rotation()))

    @staticmethod
    def _set_opening_pose(item, pose):
        p, dx, dy, rot = pose
        item.prepareGeometryChange()
        if dx is not None:
            item.dx, item.dy = dx, dy
        if rot is not None:
            item.setRotation(rot)
        item.setPos(p)
        item.update()

    def _turn_opening_on_host(self, item, kind):
        """A half turn on its wall / room edge: same stretch of wall, faces the other way."""
        from items import WindowItem as _W
        if kind == 'wall':
            old = item.host_state()
            item._host_flip = not bool(item._host_flip)
            item.apply_host_pose()
            new = item.host_state()

            def _a(it=item, st=new):
                it.restore_host_state(st)
                it.update()

            def _r(it=item, st=old):
                it.restore_host_state(st)
                it.update()
        else:
            old = self._opening_pose(item)
            if isinstance(item, _W):
                end = item.mapToScene(item.dx, item.dy)
                new = (QPointF(end), -float(item.dx), -float(item.dy), None)
            else:
                end = item.mapToScene(float(item.door_width), 0.0)
                rot = ((float(item.rotation()) + 180.0) + 180.0) % 360.0 - 180.0
                if rot == -180.0:
                    rot = 180.0
                new = (QPointF(end), None, None, rot)

            def _a(it=item, st=new):
                self._set_opening_pose(it, st)

            def _r(it=item, st=old):
                self._set_opening_pose(it, st)
            _a()
        self._canvas._undo_stack.push(_PropCmd('Turn on wall', _a, _r))
        self._sync_open_3d(reset=False)

    def _detach_and_rotate(self, item, angle):
        """Off the wall (when on one) and turned to angle about the opening's centre."""
        import math as _m
        from items import WindowItem as _W
        old_host = item.host_state() if getattr(item, 'wall_id', None) else None
        old_pose = self._opening_pose(item)
        old_edge = bool(getattr(item, '_room_edge', False))
        if isinstance(item, _W):
            c = item.mapToScene(item.dx / 2.0, item.dy / 2.0)
            L = _m.hypot(item.dx, item.dy)
            dx, dy = L * _m.cos(_m.radians(angle)), L * _m.sin(_m.radians(angle))
            new_pose = (QPointF(c.x() - dx / 2.0, c.y() - dy / 2.0), dx, dy, None)
        else:
            w = float(item.door_width)
            c = item.mapToScene(w / 2.0, 0.0)
            ox = w / 2.0 * _m.cos(_m.radians(angle))
            oy = w / 2.0 * _m.sin(_m.radians(angle))
            new_pose = (QPointF(c.x() - ox, c.y() - oy), None, None, float(angle))

        def _a(it=item, st=new_pose):
            if getattr(it, 'wall_id', None):
                it.detach_from_wall()
            it._room_edge = False
            self._set_opening_pose(it, st)

        def _r(it=item, st=old_pose, hs=old_host, edge=old_edge):
            if hs is not None:
                it.restore_host_state(hs)
            else:
                self._set_opening_pose(it, st)
            it._room_edge = edge
            it.update()
        _a()
        self._canvas._undo_stack.push(_PropCmd('Detach and rotate', _a, _r))
        self._sync_open_3d(reset=False)

    def _prop_commit_lock(self):
        """Toggle lock/unlock on all selected items (undoable)."""
        items    = self._canvas.scene().selectedItems()
        lockable = [i for i in items if hasattr(i, 'set_locked')]
        if not lockable:
            return
        any_unlocked = any(not getattr(i, '_locked', False) for i in lockable)
        self._set_selected_locked(any_unlocked)

    def _set_selected_locked(self, locked: bool):
        """Lock or unlock all selected lockable items in place (undoable)."""
        items   = self._canvas.scene().selectedItems()
        targets = [(i, getattr(i, '_locked', False)) for i in items
                   if hasattr(i, 'set_locked') and getattr(i, '_locked', False) != locked]
        if not targets:
            return

        def _apply(state=locked):
            for it, _ in targets:
                it.set_locked(state)
            self._refresh_lock_button()

        def _revert():
            for it, old in targets:
                it.set_locked(old)
            self._refresh_lock_button()

        _apply()   # apply immediately
        self._canvas._undo_stack.push(
            _PropCmd('Lock' if locked else 'Unlock', _apply, _revert))

    def _refresh_lock_button(self):
        """Sync the Properties-dock lock button label to the selection."""
        items = self._canvas.scene().selectedItems()
        if not items:
            return
        any_locked = any(getattr(i, '_locked', False) for i in items)
        self._btn_lock.setText('Unlock' if any_locked else 'Lock')
        if len(items) == 1:
            self._sync_lock_fields(any_locked)

    def _sync_lock_fields(self, locked: bool):
        """CP-UI-009: grey out the geometry fields of a locked item."""
        for name in ('_prop_pos_frame', '_prop_size_frame', '_prop_line_frame',
                     '_prop_rotation_frame'):
            fr = getattr(self, name, None)
            if fr is not None:
                fr.setEnabled(not locked)

    def _locked_edit_blocked(self, item) -> bool:
        """True (and a status note) when a typed edit targets a locked item."""
        if not getattr(item, '_locked', False):
            return False
        self._on_canvas_notice('This item is locked. Unlock it to move or resize it.')
        self._on_selection_changed([item])
        return True

    @staticmethod
    def _parse_length_to_inches(s: str):
        """Parse a measurement string to total inches.

        Accepted forms (case-insensitive, spaces optional), CP-UI-007:
          60' 9 3/4"   60'9"   12'-6"   12' 6   12 6   12ft 6in   6 in
          9 3/4"   60'   9"   3/4"   10' 6''   729.75 (bare number = inches)
        Returns float inches, or None on parse failure (zero is None).
        """
        from rulers import parse_length_in
        return parse_length_in(s)

    def _prop_commit_line_length(self):
        if self._props_updating:
            return
        from items import (LineItem as _LineItem, WallItem as _WallItem,
                           DimensionItem as _DimItem, _LineResizeCmd,
                           _GeomResizeCmd, _ft as _ft_fn)
        import math
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], (_LineItem, _WallItem, _DimItem)):
            return
        item  = items[0]
        if self._locked_edit_blocked(item):
            return
        text  = self._prop_line_length.text().strip()
        new_inches = parse_user_length_in(text)      # Cape Cod walk want 2: bare = feet
        from rulers import mark_length_field
        too_long = new_inches is not None and new_inches > PROP_MAX_LINE_LENGTH_IN
        mark_length_field(self._prop_line_length,
                          new_inches is not None and 0 < new_inches <= PROP_MAX_LINE_LENGTH_IN, text,
                          'Length cannot be more than %s.' % _ft_fn(PROP_MAX_LINE_LENGTH_IN / 12.0)
                          if too_long else '')
        if too_long:
            self._status.showMessage(
                'Length cannot be more than %s. The old value was kept.'
                % _ft_fn(PROP_MAX_LINE_LENGTH_IN / 12.0), 8000)
        if new_inches is None or new_inches <= 0 or too_long:
            if isinstance(item, _DimItem):
                L = math.hypot(item.dx, item.dy)
            else:
                ln = item.line()
                p  = item.pos()
                L  = QLineF(p.x() + ln.x1(), p.y() + ln.y1(),
                            p.x() + ln.x2(), p.y() + ln.y2()).length()
            self._prop_line_length.setText(_ft_fn(L / 12))
            return
        if isinstance(item, _DimItem):
            old_L = math.hypot(item.dx, item.dy)
            if old_L < 0.1:
                return
            if abs(old_L - new_inches) > 0.01:
                scale = new_inches / old_L
                old = item._geom_state()
                new = dict(old)
                new['dx'] = item.dx * scale
                new['dy'] = item.dy * scale
                item._apply_geom(new)
                self._canvas._undo_stack.push(
                    _GeomResizeCmd(item, old, new, 'Resize dimension'))
                self._props_updating = True
                self._prop_line_length.setText(_ft_fn(new_inches / 12))
                self._props_updating = False
                if hasattr(item, 'info_str'):
                    self._prop_info.setText(item.info_str())
            return
        old_ln = QLineF(item.line())
        # Direction: keep p1 fixed, move p2
        angle  = old_ln.angle()            # degrees from +x axis
        rad    = math.radians(angle)
        dx     = math.cos(rad) * new_inches
        dy     = -math.sin(rad) * new_inches   # Qt y-axis is flipped
        new_ln = QLineF(old_ln.p1(), old_ln.p1() + QPointF(dx, dy))
        if abs(new_ln.length() - old_ln.length()) > 0.01:
            self._canvas._undo_stack.push(_LineResizeCmd(item, old_ln, new_ln))
            self._props_updating = True
            self._prop_line_length.setText(_ft_fn(new_inches / 12))
            self._props_updating = False

    def _act_style_dialog(self):
        from items import ShapeItem, LineItem, TextItem, RoomItem, ROOM_FILL, ROOM_BORDER
        sel    = self._canvas.scene().selectedItems()
        shapes = [i for i in sel if isinstance(i, ShapeItem)]
        lines_ = [i for i in sel if isinstance(i, LineItem)]
        texts  = [i for i in sel if isinstance(i, TextItem)]
        rooms  = [i for i in sel if isinstance(i, RoomItem)]
        if not (shapes or lines_ or texts or rooms):
            # Cape Cod walk bug 3: windows get a window type, roof pieces a roof style.
            from items import WindowItem as _Win, RoofItem as _Roof, WINDOW_TYPES
            wins = [i for i in sel if isinstance(i, _Win)]
            roofs = [i for i in sel if isinstance(i, _Roof)]
            # Barndo walk bug 6: a selected door gets its door type here (it said
            # "nothing selected" before).
            from items import DoorItem as _Door
            from door_styles import DOOR_TYPES as _DT3
            doors = [i for i in sel if isinstance(i, _Door)]
            if doors:
                labels = list(_DT3.values())
                keys = list(_DT3)
                cur = doors[0].kind_of_door()
                pick, ok = _pick_list_item(self, 'Door type', 'Door type:', labels,
                                           keys.index(cur) if cur in keys else 0)
                if ok:
                    self._set_door_type(doors, keys[labels.index(pick)])
                    if len(sel) == 1:
                        self._fill_prop_door_style(doors[0])
                return
            if wins:
                labels = [l for _k, l in WINDOW_TYPES]
                cur = dict(WINDOW_TYPES).get(getattr(wins[0], 'win_type', 'auto'), labels[0])
                pick, ok = _pick_list_item(self, 'Window type', 'Window type:', labels,
                                           labels.index(cur))
                if ok:
                    key = {l: k for k, l in WINDOW_TYPES}[pick]
                    self._set_items_attr(wins, 'win_type', key, 'Window type')
                return
            if roofs:
                choices = [('', 'Same as building')] + list(ROOF_STYLE_CHOICES)
                labels = [l for _k, l in choices]
                keys = [k for k, _l in choices]
                cur = getattr(roofs[0], 'roof_style', '') or ''
                pick, ok = _pick_list_item(self, 'Roof style', 'Roof style:', labels,
                                           keys.index(cur) if cur in keys else 0)
                if ok:
                    self._set_items_attr(roofs, 'roof_style', keys[labels.index(pick)],
                                         'Roof style')
                return
            QMessageBox.information(
                self, 'Style', 'Select a Room, Deck, Roof, Window, Door, Shape, Line, or Text first.')
            return

        dlg = QDialog(self)
        dlg.setWindowTitle('Item Style')
        dlg.setMinimumWidth(260)
        lay = QFormLayout(dlg)
        lay.setSpacing(8)
        lay.setContentsMargins(12, 12, 12, 12)

        def _color_btn(hex_val: str) -> QPushButton:
            btn = QPushButton()
            btn.setFixedSize(80, 22)
            btn._hex = hex_val
            btn.setStyleSheet(f'background:{hex_val}; border:1px solid #888;')
            def _pick(_, b=btn):
                c = QColorDialog.getColor(QColor(b._hex), dlg)
                if c.isValid():
                    b._hex = c.name()
                    b.setStyleSheet(f'background:{b._hex}; border:1px solid #888;')
            btn.clicked.connect(_pick)
            return btn

        fill_btn = border_btn = line_btn = text_btn = None
        room_fill_btn = room_border_btn = room_reset = None
        if rooms:
            r0 = rooms[0]
            room_fill_btn = _color_btn(r0.fill_color or QColor(ROOM_FILL.red(), ROOM_FILL.green(),
                                                              ROOM_FILL.blue()).name())
            room_border_btn = _color_btn(r0.border_color or ROOM_BORDER.name())
            lay.addRow('Room fill:', room_fill_btn)
            lay.addRow('Room border:', room_border_btn)
            room_reset = QCheckBox('Use the default room colors')
            lay.addRow('', room_reset)
        if shapes:
            fill_btn   = _color_btn(shapes[0].fill)
            border_btn = _color_btn(shapes[0].border)
            lay.addRow('Fill:', fill_btn)
            lay.addRow('Border:', border_btn)
        if lines_:
            line_btn = _color_btn(lines_[0].line_color)
            lay.addRow('Line Color:', line_btn)
        if texts:
            text_btn = _color_btn(texts[0].color)
            lay.addRow('Text Color:', text_btn)

        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addRow(bb)

        if dlg.exec() == QDialog.DialogCode.Accepted:
            stk = self._canvas._undo_stack
            stk.beginMacro('Style change')
            for rm in rooms:
                old_fb = (rm.fill_color, rm.border_color)
                if room_reset is not None and room_reset.isChecked():
                    new_fb = (None, None)
                else:
                    f0 = room_fill_btn._hex
                    b0 = room_border_btn._hex
                    dflt_f = QColor(ROOM_FILL.red(), ROOM_FILL.green(), ROOM_FILL.blue()).name()
                    new_fb = (None if (f0 == dflt_f and not rm.fill_color) else f0,
                              None if (b0 == ROOM_BORDER.name() and not rm.border_color) else b0)
                def _a(it=rm, v=new_fb):
                    it.fill_color, it.border_color = v; it.apply_style()
                def _r(it=rm, v=old_fb):
                    it.fill_color, it.border_color = v; it.apply_style()
                _a()
                stk.push(_PropCmd('Style', _a, _r))
            for s in shapes:
                old_fill   = s.fill
                old_border = s.border
                new_fill   = fill_btn._hex   if fill_btn   else s.fill
                new_border = border_btn._hex if border_btn else s.border
                def _a(it=s, f=new_fill, b=new_border):
                    it.fill = f; it.border = b; it.update()
                def _r(it=s, f=old_fill, b=old_border):
                    it.fill = f; it.border = b; it.update()
                _a()
                stk.push(_PropCmd('Style', _a, _r))
            for li in lines_:
                old_c = li.line_color
                new_c = line_btn._hex if line_btn else li.line_color
                def _a(it=li, c=new_c):
                    it.line_color = c; it._apply_pen()
                def _r(it=li, c=old_c):
                    it.line_color = c; it._apply_pen()
                _a()
                stk.push(_PropCmd('Style', _a, _r))
            for t in texts:
                old_c = t.color
                new_c = text_btn._hex if text_btn else t.color
                def _a(it=t, c=new_c):
                    it.color = c; it.update()
                def _r(it=t, c=old_c):
                    it.color = c; it.update()
                _a()
                stk.push(_PropCmd('Style', _a, _r))
            stk.endMacro()
    # ── Status bar ────────────────────────────────────────────────────────────

    def _build_status_bar(self):
        self._status = QStatusBar()
        self.setStatusBar(self._status)
        self._coord_lbl = QLabel('X: 0"   Y: 0"')
        self._coord_lbl.setStyleSheet(
            'color:#c8c8c8;font-size:8pt;margin-right:12px;background:transparent;')
        self._scale_lbl = QLabel("Scale: 1/4\" = 1'")
        self._scale_lbl.setStyleSheet('color:#888;font-size:8pt;margin-right:10px;background:transparent;')
        self._status.addPermanentWidget(self._coord_lbl)
        self._status.addPermanentWidget(self._scale_lbl)
        self._status.showMessage(_HINT)

    def _on_canvas_status(self, msg: str):
        """Coordinates stay on the right. The tool sentence stays on the left."""
        if msg.startswith('X:'):
            self._coord_lbl.setText(msg.split('  [')[0].strip())
            return
        self._status.showMessage(msg)

    # ── Tool switching ────────────────────────────────────────────────────────

    def _set_tool(self, tool: str):
        # Lake house walk N1: the plain Door tool after a Garage door (OHD) is a standard
        # door again; only the Garage door button arms the overhead door.
        if (tool == TOOL_DOOR and not getattr(self, '_garage_door_arming', False)
                and getattr(self._canvas, '_door_style', '') == 'overhead'):
            self._reset_door_tool_from_overhead()
        self._canvas.set_tool(tool)
        if tool not in (TOOL_SELECT, TOOL_PAN):
            self._last_draw_tool = tool          # for "Repeat Last Tool"
        btn = self._tool_btns.get(tool)
        if btn:
            btn.setChecked(True)
        else:
            # CP-UI-057: Pan / Fixture have no Home button, so none stays lit.
            grp = getattr(self, '_tool_btn_grp', None)
            if grp is not None:
                grp.setExclusive(False)
                for b in self._tool_btns.values():
                    b.setChecked(False)
                grp.setExclusive(True)
        # Keep the presets-dock Select/Pan buttons in sync with any tool change
        if hasattr(self, '_preset_btn_sel'):
            self._preset_btn_sel.setChecked(tool == TOOL_SELECT)
        if hasattr(self, '_preset_btn_pan'):
            self._preset_btn_pan.setChecked(tool == TOOL_PAN)
        if tool != TOOL_ROOF and hasattr(self, '_roof_section_btns'):
            for _b in self._roof_section_btns.values():
                _b.blockSignals(True)
                _b.setChecked(False)
                _b.blockSignals(False)
        # Deselect fixture tiles when switching to any non-fixture tool
        if tool != TOOL_FIXTURE and hasattr(self, '_fixture_panel'):
            self._fixture_panel.deselect_all()
        if hasattr(self, '_grp_wall'):
            self._apply_tool_chrome()

    def _apply_tool_chrome(self):
        """Status sentence and size controls follow the active tool."""
        tool = self._canvas._tool
        if hasattr(self, '_status'):
            self._status.showMessage(_TOOL_HINTS.get(tool, _HINT))
        groups = {
            TOOL_WALL: ('_grp_wall', '_grp_elev'),
            TOOL_ROOM: ('_grp_elev',),
            TOOL_DOOR: ('_grp_door',),
            TOOL_WINDOW: ('_grp_window',),
            TOOL_JOIST: ('_grp_joist', '_grp_joist_dir'),
            TOOL_POST: ('_grp_post',),
            TOOL_SHAPE: ('_grp_shape',),
            TOOL_LINE: ('_grp_line',),
            TOOL_TEXT: ('_grp_text',),
            TOOL_ROOF: ('_grp_roof', '_grp_elev'),
        }
        shown = set(groups.get(tool, ()))
        for name in (
            '_grp_wall', '_grp_door', '_grp_window', '_grp_joist',
            '_grp_joist_dir', '_grp_post', '_grp_shape', '_grp_line', '_grp_text',
            '_grp_roof', '_grp_elev',
        ):
            grp = getattr(self, name, None)
            if grp is not None:
                grp.setVisible(name in shown)
        self._sync_elements_size()

    def _sync_elements_size(self):
        """Elements size list mirrors the Design combo for this tool."""
        host = getattr(self, '_el_size_host', None)
        if host is None:
            return
        tool = self._canvas._tool
        source = {
            TOOL_WALL: (self._cmb_wall, 'Wall type'),
            TOOL_DOOR: (self._cmb_door, 'Door width'),
            TOOL_WINDOW: (self._cmb_window, 'Window width'),
            TOOL_JOIST: (self._cmb_joist_sp, 'Joist spacing'),
            TOOL_POST: (self._cmb_post, 'Post size'),
            TOOL_SHAPE: (self._cmb_shape_type, 'Shape'),
            TOOL_LINE: (self._cmb_line_style, 'Line style'),
            TOOL_TEXT: (self._cmb_text_size, 'Text size'),
            TOOL_ROOF: (self._cmb_roof_pitch, 'Roof pitch'),
        }.get(tool)
        if source is None:
            self._el_size_source = None
            host.setVisible(False)
            return
        combo, label = source
        self._el_size_source = combo
        self._el_size_lbl.setText(label)
        self._el_size_combo.blockSignals(True)
        self._el_size_combo.clear()
        for i in range(combo.count()):
            self._el_size_combo.addItem(combo.itemText(i))
        self._el_size_combo.setCurrentIndex(combo.currentIndex())
        self._el_size_combo.blockSignals(False)
        host.setVisible(True)

    def _on_design_size_changed(self, _idx=None):
        if getattr(self, '_syncing_size', False):
            return
        self._sync_elements_size()

    def _on_elements_size(self, idx: int):
        """Elements size writes the same Design combo the canvas already reads."""
        combo = getattr(self, '_el_size_source', None)
        if combo is None or not (0 <= idx < combo.count()):
            return
        if combo.currentIndex() == idx:
            return
        self._syncing_size = True
        try:
            combo.setCurrentIndex(idx)
        finally:
            self._syncing_size = False

    def _on_window_width_changed(self, idx: int):
        self._canvas._window_width = _WIN_W_IN[idx] if idx < len(_WIN_W_IN) else 36

    def _on_roof_pitch_changed(self, idx: int):
        n = _ROOF_PITCHES[idx] if 0 <= idx < len(_ROOF_PITCHES) else 4
        self._canvas._roof_pitch = n
        prev = getattr(self._canvas, '_preview', None)
        from items import RoofItem
        if isinstance(prev, RoofItem):
            prev.pitch = n
            prev.update()

    def _on_plan_floor_changed(self, *_):
        want = self._cmb_plan_floor.currentData()
        if want is None or want == '':
            want = None
        else:
            want = int(want)
        self._canvas.set_plan_floor(want)
        self._sync_draw_elev_to_floor(want)
        self._ensure_tb_floor(want)
        tb = getattr(self, '_tb_floor', None)
        if tb is not None:
            j = tb.findData(want if want is not None else 'all')
            if j >= 0 and j != tb.currentIndex():
                tb.blockSignals(True)
                tb.setCurrentIndex(j)
                tb.blockSignals(False)

    ADD_FLOOR_CHOICES = (('Basement (below the 1st floor)', 0), ('2nd floor (upper)', 2))

    def _sync_draw_elev_to_floor(self, story):
        """Dutch Colonial walk bug: the Room tool's floor (Design tab Elevation story and
        Floor box) follows the floor shown. 2nd floor draws at that floor's height;
        Basement, 1st floor, and All floors draw at 0, so a Basement added after the 2nd
        floor (and a Porch / Deck drawn in All floors) no longer keeps the 2nd floor's
        8 ft and floats in 3D. All floors draws on the 1st floor."""
        if not hasattr(self, '_cmb_elev_story') or not hasattr(self, '_elev_floor'):
            return
        from items import story_to_index
        if story in (None, '', 'all'):
            story = 1
        story = int(story)
        k = story_to_index(story)
        if self._cmb_elev_story.currentIndex() != k:
            self._cmb_elev_story.setCurrentIndex(k)   # 2nd floor fills the story height
        if story >= 2:
            if self._elev_floor.value() < 1.0:
                ceil = 9.0
                if hasattr(self, '_est_ceil_ht'):
                    ceil = float(self._est_ceil_ht.value()) or 9.0
                self._elev_floor.setValue((story - 1) * ceil * 12.0)
        elif abs(self._elev_floor.value()) > 0.01:
            self._elev_floor.setValue(0.0)
        self._on_elev_changed()

    def _ensure_tb_floor(self, story):
        # Floor switcher entry for a floor (Basement shows once it is added or drawn).
        tb = getattr(self, '_tb_floor', None)
        if tb is None or story in (None, 'all') or tb.findData(story) >= 0:
            return
        from items import STORY_LABELS, story_to_index
        lab = STORY_LABELS[story_to_index(story)]
        tb.insertItem(1 if story == 0 else tb.count(), lab, story)

    def _act_add_floor(self, story=None):
        # Hillside walk want 4: Add floor (toolbar, Tools menu, floor menu). Picks
        # Basement or the upper floor, adds it to the floor switcher and switches to it
        # so new rooms go on it (the floor below shows faded underneath).
        if story is None:
            labels = [l for l, _s in self.ADD_FLOOR_CHOICES]
            pick, ok = QInputDialog.getItem(
                self, 'Add floor', 'Floor to add (DennCad draws Basement, 1st and 2nd '
                'floors):', labels, 0, False)
            if not ok:
                return None
            story = dict(self.ADD_FLOOR_CHOICES)[pick]
        story = int(story)
        if story not in (0, 2):
            return None
        self._ensure_tb_floor(story)
        self._set_work_floor(story)
        # Walk #44 (Greek Revival) bug 3: adding the 2nd floor left the estimator
        # Project type at 'House - Single Story', and the saved label with it.
        # Only that default house label follows the new floor; a type the user
        # picked (barn, shop, garage, two-story...) is kept.
        if story == 2 and hasattr(self, '_est_bldg_type'):
            if self._est_bldg_type.currentText() == 'House - Single Story':
                idx = self._est_bldg_type.findText('House - Two Story')
                if idx >= 0:
                    self._est_bldg_type.setCurrentIndex(idx)
        self._status.showMessage(
            f'{self._cmb_plan_floor.currentText()} added: new rooms go on it'
            + (' (the 1st floor shows faded underneath).' if story == 2 else '.'), 8000)
        return story

    def _fill_add_floor_menu(self, sub):
        sub.clear()
        for label, st in self.ADD_FLOOR_CHOICES:
            sub.addAction(label).triggered.connect(
                lambda _v=False, st=st: self._act_add_floor(st))

    def _set_work_floor(self, story):
        """House toolbar floor switch (owner walk Dec 16): show that floor with the floor
        below faded under it, and draw new rooms on it. 'all' shows every floor."""
        from items import story_to_index
        if story in (None, '', 'all'):
            self._cmb_plan_floor.setCurrentIndex(0)
            return
        story = int(story)
        self._ensure_tb_floor(story)
        j = self._cmb_plan_floor.findData(story)
        if j >= 0:
            self._cmb_plan_floor.setCurrentIndex(j)
        k = story_to_index(story)
        if self._cmb_elev_story.currentIndex() != k:
            self._cmb_elev_story.setCurrentIndex(k)
        if story >= 2:
            self._status.showMessage(
                f'{self._cmb_plan_floor.currentText()}: the floor below shows faded '
                'underneath to line rooms up. New rooms go on this floor.', 8000)

    # ── House toolbar / right-click tools (owner walk Dec 16, items 3-7) ─────────────────

    def _act_starter_house(self):
        """Starter house wizard: beds, baths, stories, garage -> editable rooms."""
        dlg = QDialog(self)
        dlg.setWindowTitle('Starter house')
        form = QFormLayout(dlg)
        beds = QSpinBox(dlg); beds.setRange(1, 6); beds.setValue(3)
        baths = QSpinBox(dlg); baths.setRange(1, 4); baths.setValue(2)
        stories = QComboBox(dlg); stories.addItem('1 story', 1); stories.addItem('2 stories', 2)
        garage = QComboBox(dlg)
        for lab, key in (('No garage', 'none'), ('1-car (12 x 22)', '1'),
                         ('2-car (22 x 22)', '2'), ('3-car (32 x 22)', '3')):
            garage.addItem(lab, key)
        garage.setCurrentIndex(2)
        form.addRow('Bedrooms:', beds)
        form.addRow('Bathrooms:', baths)
        form.addRow('Stories:', stories)
        form.addRow('Garage:', garage)
        gwall = QComboBox(dlg)
        gwall.setObjectName('starter_garage_walls')
        for ft in GARAGE_HEIGHTS_FT:
            gwall.addItem(f'{ft} ft' + ('  (default)' if ft == GARAGE_DEFAULT_FT else ''),
                          float(ft * 12))
        gwall.setCurrentIndex(GARAGE_HEIGHTS_FT.index(GARAGE_DEFAULT_FT))
        form.addRow('Garage walls:', gwall)
        note = QLabel('', dlg)
        note.setObjectName('starter_note')

        def _note(*_):
            ft = int(round((gwall.currentData() or GARAGE_DEFAULT_FT * 12) / 12.0))
            line = _garage_note(ft) if garage.currentData() != 'none' else 'No garage.'
            note.setText('Makes ordinary rooms you can move, resize and rename.\n' + line)
            gwall.setEnabled(garage.currentData() != 'none')
        gwall.currentIndexChanged.connect(_note)
        garage.currentIndexChanged.connect(_note)
        _note()
        form.addRow(note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                              | QDialogButtonBox.StandardButton.Cancel, dlg)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText('Create rooms')
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        self._center_over_window(dlg)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return []
        return self._add_starter_house(beds.value(), baths.value(),
                                       stories.currentData(), garage.currentData(),
                                       gwall.currentData())

    def _add_starter_house(self, beds, baths, stories, garage, garage_wall_in=None):
        """Add the wizard's rooms (one undo step) to the right of what is drawn."""
        import floorplan as starter_house
        from items import RoomItem
        plan = starter_house.layout(beds, baths, stories, garage, garage_wall_in)
        cv = self._canvas
        scene = cv.scene()
        drawn = [it.sceneBoundingRect() for it in scene.items() if hasattr(it, 'to_dict')]
        ox = oy = 0.0
        if drawn:
            ox = max(r.right() for r in drawn) + 120.0
            oy = min(r.top() for r in drawn)
        stack = cv._undo_stack
        stack.beginMacro('Starter house')
        made = []
        for d in plan:
            it = RoomItem(d['w'], d['h'])
            it.label = d['label']
            it.story = int(d.get('story', 1))
            if d.get('height_in'):
                it.height_in = float(d['height_in'])
            it.setPos(ox + d['x'], oy + d['y'])
            it._layer_idx = getattr(cv, '_active_layer', 0)
            scene.addItem(it)
            stack.push(_AddCmd(scene, it))
            made.append(it)
        stack.endMacro()
        for it in made:
            cv._sync_item_visible(it)
        cv.zoom_fit()
        self._status.showMessage(
            f'Starter house: {len(made)} rooms added. Move, resize or rename them as needed.', 8000)
        return made

    def _tb_refresh_3d(self):
        """Refresh 3D (F5): rebuild an open 3D view now, else open it."""
        dlg = getattr(self, '_viewer3d_dialog', None)
        try:
            # Cape Cod walk bug 17: a closed 3D view is tucked away (prewarm, still
            # "visible" to Qt), so it counts as closed and Refresh 3D reopens it.
            shown = (dlg is not None and dlg.isVisible()
                     and not getattr(dlg, '_denncad_prewarm', False))
        except RuntimeError:
            shown = False
        if shown:
            self._refresh_3d_now()
        else:
            self._act_show_3d()

    def _tb_cycle_pick(self, view_pos=None):
        """Pick the next overlapping item (Tab) at view_pos or the last cursor spot."""
        from canvas import TOOL_SELECT
        cv = self._canvas
        if cv._tool != TOOL_SELECT:
            self._set_tool(TOOL_SELECT)
        pos = view_pos if view_pos is not None else (
            getattr(cv, '_last_view_pos', None) or cv._cursor_view_pos())
        if pos is None or cv.cycle_pick(pos) is None:
            self._status.showMessage('Point at overlapping items on the plan, then press Tab '
                                     'or Alt-click to pick the next one.', 6000)

    def _selected_wall_rooms(self):
        from items import RoomItem
        return [i for i in self._canvas.scene().selectedItems()
                if isinstance(i, RoomItem) and getattr(i, 'kind', None) not in ('Deck', 'Porch', 'Patio')]

    def _set_room_walls(self, rooms, height_in):
        """Wall height for rooms (None = building walls), one undo step. A Garage height
        names an unnamed room Garage."""
        rooms = [r for r in rooms if r.scene() is not None]
        if not rooms:
            self._status.showMessage('Select a room first (Room walls / Garage).', 6000)
            return
        new_h = float(height_in) if height_in else None
        stk = self._canvas._undo_stack
        stk.beginMacro('Room walls')
        for rm in rooms:
            old = (getattr(rm, 'height_in', None), rm.label)
            new = (new_h, 'Garage' if new_h and not (rm.label or '').strip() else rm.label)
            if new == old:
                continue

            def _w(it, st):
                it.height_in, it.label = st
                it.update()

            def _a(it=rm, st=new):
                _w(it, st)

            def _r(it=rm, st=old):
                _w(it, st)
            _a()
            stk.push(_PropCmd('Room walls', _a, _r))
        stk.endMacro()
        self._on_selection_changed(self._canvas.scene().selectedItems())
        self._sync_open_3d(reset=False)

    def _fill_room_walls_menu(self, sub):
        sub.clear()
        rooms = self._selected_wall_rooms()
        cur = {getattr(r, 'height_in', None) for r in rooms}
        a = sub.addAction('House walls (Auto)')
        a.setCheckable(True)
        a.setChecked(cur == {None})
        a.triggered.connect(lambda _v=False: self._set_room_walls(self._selected_wall_rooms(), None))
        for ft in GARAGE_HEIGHTS_FT:
            a = sub.addAction(f'Garage {ft} ft' + ('  (default)' if ft == GARAGE_DEFAULT_FT else ''))
            a.setCheckable(True)
            a.setChecked(cur == {float(ft * 12)})
            a.triggered.connect(
                lambda _v=False, h=ft * 12: self._set_room_walls(self._selected_wall_rooms(), h))
        sub.setEnabled(bool(rooms))

    def _fill_floor_menu(self, sub):
        sub.clear()
        cur = self._canvas._plan_floor
        floors = [('All floors', 'all'), ('1st floor', 1), ('2nd floor', 2)]
        tb = getattr(self, '_tb_floor', None)
        if tb is not None and tb.findData(0) >= 0:
            floors.insert(1, ('Basement', 0))
        for label, data in floors:
            a = sub.addAction(label)
            a.setCheckable(True)
            a.setChecked((cur is None and data == 'all') or cur == data)
            a.triggered.connect(lambda _v=False, d=data: self._set_work_floor(d))
        sub.addSeparator()
        af = sub.addMenu('Add floor')
        self._fill_add_floor_menu(af)

    def _rename_room_from_menu(self, item):
        if self._canvas.rename_room(item):
            self._on_selection_changed(self._canvas.scene().selectedItems())

    def _mk_ribbon_garage_btn(self):
        b = _rbtn('🚗 Garage door', 'Garage overhead door (16 x 7; the arrow has 9 x 7). '
                  'Click a garage wall or room edge to place it.')
        menu = QMenu(b)
        menu.aboutToShow.connect(lambda m=menu: self._fill_garage_door_menu(m))
        b.setMenu(menu)
        b.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        b.clicked.connect(lambda _=False: self._act_garage_door(192, 84))
        self._rb_btn_garage = b
        return b

    def _mk_ribbon_dormer_btn(self):
        b = _rbtn('🏠 Dormer', 'Dormer tool: drag a rectangle on a roof (front on the eave '
                  'side); 3D builds a gable dormer with a window there.')
        b.clicked.connect(lambda _=False: self._act_dormer_tool())
        self._rb_btn_dormer = b
        return b

    def _fill_garage_door_menu(self, sub):
        sub.clear()
        for label, w, h in GARAGE_DOOR_PRESETS:
            sub.addAction(label).triggered.connect(
                lambda _v=False, w=w, h=h: self._act_garage_door(w, h))

    def _act_garage_door(self, width_in=192, height_in=84):
        """Hillside walk want 2: the Door tool set to an overhead garage door of this
        size. A garage with its own door gets no automatic 3D door on top of it."""
        if self._cmb_opening_kind.currentIndex() != 0:
            self._cmb_opening_kind.setCurrentIndex(0)
        j = self._cmb_door_style.findData('overhead')
        if j >= 0:
            self._cmb_door_style.setCurrentIndex(j)
            self._on_door_style_changed(j)
        w = int(width_in)
        if w in _DOOR_W_IN:
            self._cmb_door.setCurrentIndex(_DOOR_W_IN.index(w))
        self._canvas._door_width = w
        self._canvas._door_height = int(height_in)
        self._garage_door_arming = True
        try:
            self._set_tool(TOOL_DOOR)
        finally:
            self._garage_door_arming = False
        self._status.showMessage(
            f'Garage door {w // 12} x {int(height_in) // 12} ft: click a garage wall or '
            'room edge to place it.', 8000)

    def _add_house_tools_menu(self, menu, view_pos=None):
        """Plan right-click: the House toolbar tools (Refresh 3D, next overlap, deck cover,
        room walls, floor, starter house)."""
        menu.addSeparator()
        menu.addAction('Refresh 3D  (F5)', self._tb_refresh_3d)
        menu.addAction('Pick next overlapping item  (Tab / Alt-click)',
                       lambda: self._tb_cycle_pick(view_pos))
        from items import RoomItem as _R
        sel = self._canvas.scene().selectedItems()
        if not any(isinstance(i, _R) and getattr(i, 'kind', None) in ('Deck', 'Porch') for i in sel):
            self._add_deck_cover_menu(menu)   # decks already got it above
        rw = QMenu('Room walls (Garage 9-15 ft)', menu)
        menu.addMenu(rw)
        menu._room_walls_sub = rw
        self._fill_room_walls_menu(rw)
        gd = QMenu('Garage overhead door', menu)
        menu.addMenu(gd)
        self._fill_garage_door_menu(gd)
        rs = QMenu('Roof style', menu)
        menu.addMenu(rs)
        menu._roof_style_sub = rs
        self._fill_roof_style_menu(rs)
        menu.addAction('Dormer tool', self._act_dormer_tool)
        fl = QMenu('Floor', menu)
        menu.addMenu(fl)
        menu._floor_sub = fl
        self._fill_floor_menu(fl)
        if hasattr(self, '_act_starter_house'):
            menu.addAction('Starter house…', self._act_starter_house)

    def _tool_btn(self, tb, text, tip, slot=None, filler=None):
        b = QToolButton(tb)
        b.setText(text)
        b.setToolTip(tip)
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        if filler is not None:
            m = QMenu(b)
            m.aboutToShow.connect(lambda mm=m, f=filler: f(mm))
            b.setMenu(m)
            b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            b._denncad_menu = m
        if slot is not None:
            b.clicked.connect(slot)
        tb.addWidget(b)
        return b

    # Floating windows / toolbars open on the far-left monitor (owner rule).
    @staticmethod
    def _far_left_screen():
        from PySide6.QtGui import QGuiApplication
        scr = list(QGuiApplication.screens())
        if not scr:
            return None
        return min(scr, key=lambda s: (s.geometry().x(), s.geometry().y()))

    def _center_over_window(self, w):
        """Center a dialog over the main window (ranch walk: the starter wizard opened
        on the far-left monitor, away from the app)."""
        w.adjustSize()
        geo = w.frameGeometry()
        geo.moveCenter(self.frameGeometry().center())
        w.move(geo.topLeft())

    def _place_far_left(self, w):
        scr = self._far_left_screen()
        if scr is None:
            return
        g = scr.availableGeometry()
        w.adjustSize()
        w.move(g.x() + 60, g.y() + 80)

    _HOUSE_TB_KEY = 'view/house_toolbar'

    def _save_house_toolbar_pos(self, *_):
        tb = getattr(self, '_house_toolbar', None)
        if tb is None:
            return
        import json as _json
        try:
            st = {'floating': bool(tb.isFloating()),
                  'area': int(self.toolBarArea(tb).value),
                  'geom': list(tb.geometry().getRect())}
            QSettings().setValue(self._HOUSE_TB_KEY, _json.dumps(st))
        except Exception:
            _crash_log.note_swallowed('mainwindow._save_house_toolbar_pos')

    def _float_house_toolbar(self, rect=None):
        """Float the House toolbar at rect (x, y, w, h), else on the far-left monitor."""
        from PySide6.QtCore import QRect, QPoint
        from PySide6.QtGui import QGuiApplication
        tb = self._house_toolbar
        tb.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        r = QRect(*rect) if rect else None
        if r is None or QGuiApplication.screenAt(r.center()) is None:
            tb.show()
            self._place_far_left(tb)
        else:
            tb.setGeometry(r)
            tb.show()
        self._save_house_toolbar_pos()

    def _dock_house_toolbar(self, area=None):
        tb = self._house_toolbar
        area = area or Qt.ToolBarArea.TopToolBarArea
        if area == Qt.ToolBarArea.TopToolBarArea:
            self.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)
        self.addToolBar(area, tb)
        tb.show()
        self._save_house_toolbar_pos()

    def _restore_house_toolbar_pos(self):
        import json as _json
        raw = QSettings().value(self._HOUSE_TB_KEY, '')
        try:
            st = _json.loads(raw) if raw else None
        except (TypeError, ValueError):
            st = None
        if not isinstance(st, dict):
            return
        try:
            if st.get('floating'):
                self._float_house_toolbar(st.get('geom'))
            else:
                area = Qt.ToolBarArea(int(st.get('area', 4)))
                if area != Qt.ToolBarArea.TopToolBarArea:
                    self.addToolBar(area, self._house_toolbar)
        except Exception:
            _crash_log.note_swallowed('mainwindow._restore_house_toolbar_pos')

    def _build_house_toolbar(self):
        """House toolbar (movable, floatable, remembered): Refresh 3D, next overlap,
        deck cover, room walls / Garage, floor switch (1st / 2nd, floor below ghosted)."""
        tb = QToolBar('House tools', self)
        tb.setObjectName('house_toolbar')
        tb.setMovable(True)
        tb.setFloatable(True)
        tb.setAllowedAreas(Qt.ToolBarArea.AllToolBarAreas)
        self._house_toolbar = tb
        self._tb_btn_refresh = self._tool_btn(
            tb, 'Refresh 3D', 'Rebuild the 3D view from the plan now (F5); opens 3D if closed.',
            slot=self._tb_refresh_3d)
        self._tb_btn_cycle = self._tool_btn(
            tb, 'Next overlap', 'Pick the next item under the cursor (Tab or Alt-click on '
            'the plan), e.g. the upper deck over the 1st-floor deck.', slot=lambda: self._tb_cycle_pick())
        self._tb_btn_cover = self._tool_btn(
            tb, 'Deck cover', 'Awning or pergola over decks drawn against the house '
            '(same setting as Properties and the 3D menu).', filler=self._fill_deck_cover_menu)
        self._tb_btn_walls = self._tool_btn(
            tb, 'Room walls', 'Wall height for the selected room(s): house walls or a '
            'Garage 9-15 ft (10 ft default).', filler=self._fill_room_walls_menu)
        self._tb_btn_garage = self._tool_btn(
            tb, 'Garage door', 'Garage overhead door: 16 x 7 or 9 x 7. Click a garage wall '
            'or room edge to place it; resize it in Properties.',
            filler=self._fill_garage_door_menu)
        # Cape Cod walk wants 1 + 5: Roof style and Dormer outside the 3D menu.
        self._tb_btn_roof_style = self._tool_btn(
            tb, 'Roof style', 'Gable, Hip, Shed, Flat, Gambrel or Mansard: the selected roof '
            'pieces, or the whole building when no roof piece is selected.',
            filler=self._fill_roof_style_menu)
        self._tb_btn_dormer = self._tool_btn(
            tb, 'Dormer', 'Dormer tool: drag a rectangle on a roof (front on the eave side); '
            '3D builds a gable dormer with a window there.', slot=self._act_dormer_tool)
        self._tb_btn_starter = self._tool_btn(
            tb, 'Starter house', 'Beds, baths, stories and garage -> editable rooms.',
            slot=self._act_starter_house)
        tb.addSeparator()
        self._tb_floor = QComboBox()
        self._tb_floor.addItem('All floors', 'all')
        self._tb_floor.addItem('1st floor', 1)
        self._tb_floor.addItem('2nd floor', 2)
        self._tb_floor.setToolTip(
            'Floor to work on. 2nd floor shows the 1st floor faded underneath for '
            'stacking rooms; new rooms go on the floor picked here.')
        self._tb_floor.activated.connect(
            lambda i: self._set_work_floor(self._tb_floor.itemData(i)))
        tb.addWidget(QLabel(' Floor '))
        tb.addWidget(self._tb_floor)
        self._tb_btn_add_floor = self._tool_btn(
            tb, 'Add floor', 'Add a Basement or upper floor and switch to it; new rooms '
            'go on it.', filler=self._fill_add_floor_menu)
        self.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
        tb.topLevelChanged.connect(self._on_house_toolbar_floated)
        tb.orientationChanged.connect(self._save_house_toolbar_pos)
        tb.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        tb.customContextMenuRequested.connect(
            lambda p: self._house_toolbar_menu(tb.mapToGlobal(p)))
        tb.installEventFilter(self)
        self._restore_house_toolbar_pos()
        return tb

    def eventFilter(self, obj, event):
        # A moved floating House toolbar remembers where it was left.
        if (obj is getattr(self, '_house_toolbar', None)
                and event.type() in (QEvent.Type.Move, QEvent.Type.Hide)
                and obj.isFloating()):
            self._save_house_toolbar_pos()
        return super().eventFilter(obj, event)

    def _house_toolbar_menu(self, gpos):
        tb = self._house_toolbar
        menu = QMenu(self)
        if tb.isFloating():
            menu.addAction('Dock the House toolbar', lambda: self._dock_house_toolbar())
        else:
            menu.addAction('Float the House toolbar', lambda: self._float_house_toolbar())
        menu.exec(gpos)
        return menu

    def _on_house_toolbar_floated(self, floating):
        if floating:
            from PySide6.QtCore import QTimer as _QT
            _QT.singleShot(0, self._save_house_toolbar_pos)
        else:
            self._save_house_toolbar_pos()

    _GEOM_KEY = 'main_window_geometry'
    _MAX_KEY = 'main_window_maximized'

    def _save_window_geometry(self):
        """Lake house walk N8: the main window comes back the way it was closed
        (maximized, on the same monitor). Not from headless runs."""
        if os.environ.get('QT_QPA_PLATFORM', '').strip().lower() == 'offscreen':
            return
        try:
            from PySide6.QtCore import QSettings
            s = QSettings()
            s.setValue(self._GEOM_KEY, self.saveGeometry())
            s.setValue(self._MAX_KEY, bool(self.isMaximized()))
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._save_window_geometry')

    def restore_window_geometry(self) -> bool:
        """Put the saved size / monitor back before show(); True when it was maximized
        (main() then shows it maximized). A first launch keeps the default size."""
        try:
            from PySide6.QtCore import QSettings
            s = QSettings()
            g = s.value(self._GEOM_KEY)
            if g:
                self.restoreGeometry(g)
            return str(s.value(self._MAX_KEY, False)).lower() in ('true', '1')
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow.restore_window_geometry')
            return False

    def _fill_prop_window(self, item):
        """Lake house walk N4: window type and sill height in Properties."""
        from items import WindowItem as _W
        if not isinstance(item, _W):
            return
        from viewer3d import window_auto_sill
        prev = self._props_updating
        self._props_updating = True
        try:
            i = self._prop_wtype.findData(getattr(item, 'win_type', 'auto') or 'auto')
            self._prop_wtype.setCurrentIndex(max(0, i))
            sill = getattr(item, 'sill_in', None)
            self._prop_wsill.setValue(float(sill) if sill is not None else 0.0)
            wall_h = float(self._est_ceil_ht.value()) * 12.0
            # Colonial walk bug 3: the head must stay under the top of the window's wall.
            plate = self._window_plate_in(item, wall_h)
            self._prop_wsill.set_limits(
                0.0, max(0.0, plate - float(item.win_height)),
                f'Sill height (a {item.win_height:g} in window under a {plate / 12.0:g} ft wall)')
            from items import _ft
            if sill is None:
                a = window_auto_sill(item.win_height, wall_h)
                self._prop_wsill_hint.setText(
                    f"Auto: sill {_ft(a / 12.0)}, head {_ft((a + item.win_height) / 12.0)}")
            else:
                self._prop_wsill_hint.setText(
                    f"Head {_ft((float(sill) + item.win_height) / 12.0)}. Type 0 for Auto.")
        finally:
            self._props_updating = prev
        self._prop_win_frame.setVisible(True)

    def _window_plate_in(self, item, wall_h):
        """Colonial walk bug 3: the top of the wall a window sits in (its wall's height, the
        Room-tool room's wall height, else the building wall height), inches."""
        try:
            wall = item.host_wall() if getattr(item, 'wall_id', None) else None
            if wall is not None and getattr(wall, 'height_in', None):
                return float(wall.height_in)
            edge = self._opening_room_edge(item)
            if edge is not None and getattr(edge[0], 'height_in', None):
                return float(edge[0].height_in)
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._window_plate_in')
        return float(wall_h or 96.0)

    def _prop_commit_window_type(self, *_):
        if self._props_updating:
            return
        from items import WindowItem as _W
        wins = [i for i in self._canvas.scene().selectedItems() if isinstance(i, _W)]
        if wins:
            self._set_items_attr(wins, 'win_type', self._prop_wtype.currentData() or 'auto',
                                 'Window type')

    def _prop_commit_window_sill(self, *_):
        """Lake house walk N4: one undo step; 0 / Auto clears the typed sill."""
        if self._props_updating:
            return
        from items import WindowItem as _W
        wins = [i for i in self._canvas.scene().selectedItems() if isinstance(i, _W)]
        if not wins:
            return
        v = float(self._prop_wsill.value())
        self._set_items_attr(wins, 'sill_in', None if v < 0.5 else v, 'Window sill')
        if len(wins) == 1:
            self._fill_prop_window(wins[0])

    def _show_flat_pitch(self, flat: bool):
        """Lake house walk carry-over 4: 'Flat (low slope, no pitch)' in place of the
        pitch list on a flat roof piece."""
        lab = self._prop_pitch_form.labelForField(self._prop_pitch)
        for w in (self._prop_pitch, lab):
            if w is not None:
                w.setVisible(not flat)
        self._prop_pitch_flat.setVisible(bool(flat))

    def _after_project_open(self):
        """Lake house walk carry-over 1 / N8: after a drawing opens, upper floors stand on
        the rooms below them and the whole plan is fitted in the view (it reopened zoomed
        into one corner). Fit once more after the window settles its size."""
        try:
            self._restack_upper_floors_on_open()
            self._resync_auto_upper_floors()
            self._fire_rate_garage_doors_on_open()
            # after the building block (roof style) is read from the file
            QTimer.singleShot(0, self._warn_dormers_on_flat_roof)
            self._canvas.zoom_fit()
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._after_project_open')
        QTimer.singleShot(0, self._canvas, self._canvas.zoom_fit)

    def _dormer_host_style(self, dormer):
        """Roof style under a dormer piece: the drawn roof piece under its centre (its own
        style, or the building's), else the building's roof style."""
        from items import parse_story
        c = dormer.sceneBoundingRect().center()
        st = parse_story(getattr(dormer, 'story', 1), 1)
        bldg = self._plan_roof_style()
        for it in self._canvas.scene().items():
            if (it is dormer or getattr(it, 'item_type', None) != 'roof'
                    or getattr(it, 'dormer', False)
                    or parse_story(getattr(it, 'story', 1), 1) != st):
                continue
            if it.sceneBoundingRect().contains(c):
                return getattr(it, 'roof_style', '') or bldg
        return bldg

    def _warn_dormers_on_flat_roof(self, *_):
        """Colonial walk bug 7: a dormer on a flat roof gets a warning in the status bar
        (non-blocking, once per dormer until it moves onto a sloped roof)."""
        if getattr(self, '_dormer_warn_busy', False):
            return
        self._dormer_warn_busy = True
        try:
            for it in self._canvas.scene().items():
                if getattr(it, 'item_type', None) != 'roof' or not getattr(it, 'dormer', False):
                    continue
                flat = self._dormer_host_style(it) == 'flat'
                if flat and not getattr(it, '_flat_warned', False):
                    it._flat_warned = True
                    self._last_dormer_warning = (
                        'Dormer on a flat roof: a dormer sits in a sloped roof (it has no '
                        'slope here to tie its cheeks and valleys into). Change the roof '
                        'under it to Gable, Hip or Shed, or remove the dormer.')
                    self.statusBar().showMessage(self._last_dormer_warning, 15000)
                elif not flat:
                    it._flat_warned = False
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._warn_dormers_on_flat_roof')
        finally:
            self._dormer_warn_busy = False

    def _fire_rate_garage_doors_on_open(self):
        """Colonial walk bug 8: a drawing saved with a plain interior door between the garage
        and the house opens with it as a solid exterior-grade door (IRC R302.5.1)."""
        try:
            from canvas import fire_rate_garage_door
            from items import DoorItem as _D
            for it in self._canvas.scene().items():
                if isinstance(it, _D):
                    fire_rate_garage_door(it)
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._fire_rate_garage_doors_on_open')

    def _plan_story_dicts(self):
        """(item, dict) for the top-level rooms and walls of the plan."""
        out = []
        for it in self._canvas.scene().items():
            if (getattr(it, 'item_type', '') in ('room', 'wall') and hasattr(it, 'to_dict')
                    and it.parentItem() is None):
                try:
                    out.append((it, it.to_dict()))
                except Exception:
                    _crash_log.note_swallowed('mainwindow.MainWindow._plan_story_dicts')
        return out

    def _upper_floor_restack(self, room, new_state):
        """Lake house walk carry-over 1: [(item, old elev, new elev)] for the rooms and
        walls on the floor above that stand on room (their elevation is Auto, the story
        default, or the room's old top) once room takes new_state (story, elev, height...)."""
        try:
            from items import parse_story, write_story
            from viewer3d import floor_elevation_below, _auto_upper_elev
            wall_h = float(self._est_ceil_ht.value()) * 12.0
            pairs = self._plan_story_dicts()
            rd = next((d for i, d in pairs if i is room), None)
            if rd is None:
                return []
            st_new, ev, ht = new_state[0], new_state[1], new_state[2]
            nd = dict(rd)
            nd.pop('_story', None)
            write_story(nd, st_new)
            for k, v in (('elev_in', ev), ('height_in', ht)):
                if v is None:
                    nd.pop(k, None)
                else:
                    nd[k] = float(v)
            dicts = [d for _i, d in pairs]
            new_dicts = [nd if d is rd else d for d in dicts]
            st = parse_story(getattr(room, 'story', 1), 1)
            out = []
            for it, d in pairs:
                if it is room or parse_story(getattr(it, 'story', 1), 1) != st + 1:
                    continue
                oz = floor_elevation_below(d, dicts, wall_h)
                nz = floor_elevation_below(d, new_dicts, wall_h)
                if oz is None or nz is None or abs(nz - oz) < 0.5:
                    continue
                own = getattr(it, 'elev_in', None)
                if (own is None or abs(float(own) - oz) < 0.5
                        or _auto_upper_elev(own, st + 1, wall_h)):
                    out.append((it, own, float(nz)))
            return out
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._upper_floor_restack')
            return []

    def _restack_upper_floors_on_open(self):
        """Lake house walk carry-over 1: an upper floor saved at the story default over a
        taller room below (the walk's 2nd floor at 8 ft over the 9 ft Living) opens standing
        on that room, the same height 3D builds it at, so Properties shows 9 ft too."""
        try:
            from items import parse_story
            from viewer3d import floor_elevation_below, _auto_upper_elev
            wall_h = float(self._est_ceil_ht.value()) * 12.0
            pairs = self._plan_story_dicts()
            dicts = [d for _i, d in pairs]
            for it, d in sorted(pairs, key=lambda p: parse_story(getattr(p[0], 'story', 1), 1)):
                st = parse_story(getattr(it, 'story', 1), 1)
                own = getattr(it, 'elev_in', None)
                if st < 2 or own is None or not _auto_upper_elev(own, st, wall_h):
                    continue
                z = floor_elevation_below(d, dicts, wall_h)
                if z is not None and z > float(own) + 0.5:
                    it.elev_in = float(z)
                    d['elev_in'] = float(z)
                    it.update()
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._restack_upper_floors_on_open')

    def _auto_floor_flag(self, item, z, wall_h):
        """Colonial walk bug 1: True when an upper-floor room / wall is at Auto (stands on
        the room below). Set once from what it holds (no elevation, the story default, or
        already the height of the room below), then kept until a height is typed."""
        flag = getattr(item, '_elev_auto', None)
        if flag is not None:
            return bool(flag)
        from items import parse_story
        from viewer3d import _auto_upper_elev
        own = getattr(item, 'elev_in', None)
        st = parse_story(getattr(item, 'story', 1), 1)
        auto = (own is None or _auto_upper_elev(own, st, wall_h)
                or (z is not None and abs(float(own) - float(z)) < 0.5))
        item._elev_auto = bool(auto)
        return item._elev_auto

    def _resync_auto_upper_floors(self, *_):
        """Colonial walk bug 1: after every plan change (draw, resize, move, undo / redo,
        a wall height below) an upper floor at Auto stands on the room below it again, so
        resizing a 2nd-floor room never freezes it at 8 ft. Typed heights are left alone."""
        if getattr(self, '_auto_floor_busy', False):
            return
        try:
            from items import parse_story
            sc = self._canvas.scene()
            if not any(getattr(it, 'item_type', '') in ('room', 'wall')
                       and parse_story(getattr(it, 'story', 1), 1) >= 2
                       and it.parentItem() is None for it in sc.items()):
                return
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._resync_auto_upper_floors')
            return
        self._auto_floor_busy = True
        changed = []
        try:
            from viewer3d import floor_elevation_below, _story_z0
            wall_h = float(self._est_ceil_ht.value()) * 12.0
            pairs = self._plan_story_dicts()
            dicts = [d for _i, d in pairs]
            ups = [(it, d) for it, d in pairs if parse_story(getattr(it, 'story', 1), 1) >= 2]
            for it, d in sorted(ups, key=lambda p: parse_story(getattr(p[0], 'story', 1), 1)):
                st = parse_story(getattr(it, 'story', 1), 1)
                z = floor_elevation_below(d, dicts, wall_h)
                if z is None:
                    z = _story_z0(st, wall_h)
                if not self._auto_floor_flag(it, z, wall_h):
                    continue
                own = getattr(it, 'elev_in', None)
                if own is None or abs(float(own) - float(z)) > 0.5:
                    it.elev_in = float(z)
                    d['elev_in'] = float(z)
                    it.update()
                    changed.append(it)
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._resync_auto_upper_floors')
        finally:
            self._auto_floor_busy = False
        if changed:
            try:
                sel = self._canvas.scene().selectedItems()
                if len(sel) == 1 and sel[0] in changed:
                    prev = self._props_updating
                    self._props_updating = True
                    try:
                        self._fill_prop_elev(sel[0])
                    finally:
                        self._props_updating = prev
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._resync_auto_upper_floors')

    def _upper_floor_hint(self, item):
        """Lake house walk N9: the Properties line under Floor for an upper-floor room or
        wall: which room below it stands on and that the height follows it."""
        try:
            from items import parse_story, _ft
            from viewer3d import floor_elevation_below, room_below
            st = parse_story(getattr(item, 'story', 1), 1)
            if st < 2:
                return ''
            wall_h = float(self._est_ceil_ht.value()) * 12.0
            pairs = self._plan_story_dicts()
            d = next((dd for i, dd in pairs if i is item), None)
            if d is None:
                return ''
            dicts = [dd for _i, dd in pairs]
            z = floor_elevation_below(d, dicts, wall_h)
            below = room_below(d, dicts, wall_h)
            if z is None or below is None:
                return 'No room below on the floor under this one.'
            name = str(below.get('label') or '').strip() or 'the room'
            # Colonial walk bugs 1-2: Auto is a setting (it follows the room below through
            # resizes and moves), not whatever number happens to match.
            if self._auto_floor_flag(item, z, wall_h):
                return (f"Auto ({_ft(z / 12.0)}): stands on {name} below and "
                        f"follows its wall height.")
            return (f"Typed. {name} below tops out at {_ft(z / 12.0)}; clear the box or "
                    f"type Auto (or 0) to go back to Auto.")
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._upper_floor_hint')
            return ''

    def _upper_floor_elev_on_draw(self, item):
        """Barndo walk bug 8: a room or wall drawn on an upper floor at the story default
        stands on the room below it (the top of a 9 ft Great Room, not 8 ft into it), so
        Properties and 3D show the same floor height. Only ever raised."""
        try:
            from items import parse_story
            story = parse_story(getattr(item, 'story', 1), 1)
            if story < 2 or getattr(item, 'item_type', '') not in ('room', 'wall'):
                return
            from viewer3d import floor_elevation_below, _auto_upper_elev
            wall_h = float(self._est_ceil_ht.value()) * 12.0
            own = getattr(item, 'elev_in', None)
            if own is not None and not _auto_upper_elev(own, story, wall_h):
                return
            d = item.to_dict()
            dicts = [it.to_dict() for it in self._canvas.scene().items()
                     if getattr(it, 'item_type', '') == 'room' and it is not item
                     and hasattr(it, 'to_dict')]
            z = floor_elevation_below(d, dicts, wall_h)
            if z is not None and z > float(own or 0.0) + 0.5:
                item.elev_in = float(z)
                item.update()
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._upper_floor_elev_on_draw')

    def _on_elev_story_changed(self, idx: int):
        if idx == 1 and self._elev_floor.value() < 1.0:
            ceil = 9.0
            if hasattr(self, '_est_ceil_ht'):
                ceil = float(self._est_ceil_ht.value()) or 9.0
            self._elev_floor.setValue(ceil * 12.0)
        elif idx != 1 and self._elev_floor.value() > 0.5:
            # Dutch Colonial walk bug: picking 1st floor or Basement in the Design tab
            # drops the 2nd floor's height, the same as the floor switcher.
            self._elev_floor.setValue(0.0)
        self._on_elev_changed()

    def _on_elev_changed(self, *_):
        c = self._canvas
        from items import index_to_story as _idx_story
        c._elev_story = _idx_story(self._cmb_elev_story.currentIndex())
        c._elev_floor_in = self._elev_floor.value()
        c._elev_wall_in = self._elev_wall.value()
        c._elev_plate_in = self._elev_plate.value()
        c._elev_peak_in = self._elev_peak.value()
        c._roof_ridge = 'x' if self._cmb_ridge.currentIndex() == 1 else 'y'
        prev = getattr(c, '_preview', None)
        from items import RoomItem, RoofItem, WallItem
        if isinstance(prev, (RoomItem, WallItem, RoofItem)):
            c._apply_draw_elev(prev)
            prev.update()

    # ── Empty sheet ───────────────────────────────────────────────────────────

    def _build_sheet_start(self):
        """House, pole barn, or a blank sheet, until the plan has structure."""
        vp = self._canvas.viewport()
        box = QFrame(vp)
        box.setObjectName('sheet_start')
        box.setStyleSheet(
            'QFrame#sheet_start { background: #161616; border: 1px solid #333;'
            ' border-radius: 8px; }'
            'QLabel#sheet_title { color: #f2f2f2; font-size: 14pt;'
            ' font-weight: 600; background: transparent; }'
            'QLabel#sheet_sub { color: #9a9a9a; font-size: 9pt;'
            ' background: transparent; }'
            'QPushButton#sheet_btn { background: #1c1c1c; color: #eee;'
            ' border: 1px solid #3a3a3a; border-radius: 4px;'
            ' padding: 8px 12px; text-align: left; font-size: 10pt; }'
            'QPushButton#sheet_btn:hover { border-color: #c85a14;'
            ' background: #24180f; }'
        )
        lay = QVBoxLayout(box)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)
        title = QLabel('Start a plan')
        title.setObjectName('sheet_title')
        sub = QLabel('Pick a building, or start from a blank sheet at the origin.')
        sub.setObjectName('sheet_sub')
        sub.setWordWrap(True)
        lay.addWidget(title)
        lay.addWidget(sub)
        house = QPushButton('House')
        house.setToolTip('24 by 40 ft, two bedrooms and one bath.')
        house.clicked.connect(self._start_house)
        pole = QPushButton('Pole barn')
        pole.setToolTip('30 by 40 ft, 12 ft eave, with a shop and office.')
        pole.clicked.connect(self._start_pole)
        blank = QPushButton('Blank plan')
        blank.setToolTip('Keep this sheet empty and frame the origin.')
        blank.clicked.connect(self._start_blank)
        for b in (house, pole, blank):
            b.setObjectName('sheet_btn')
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            lay.addWidget(b)
        # Lake house walk findability 1: recent drawings, one click each (File > Open
        # Recent's list; opening one does not touch the Open folder setting).
        self._sheet_recent_title = QLabel('Recent')
        self._sheet_recent_title.setObjectName('sheet_sub')
        lay.addWidget(self._sheet_recent_title)
        self._sheet_recent_box = QWidget()
        self._sheet_recent_box.setStyleSheet('background: transparent;')
        rl = QVBoxLayout(self._sheet_recent_box)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(4)
        lay.addWidget(self._sheet_recent_box)
        box.setFixedWidth(300)
        box.adjustSize()
        self._sheet_start = box
        self._sheet_blank = False
        self._sheet_resize = _ViewportResizeFilter(self)
        vp.installEventFilter(self._sheet_resize)
        self._canvas.scene().changed.connect(self._refresh_sheet_start)
        self._place_sheet_start()
        self._refresh_sheet_start()

    _SHEET_RECENT_MAX = 5

    def _fill_sheet_recent(self):
        """Lake house walk findability 1: up to five recent .acad drawings on the Start
        card (only files that still exist)."""
        box = getattr(self, '_sheet_recent_box', None)
        if box is None:
            return
        try:
            paths = [p for p in self._recent_paths() if os.path.isfile(p)][:self._SHEET_RECENT_MAX]
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._fill_sheet_recent')
            paths = []
        if getattr(self, '_sheet_recent_shown', None) == paths:
            return
        self._sheet_recent_shown = list(paths)
        lay = box.layout()
        while lay.count():
            it = lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        self._sheet_recent_btns = []
        for p in paths:
            b = QPushButton(_qt_amp(Path(p).name))
            b.setObjectName('sheet_btn')
            b.setProperty('recent_path', p)
            b.setToolTip(p)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(self._on_sheet_recent_clicked)
            lay.addWidget(b)
            self._sheet_recent_btns.append(b)
        self._sheet_recent_title.setVisible(bool(paths))
        box.setVisible(bool(paths))
        sb = getattr(self, '_sheet_start', None)
        if sb is not None:
            sb.adjustSize()

    def _place_sheet_start(self):
        box = getattr(self, '_sheet_start', None)
        if box is None:
            return
        vp = self._canvas.viewport()
        box.adjustSize()
        box.move(
            max(8, (vp.width() - box.width()) // 2),
            max(8, (vp.height() - box.height()) // 2))

    def _sheet_has_structure(self) -> bool:
        from items import RoomItem, RoofItem, WallItem, PostItem, JoistFillItem
        for it in self._canvas.scene().items():
            if isinstance(it, (RoomItem, RoofItem, WallItem, PostItem, JoistFillItem)):
                return True
        return False

    def _refresh_sheet_start(self, *_args):
        box = getattr(self, '_sheet_start', None)
        if box is None:
            return
        show = (not self._sheet_blank) and (not self._sheet_has_structure())
        if show:
            self._fill_sheet_recent()
        # isHidden tracks the card itself. isVisible also depends on the
        # main window, which is still closed while the app is starting.
        if box.isHidden() == show:
            box.setVisible(show)
        if show and not box.isHidden():
            self._place_sheet_start()

    def _load_preset_by_label(self, label: str) -> bool:
        """Select a preset in the estimator and draw it."""
        want = _norm_preset_label(label)
        for gi, (_name, presets) in enumerate(_EST_PRESET_GROUPS):
            for pi, (plabel, preset) in enumerate(presets):
                aliases = [plabel, *list((preset or {}).get('_aka') or [])]
                if not any(a == label or _norm_preset_label(a) == want for a in aliases):
                    continue
                self._est_preset_cat.setCurrentIndex(gi)
                if self._est_preset_sel.currentIndex() != pi:
                    self._est_preset_sel.setCurrentIndex(pi)
                self._est_apply_preset(preset)
                return True
        return False

    def _start_house(self):
        self._load_preset_by_label('House 2BR/1BA - 24x40')

    def _start_pole(self):
        """Replace the current plan with a fresh pole-barn drawing.

        This is a Start-a-plan action (sibling of House and Blank plan),
        not "add a pole barn onto the current site." Estimator preset
        apply keeps operator items when switching presets, which is why
        a kept 3D dialog used to show both models; we still clear the
        sheet first. If the drawing has unsaved changes, prompt exactly
        as File > New. Cancel leaves the drawing untouched.
        """
        if not self._confirm_save_discard_cancel('starting a pole barn plan'):
            return
        self._canvas.new_project()
        try:
            self._clear_estimate_results()
        except Exception:
            pass
        self._sheet_blank = False
        self._load_preset_by_label('30x40x12 + Shop/Office')
        self._refresh_sheet_start()
        try:
            self._sync_title()
        except Exception:
            pass

    def _start_blank(self):
        self._sheet_blank = True
        self._refresh_sheet_start()
        self._canvas.centerOn(0, 0)

    # ── Design tab callbacks ──────────────────────────────────────────────────

    def _on_snap_changed(self, idx: int):
        self._canvas._snap = _SNAP_IN[idx] if idx < len(_SNAP_IN) else 12

    def _set_grid_visible(self, on: bool):
        """One grid state for the Home and Page Grid buttons (CP-UI-057)."""
        on = bool(on)
        self._canvas.toggle_grid(on)
        for name in ('_btn_hgrid', '_btn_pgrid'):
            b = getattr(self, name, None)
            if b is not None and b.isChecked() != on:
                b.blockSignals(True)
                b.setChecked(on)
                b.blockSignals(False)

    def _on_snap_toggle(self, on: bool):
        self._canvas._snap_enabled = on

    def _on_wall_type_changed(self, idx: int):
        keys = list(WALL_TYPES.keys())
        self._canvas._wall_type = keys[idx] if idx < len(keys) else 'interior'

    def _on_shape_type_changed(self, idx: int):
        self._canvas._shape_type = 'ellipse' if idx == 1 else 'rect'

    def _on_line_style_changed(self, idx: int):
        styles = ['solid', 'dash', 'dot']
        self._canvas._line_style = styles[idx] if idx < len(styles) else 'solid'

    def _on_text_size_changed(self, idx: int):
        sizes = [6, 8, 10, 12, 14, 18, 24, 36]
        self._canvas._text_size = sizes[idx] if idx < len(sizes) else 12

    def _on_door_width_changed(self, idx: int):
        self._canvas._door_width = _DOOR_W_IN[idx] if idx < len(_DOOR_W_IN) else 36
        # Cape Cod walk bug 6: an OHD width picked on a swing style is an overhead garage
        # door 7 ft tall, not a 9 ft wide swing door 6' 8" tall (an overhead pick keeps
        # its own height).
        txt = self._cmb_door.itemText(idx)
        if 'OHD' in txt and self._canvas._door_style != 'overhead':
            j = self._cmb_door_style.findData('overhead')
            if j >= 0 and self._cmb_door_style.currentIndex() != j:
                self._cmb_door_style.blockSignals(True)
                self._cmb_door_style.setCurrentIndex(j)
                self._cmb_door_style.blockSignals(False)
            self._canvas._door_style = 'overhead'
            self._canvas._door_height = 84
        elif 'OHD' not in txt and self._canvas._door_style == 'overhead':
            want = 'entry' if 'entry' in txt.lower() else 'interior'
            j = self._cmb_door_style.findData(want)
            if j >= 0 and self._cmb_door_style.currentIndex() != j:
                self._cmb_door_style.blockSignals(True)
                self._cmb_door_style.setCurrentIndex(j)
                self._cmb_door_style.blockSignals(False)
            self._canvas._door_style = want
            self._canvas._door_height = 80

    def _on_door_style_changed(self, idx: int):
        from door_styles import preset_for
        style = self._cmb_door_style.itemData(idx) or 'interior'
        self._canvas._door_style = style
        w, h = preset_for(style)
        self._canvas._door_height = h
        if int(w) in _DOOR_W_IN:
            if self._cmb_door.currentIndex() == _DOOR_W_IN.index(int(w)):
                self._on_door_width_changed(self._cmb_door.currentIndex())
            else:
                self._cmb_door.setCurrentIndex(_DOOR_W_IN.index(int(w)))
        else:
            self._canvas._door_width = w

    def _reset_door_tool_from_overhead(self):
        """Lake house walk N1: the Door tool after a Garage door (OHD) placement is a
        standard interior door again (Single, Interior, 2'-8"), not stuck on Overhead."""
        try:
            if self._cmb_opening_kind.currentIndex() != 0:
                self._cmb_opening_kind.setCurrentIndex(0)
            k = self._cmb_door_type.findData('single')
            if k >= 0 and self._cmb_door_type.currentIndex() != k:
                self._cmb_door_type.blockSignals(True)
                self._cmb_door_type.setCurrentIndex(k)
                self._cmb_door_type.blockSignals(False)
            self._canvas._door_type = 'single'
            j = self._cmb_door_style.findData('interior')
            if j >= 0:
                self._cmb_door_style.blockSignals(True)
                self._cmb_door_style.setCurrentIndex(j)
                self._cmb_door_style.blockSignals(False)
                self._on_door_style_changed(j)          # Interior 2'-8" x 6'-8"
            self._canvas._door_style_user = False
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._reset_door_tool_from_overhead')

    def _on_door_type_changed(self, idx: int):
        """Barndo walk bug 6: the Door tool's type. Overhead picks the overhead style (and
        its size); double / slider start at a pair-sized opening."""
        kind = self._cmb_door_type.itemData(idx) or 'single'
        self._canvas._door_type = 'single' if kind == 'overhead' else kind
        cur = self._cmb_door_style.currentData()
        if kind == 'overhead' and cur != 'overhead':
            j = self._cmb_door_style.findData('overhead')
            if j >= 0:
                self._cmb_door_style.setCurrentIndex(j)
            return
        if kind != 'overhead' and cur == 'overhead':
            j = self._cmb_door_style.findData('entry')
            if j >= 0:
                self._cmb_door_style.setCurrentIndex(j)
        want = {'double': 72, 'slider': 72}.get(kind)
        if want and float(self._canvas._door_width) < 48 and want in _DOOR_W_IN:
            self._cmb_door.setCurrentIndex(_DOOR_W_IN.index(want))

    def _on_opening_kind_changed(self, idx: int):
        cased = idx == 1
        self._canvas._opening_kind = 'cased' if cased else 'door'
        self._cmb_door.setVisible(not cased)
        self._cmb_door_type.setVisible(not cased)
        self._cmb_door_style.setVisible(not cased)
        self._cmb_cased.setVisible(cased)
        if cased:
            self._on_cased_width_changed(self._cmb_cased.currentIndex())
        else:
            self._spn_cased.setVisible(False)
            self._on_door_width_changed(self._cmb_door.currentIndex())

    def _on_cased_width_changed(self, idx: int):
        custom = idx >= len(_CASED_W_IN)
        self._spn_cased.setVisible(custom)
        if custom:
            self._canvas._door_width = self._spn_cased.value()
        else:
            self._canvas._door_width = _CASED_W_IN[idx] if idx < len(_CASED_W_IN) else 36
            self._spn_cased.blockSignals(True)
            self._spn_cased.setValue(int(self._canvas._door_width))
            self._spn_cased.blockSignals(False)

    def _on_cased_custom_changed(self, value: int):
        if self._cmb_opening_kind.currentIndex() == 1:
            self._canvas._door_width = value

    def _prop_commit_cased_header(self, checked: bool):
        if getattr(self, '_props_updating', False):
            return
        from items import CasedOpeningItem as _CasedItem
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], _CasedItem):
            return
        item = items[0]
        old = bool(item.show_header)
        new = bool(checked)
        if old == new:
            return
        def _a(it=item, v=new):
            it.show_header = v; it.update()
        def _r(it=item, v=old):
            it.show_header = v; it.update()
        _a()
        self._canvas._undo_stack.push(_PropCmd('Cased opening header', _a, _r))

    def _prop_commit_bearing(self, state: int):
        if getattr(self, '_props_updating', False):
            return
        from items import WallItem as _WallItem
        items = self._canvas.scene().selectedItems()
        if len(items) != 1 or not isinstance(items[0], _WallItem):
            return
        item = items[0]
        if state in (Qt.CheckState.Checked, 2):
            new = True
        elif state in (Qt.CheckState.Unchecked, 0):
            new = False
        else:
            new = None
        old = getattr(item, 'bearing', None)
        if old is new:
            return
        def _a(it=item, v=new):
            it.bearing = v
            it.update()
        def _r(it=item, v=old):
            it.bearing = v
            it.update()
        _a()
        self._canvas._undo_stack.push(_PropCmd('Wall bearing', _a, _r))
        if hasattr(item, 'info_str'):
            self._prop_info.setText(item.info_str())

    def _on_joist_sp_changed(self, idx: int):
        self._canvas._joist_spacing = _JOIST_SP_IN[idx] if idx < len(_JOIST_SP_IN) else 16

    def _on_joist_dir_changed(self, idx: int):
        self._canvas._joist_direction = 'h' if idx == 0 else 'v'

    def _on_post_size_changed(self, idx: int):
        if idx == 3:
            val, ok = QInputDialog.getDouble(
                self, 'Post Size', 'Enter post size (inches):', 3.5, 0.5, 48, 2)
            if ok:
                self._canvas._post_size = val
        else:
            self._canvas._post_size = _POST_SIZES[idx] if idx < len(_POST_SIZES) else 3.5

    # ── Page tab callbacks ────────────────────────────────────────────────────

    def _apply_page_defaults(self):
        """Called once after all widgets exist to push initial scale/paper."""
        self._cmb_scale.setCurrentIndex(3)   # 1/4"=1ft
        self._cmb_paper.setCurrentIndex(0)   # Letter
        # Push to canvas (signals may not fire if indices were already at these values)
        self._on_scale_changed(3)
        self._on_paper_changed(0)

    def _on_scale_changed(self, idx: int):
        name, ratio = _SCALE_OPTIONS[idx]
        self._canvas.set_scale(ratio)
        short = name.split('(')[0].strip()
        if hasattr(self, '_scale_lbl'):
            self._scale_lbl.setText(f'Scale: {short}')

    def _on_paper_changed(self, idx: int):
        _, pw, ph = _PAPER_SIZES[idx]
        if hasattr(self, '_btn_land') and self._btn_land.isChecked():
            pw, ph = ph, pw
        self._canvas.set_paper(pw, ph)

    def _on_orient_changed(self, _portrait: bool):
        self._on_paper_changed(self._cmb_paper.currentIndex())

    def _on_rulers_toggled(self, visible: bool):
        self._h_ruler.setVisible(visible)
        self._v_ruler.setVisible(visible)
        self._ruler_corner.setVisible(visible)

    def _on_canvas_scale_changed(self, ratio: float):
        """Update scale combo when canvas scale changes (e.g. after file load)."""
        for i, (_, r) in enumerate(_SCALE_OPTIONS):
            if abs(r - ratio) < 0.01:
                self._cmb_scale.blockSignals(True)
                self._cmb_scale.setCurrentIndex(i)
                self._cmb_scale.blockSignals(False)
                break
        short = next((n.split('(')[0].strip() for n, r in _SCALE_OPTIONS
                      if abs(r - ratio) < 0.01), f'1:{ratio:.0f}')
        if hasattr(self, '_scale_lbl'):
            self._scale_lbl.setText(f'Scale: {short}')

    # ── Selection helpers ─────────────────────────────────────────────────────

    def _select_all(self):
        from PySide6.QtWidgets import QApplication, QAbstractSpinBox, QTextEdit, QPlainTextEdit
        fw = QApplication.focusWidget()
        if isinstance(fw, (QLineEdit, QAbstractSpinBox, QTextEdit, QPlainTextEdit)):
            fw.selectAll()
            return
        for item in self._canvas.scene().items():
            if item.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable:
                item.setSelected(True)

    def _select_all_lines(self):
        from items import WallItem, DimensionItem
        for item in self._canvas.scene().items():
            item.setSelected(isinstance(item, (WallItem, DimensionItem)))

    def _group_selected(self):
        self._canvas.group_selected()

    def _ungroup_selected(self):
        self._canvas.ungroup_selected()

    def _delete_selected(self):
        self._canvas.delete_selected()

    # ── Alignment & distribution ───────────────────────────────────────────────

    def _align_items(self, mode: str):
        """Align or distribute selected items.
        mode: left | right | top | bottom | center_h | center_v | dist_h | dist_v
        """
        items = [i for i in self._canvas.scene().selectedItems()
                 if hasattr(i, 'to_dict')]
        if len(items) < 2:
            return
        if mode in ('dist_h', 'dist_v') and len(items) < 3:
            return

        rects    = [item.sceneBoundingRect() for item in items]
        old_pos  = [item.pos() for item in items]
        new_pos  = list(old_pos)          # will be replaced per-mode

        if mode == 'left':
            tx = min(r.left() for r in rects)
            new_pos = [p + QPointF(tx - r.left(), 0)
                       for p, r in zip(old_pos, rects)]

        elif mode == 'right':
            tx = max(r.right() for r in rects)
            new_pos = [p + QPointF(tx - r.right(), 0)
                       for p, r in zip(old_pos, rects)]

        elif mode == 'top':
            ty = min(r.top() for r in rects)
            new_pos = [p + QPointF(0, ty - r.top())
                       for p, r in zip(old_pos, rects)]

        elif mode == 'bottom':
            ty = max(r.bottom() for r in rects)
            new_pos = [p + QPointF(0, ty - r.bottom())
                       for p, r in zip(old_pos, rects)]

        elif mode == 'center_h':
            tx = sum(r.center().x() for r in rects) / len(rects)
            new_pos = [p + QPointF(tx - r.center().x(), 0)
                       for p, r in zip(old_pos, rects)]

        elif mode == 'center_v':
            ty = sum(r.center().y() for r in rects) / len(rects)
            new_pos = [p + QPointF(0, ty - r.center().y())
                       for p, r in zip(old_pos, rects)]

        elif mode == 'dist_h':
            order  = sorted(range(len(items)), key=lambda i: rects[i].left())
            s_it   = [items[i] for i in order]
            s_rc   = [rects[i] for i in order]
            s_op   = [old_pos[i] for i in order]
            span   = s_rc[-1].right() - s_rc[0].left()
            tw     = sum(r.width() for r in s_rc)
            gap    = (span - tw) / (len(s_it) - 1)
            cur_x  = s_rc[0].left()
            new_pos_map = {}
            for it, rc, op in zip(s_it, s_rc, s_op):
                new_pos_map[id(it)] = op + QPointF(cur_x - rc.left(), 0)
                cur_x += rc.width() + gap
            new_pos = [new_pos_map[id(it)] for it in items]

        elif mode == 'dist_v':
            order  = sorted(range(len(items)), key=lambda i: rects[i].top())
            s_it   = [items[i] for i in order]
            s_rc   = [rects[i] for i in order]
            s_op   = [old_pos[i] for i in order]
            span   = s_rc[-1].bottom() - s_rc[0].top()
            th     = sum(r.height() for r in s_rc)
            gap    = (span - th) / (len(s_it) - 1)
            cur_y  = s_rc[0].top()
            new_pos_map = {}
            for it, rc, op in zip(s_it, s_rc, s_op):
                new_pos_map[id(it)] = op + QPointF(0, cur_y - rc.top())
                cur_y += rc.height() + gap
            new_pos = [new_pos_map[id(it)] for it in items]

        data = [(it, op, np) for it, op, np in zip(items, old_pos, new_pos)
                if op != np]
        if data:
            self._canvas._undo_stack.push(_MoveCmd(data))

    # ── Clipboard ────────────────────────────────────────────────────────────────

    def _copy_selected(self):
        sel = self._canvas.scene().selectedItems()
        if not sel:
            return
        self._clipboard = []
        for item in sel:
            if hasattr(item, 'to_dict'):
                d = item.to_dict()
                d['layer_idx'] = getattr(item, '_layer_idx', 0)
                self._clipboard.append(d)

    def _cut_selected(self):
        self._copy_selected()
        self._canvas.delete_selected()

    def _paste_from_clipboard(self):
        if self._clipboard:
            self._canvas.paste_items(self._clipboard)

    def _duplicate_selected(self):
        self._copy_selected()
        self._paste_from_clipboard()

    # ── Z-order / layer assignment ─────────────────────────────────────────────────

    def _bring_to_front(self):
        items = self._canvas.scene().selectedItems()
        if not items:
            return
        max_z = max((i.zValue() for i in self._canvas.scene().items()), default=0)
        for item in items:
            item.setZValue(max_z + 1)

    def _send_to_back(self):
        items = self._canvas.scene().selectedItems()
        if not items:
            return
        min_z = min((i.zValue() for i in self._canvas.scene().items()), default=0)
        for item in items:
            item.setZValue(min_z - 1)

    def _move_selected_to_layer(self, idx: int):
        layers = self._canvas.get_layers()
        if idx < 0 or idx >= len(layers):
            return
        layer = layers[idx]
        for item in self._canvas.scene().selectedItems():
            item._layer_idx = idx
            item.setVisible(layer['visible'])
            item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable,
                         not layer['locked'])
            item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable,
                         not layer['locked'])

    # ── Context menus ──────────────────────────────────────────────────────────────

    @staticmethod
    def _pickable(it) -> bool:
        """A plan item a click can select: shown, selectable, not a faded other floor."""
        from PySide6.QtWidgets import QGraphicsItem as _QGI
        if not hasattr(it, 'to_dict') or not it.isVisible():
            return False
        if getattr(it, '_plan_ghost', False):
            return False
        return bool(it.flags() & _QGI.GraphicsItemFlag.ItemIsSelectable)

    def _context_pick(self, scene_pos):
        """The item a right-click targets (Cape Cod walk bug 2).

        Faded rooms of the floor below and hidden floors are skipped (on the 2nd floor
        the 1st-floor room under the cursor took the click, could not be selected, and
        the menu lost the room). An item already selected under the cursor keeps the
        selection. Inside a room, a roof piece drawn over it gives way to the room
        unless the click is on the roof's outline (12 in)."""
        from items import RoofItem, RoomItem
        cands = [it for it in self._canvas.scene().items(scene_pos) if self._pickable(it)]
        if not cands:
            near = self._pick_near(scene_pos)
            return near if near is not None and self._pickable(near) else None
        for it in cands:
            if it.isSelected():
                return it
        top = cands[0]
        if isinstance(top, RoofItem):
            rooms = [it for it in cands if isinstance(it, RoomItem)]
            if rooms:
                r = top.sceneBoundingRect()
                edge = min(scene_pos.x() - r.left(), r.right() - scene_pos.x(),
                           scene_pos.y() - r.top(), r.bottom() - scene_pos.y())
                if edge > 12.0:
                    return rooms[0]
        return top

    def _pick_near(self, scene_pt, radius: float = 8.0):
        """Return the topmost CAD item within a small radius of a scene point."""
        from PySide6.QtCore import QRectF
        r = QRectF(scene_pt.x() - radius, scene_pt.y() - radius,
                   radius * 2, radius * 2)
        for it in self._canvas.scene().items(r):
            if self._pickable(it):
                return it
        return None

    def _focus_properties(self):
        """Reveal and raise the Properties dock for the current selection."""
        dock = getattr(self, '_properties_dock', None)
        if dock is not None:
            dock.show()
            dock.raise_()
        # Make sure the panel reflects the current selection
        self._on_selection_changed(self._canvas.scene().selectedItems())

    def _select_similar(self):
        """Select every item of the same type(s) as the current selection."""
        sel = self._canvas.scene().selectedItems()
        types = {type(i) for i in sel}
        if not types:
            return
        self._canvas.scene().clearSelection()
        for it in self._canvas.scene().items():
            if type(it) in types and hasattr(it, 'to_dict'):
                it.setSelected(True)

    def _zoom_to_selection(self):
        """Fit the view to the current selection."""
        sel = self._canvas.scene().selectedItems()
        if not sel:
            return
        rect = QRectF()
        for it in sel:
            rect = rect.united(it.sceneBoundingRect())
        if rect.isValid() and rect.width() > 0 and rect.height() > 0:
            rect.adjust(-24, -24, 24, 24)
            self._canvas.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
            self._canvas.viewport_changed.emit()

    def _show_canvas_context_menu(self, pos):
        # Auto-select the item under (or very near) the cursor if it isn't
        # already selected, so the context menu always targets it.
        scene_pos = self._canvas.mapToScene(pos)
        hit = self._context_pick(scene_pos)
        if hit is not None and hasattr(hit, 'to_dict') and not hit.isSelected():
            self._canvas.scene().clearSelection()
            hit.setSelected(True)

        from items import ShapeItem, LineItem, TextItem
        selected = self._canvas.scene().selectedItems()
        menu     = QMenu(self)

        # Tool switches — always available
        act_select = menu.addAction('\u2196  Select Tool')
        act_pan    = menu.addAction('\u270b  Pan Tool')
        act_select.setCheckable(True)
        act_pan.setCheckable(True)
        act_select.setChecked(self._canvas._tool == TOOL_SELECT)
        act_pan.setChecked(self._canvas._tool == TOOL_PAN)
        act_select.triggered.connect(lambda: self._set_tool(TOOL_SELECT))
        act_pan.triggered.connect(lambda: self._set_tool(TOOL_PAN))
        last_tool = getattr(self, '_last_draw_tool', None)
        if last_tool:
            _tname = {t: l for t, l, _ in _TOOLS}.get(last_tool, 'Last Tool')
            a_repeat = menu.addAction(f'\U0001f501  Repeat  {_tname}')
            a_repeat.triggered.connect(lambda t=last_tool: self._set_tool(t))
        else:
            a_repeat = menu.addAction('\U0001f501  Repeat Last Tool')
            a_repeat.setEnabled(False)
        menu.addSeparator()

        # Lock / Unlock / Properties — always shown, enabled when applicable
        lockable     = [i for i in selected if hasattr(i, 'set_locked')]
        any_unlocked = any(not getattr(i, '_locked', False) for i in lockable)
        any_locked   = any(getattr(i, '_locked', False) for i in lockable)
        a_lock = menu.addAction('\U0001f512  Lock in Place')
        a_lock.setEnabled(any_unlocked)
        a_lock.triggered.connect(lambda: self._set_selected_locked(True))
        a_unlock = menu.addAction('\U0001f513  Unlock')
        a_unlock.setEnabled(any_locked)
        a_unlock.triggered.connect(lambda: self._set_selected_locked(False))
        a_props = menu.addAction('\U0001f4dd  Properties\u2026')
        a_props.setEnabled(len(selected) == 1)
        a_props.triggered.connect(self._focus_properties)
        menu.addSeparator()

        # Selection / view helpers — always shown, enabled when applicable
        a_sim = menu.addAction('Select S&imilar')
        a_sim.setEnabled(bool(selected))
        a_sim.triggered.connect(self._select_similar)
        a_desel = menu.addAction('&Deselect All')
        a_desel.setEnabled(bool(selected))
        a_desel.triggered.connect(lambda: self._canvas.scene().clearSelection())
        a_zsel = menu.addAction('\U0001f50d  Zoom to Selection')
        a_zsel.setEnabled(bool(selected))
        a_zsel.triggered.connect(self._zoom_to_selection)
        menu.addSeparator()

        # Hillside walk bug 1: right-click on a wall or a Room-tool room edge adds a
        # window or door there (the Window / Door tool's current size and style).
        if self._canvas._opening_hit(scene_pos, 24.0) is not None:
            menu.addAction('Add &window here',
                           lambda p=QPointF(scene_pos): self._canvas.add_opening_at(p, 'window'))
            menu.addAction('Add d&oor here',
                           lambda p=QPointF(scene_pos): self._canvas.add_opening_at(p, 'door'))
            menu.addSeparator()

        if selected:
            menu.addAction('Cu&t',       self._cut_selected).setShortcut('Ctrl+X')
            menu.addAction('&Copy',      self._copy_selected).setShortcut('Ctrl+C')
            pa = menu.addAction('&Paste', self._paste_from_clipboard)
            pa.setShortcut('Ctrl+V')
            pa.setEnabled(bool(self._clipboard))
            menu.addAction('D&uplicate', self._duplicate_selected).setShortcut('Ctrl+D')
            from items import RoomItem as _RoomR
            if len(selected) == 1 and isinstance(selected[0], _RoomR):
                # Hillside walk want 6: Rename... on the room right-click.
                menu.addAction('Rename\u2026',
                               lambda it=selected[0]: self._rename_room_from_menu(it))
            menu.addSeparator()
            menu.addAction('&Delete',    self._delete_selected).setShortcut('Del')
            menu.addSeparator()

            # Rotate 90° (doors / windows / fixtures)
            from items    import DoorItem as _Door, WindowItem as _Win
            from fixtures import FixtureItem as _Fix
            if any(isinstance(i, (_Door, _Win, _Fix)) for i in selected):
                menu.addAction('Rotate 90\u00b0 \u21bb',
                               lambda: self._canvas._rotate_selection(90))
                menu.addAction('Rotate 90\u00b0 \u21ba',
                               lambda: self._canvas._rotate_selection(-90))
                menu.addSeparator()

            self._add_wainscot_menu(menu, selected)

            from items import RoomItem as _RoomM
            if any(isinstance(i, _RoomM) and getattr(i, 'kind', None) in ('Deck', 'Porch')
                   for i in selected):
                self._add_deck_cover_menu(menu)
                menu.addSeparator()

            # Move to Layer submenu
            lm = menu.addMenu('Move to &Layer')
            for i, layer in enumerate(self._canvas.get_layers()):
                lm.addAction(_qt_amp(layer['name'])).triggered.connect(
                    lambda _, idx=i: self._move_selected_to_layer(idx))
            menu.addSeparator()

            menu.addAction('Bring to &Front', self._bring_to_front)
            menu.addAction('Send to &Back',   self._send_to_back)

            # Align submenu (only useful with ≥2 items selected)
            if len(selected) >= 2:
                menu.addSeparator()
                am = menu.addMenu('&Align / Distribute')
                for lbl, mode in [
                    ('Align &Left',               'left'),
                    ('Align &Right',              'right'),
                    ('Align &Top',                'top'),
                    ('Align &Bottom',             'bottom'),
                    ('Center on &Vertical Axis',  'center_h'),
                    ('Center on &Horizontal Axis','center_v'),
                    (None, None),
                    ('Distribute &Horizontally',  'dist_h'),
                    ('Distribute &Vertically',    'dist_v'),
                ]:
                    if lbl is None:
                        am.addSeparator()
                    else:
                        act = am.addAction(lbl)
                        act.triggered.connect(lambda _, m=mode: self._align_items(m))
                        if mode in ('dist_h', 'dist_v'):
                            act.setEnabled(len(selected) >= 3)

            from items import RoomItem as _RoomS
            has_style = any(isinstance(i, (ShapeItem, LineItem, TextItem, _RoomS))
                            for i in selected)
            if has_style:
                menu.addSeparator()
                menu.addAction('St&yle…', self._act_style_dialog)

            # Group / Ungroup
            menu.addSeparator()
            has_groups    = any(isinstance(i, GroupItem) for i in selected)
            non_group_cnt = sum(1 for i in selected
                                if not isinstance(i.parentItem(), GroupItem))
            if non_group_cnt >= 2:
                menu.addAction('&Group', self._group_selected).setShortcut('Ctrl+G')
            if has_groups:
                menu.addAction('&Ungroup', self._ungroup_selected).setShortcut('Ctrl+Shift+G')
        else:
            pa = menu.addAction('&Paste', self._paste_from_clipboard)
            pa.setShortcut('Ctrl+V')
            pa.setEnabled(bool(self._clipboard))
            menu.addSeparator()
            menu.addAction('Select &All', self._select_all).setShortcut('Ctrl+A')
            menu.addSeparator()
            menu.addAction('Zoom &In',
                           lambda: self._canvas.scale(1.25, 1.25))
            menu.addAction('Zoom &Out',
                           lambda: self._canvas.scale(1/1.25, 1/1.25))
            menu.addAction('&Fit All', self._canvas.zoom_fit).setShortcut('Ctrl+0')
            menu.addSeparator()
            menu.addAction(
                'Toggle &Grid',
                lambda: self._set_grid_visible(not self._canvas._show_grid))

        self._add_house_tools_menu(menu, pos)

        # Pop the menu on the canvas's monitor, not wherever the cursor last sat
        # (W-001: with the window on the far-left the menu opened on the primary).
        global_pos = self._canvas.viewport().mapToGlobal(pos)
        try:
            screen = self._canvas.screen() or self.windowHandle().screen()
            if screen is not None:
                menu.setScreen(screen)
        except Exception:
            pass
        menu.exec(global_pos)

    def _show_layers_context_menu(self, pos):
        row = self._layer_tbl.rowAt(pos.y())
        if row >= 0:
            self._layer_tbl.selectRow(row)
        menu = QMenu(self)
        if row >= 0:
            menu.addAction('Set &Active', lambda: (
                self._canvas.set_active_layer(row),
                self._refresh_layers_ui()))
            menu.addSeparator()
        menu.addAction('&Add Layer',   self._act_add_layer)
        if row > 0:
            menu.addAction('Re&name Layer', self._act_ren_layer)
            menu.addAction('&Delete Layer', self._act_del_layer)
        # W-001: same placement as the canvas menu (viewport + this screen).
        global_pos = self._layer_tbl.viewport().mapToGlobal(pos)
        try:
            screen = self._layer_tbl.screen() or self.windowHandle().screen()
            if screen is not None:
                menu.setScreen(screen)
        except Exception:
            pass
        menu.exec(global_pos)

    # ── File actions ──────────────────────────────────────────────────────────

    def _est_reset_section_rows(self):
        """Back to the one 'Main' 20 x 30 size row a new window starts with,
        so a new sheet does not keep the last project's sizes (W-009)."""
        rows = getattr(self, '_est_sections_rows', None)
        if rows is None:
            return
        was = getattr(self, '_est_rebuilding', False)
        self._est_rebuilding = True
        try:
            for rd in list(rows):
                rd['label'].blockSignals(True)
                rd['widget'].setParent(None)
                rd['widget'].deleteLater()
            rows.clear()
            self._est_add_section_row('Main', 20.0, 30.0)
        finally:
            self._est_rebuilding = was
        self._estimator_report = None
        self._est_refresh_room_summary()

    def _clear_estimate_results(self):
        """Drop cached takeoff and code-check results (File > New, FAIL 10)."""
        self._estimator_report = None
        self._code_report = None
        if hasattr(self, '_est_table'):
            self._est_table.setRowCount(0)
        if hasattr(self, '_est_list_view'):
            self._est_list_view.setPlainText('')
        if hasattr(self, '_code_table'):
            self._code_table.setRowCount(0)
        self._est_job_text = ''
        if hasattr(self, '_est_job'):
            self._est_job.setText('')
        if hasattr(self, '_est_warnings'):
            self._est_warnings.clear()
            self._est_warnings.hide()
        if hasattr(self, '_est_cat_combo'):
            self._est_cat_combo.blockSignals(True)
            self._est_cat_combo.clear()
            self._est_cat_combo.addItem('All', 'All')
            self._est_cat_combo.setCurrentIndex(0)
            self._est_cat_combo.blockSignals(False)
        self._est_rebuild_result_chips()

    def _confirm_save_discard_cancel(self, action: str) -> bool:
        """Ask Save/Discard/Cancel when the drawing has unsaved changes.

        Used by File > New, File > Open, Sample open, and would be used by
        a recent-files opener if one is added. Returns True if it is OK to
        proceed (nothing to save, or the user saved or discarded).
        """
        if not self._document_is_dirty():
            return True
        r = QMessageBox.question(
            self, 'Unsaved Changes',
            f'You have unsaved changes. Save before {action}?',
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save)
        if r == QMessageBox.StandardButton.Save:
            if not self._canvas.save_project():
                return False
            self._sync_title()
            return True
        if r == QMessageBox.StandardButton.Discard:
            return True
        return False

    def _act_new(self):
        if not self._confirm_save_discard_cancel('starting a new project'):
            return
        self._canvas.new_project()
        self._clear_estimate_results()
        self._sheet_blank = False
        self._refresh_sheet_start()
        self._canvas.centerOn(0, 0)
        self.setWindowTitle('DennCad  -  Untitled')
        self.setWindowFilePath('')

    def _act_open(self):
        if not self._confirm_save_discard_cancel('opening a project'):
            return
        if self._canvas.open_project():
            self._clear_estimate_results()
            self._sync_title()
            self._refresh_sheet_start()

    def _on_sheet_recent_clicked(self, _checked: bool = False):
        btn = self.sender()
        path = ''
        if btn is not None:
            path = btn.property('recent_path') or btn.toolTip() or ''
        self._open_recent(str(path))

    def _on_recent_menu_triggered(self, action):
        if action is None:
            return
        path = action.data()
        if path:
            self._open_recent(str(path))

    def _open_recent(self, path: str):
        """Open a recent project after the same unsaved-changes prompt as Open."""
        p = str(path or '').strip().strip('"')
        if not p:
            return
        p = os.path.normpath(p)
        if not self._confirm_save_discard_cancel('opening a project'):
            return
        if self._canvas.open_project(p):
            self._clear_estimate_results()
            self._sheet_blank = False
            self._sync_title()
            self._refresh_sheet_start()

    def _open_sample(self, filename: str):
        path = Path(__file__).resolve().parent / 'samples' / filename
        if not path.is_file():
            QMessageBox.information(
                self, 'Sample projects',
                f'{filename} is not in the samples folder next to DennCad.')
            return
        if not self._confirm_save_discard_cancel('opening a sample project'):
            return
        if self._canvas.open_project(str(path)):
            self._clear_estimate_results()
            self._sheet_blank = False
            self._sync_title()
            self._refresh_sheet_start()

    def _populate_house_presets_menu(self, menu):
        from drawing_library import list_house_presets
        menu.clear()
        for label, path in list_house_presets():
            act = QAction(label, self)
            act.setData(path.name)
            act.triggered.connect(lambda _checked=False, name=path.name: self._open_preset(name))
            menu.addAction(act)

    def _open_preset(self, filename: str) -> bool:
        from drawing_library import house_preset_path
        path = house_preset_path(filename)
        if not path.is_file():
            QMessageBox.information(
                self, 'House presets',
                f'{filename} is not in the assets/presets folder next to DennCad.')
            return False
        if not self._confirm_save_discard_cancel('opening a house preset'):
            return False
        if self._canvas.open_project(str(path), as_template=True):
            self._clear_estimate_results()
            self._sheet_blank = False
            self._sync_title()
            self._refresh_sheet_start()
            return True
        return False

    def _act_settings(self):
        from settings_dialog import SettingsDialog
        report = getattr(self, '_estimator_report', None)
        dlg = SettingsDialog(self, code=self._build_ky_settings(),
                             lines=list(report.lines) if report is not None else None)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self._sync_code_combos()
        self._est_after_settings_saved()

    def _est_after_settings_saved(self):
        """New prices or code numbers retake a list that is already shown
        (CP-UI-055); with no list yet there is nothing to refresh."""
        if getattr(self, '_estimator_report', None) is None:
            return
        self._act_calculate_materials()
        self.statusBar().showMessage('Settings saved. The materials list was recalculated.', 5000)

    def _act_open_manual(self):
        self._open_beside('DennCad-Manual.pdf', 'DennCad Manual')

    def _act_open_privacy(self):
        self._open_beside('privacy.html', 'Privacy')

    def _open_beside(self, filename: str, title: str):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        path = Path(__file__).resolve().parent / filename
        if not path.is_file():
            QMessageBox.information(
                self, title, f'{filename} was not found next to DennCad.')
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _act_about(self):
        QMessageBox.about(self, 'About DennCad', about_text())

    def _act_save(self):
        if self._canvas.save_project():
            self._sync_title()
            self._refresh_3d_after_save()

    def _act_save_as(self):
        if self._canvas.save_project(force_dialog=True):
            self._sync_title()
            self._refresh_3d_after_save()

    def _refresh_3d_after_save(self):
        """UX2-1: Save rebuilds an open, out-of-date 3D view from the saved plan."""
        dlg = getattr(self, '_viewer3d_dialog', None)
        if dlg is None or not self._3d_is_stale():
            return
        try:
            if dlg.isVisible():
                # A-frame walk bug 7: Save rebuilds the 3D window but leaves the plan in
                # front (only Refresh 3D / F5 raises the 3D window).
                self._refresh_3d_quiet = True
                try:
                    self._refresh_3d_now()
                finally:
                    self._refresh_3d_quiet = False
        except RuntimeError:
            pass

    def _page_source_rect(self) -> QRectF:
        """Scene rectangle that maps 1:1 onto the chosen paper size."""
        c = self._canvas
        return QRectF(0, 0, c._paper_phys_w * c.scale_ratio,
                      c._paper_phys_h * c.scale_ratio)

    def _render_page(self, painter: QPainter, target: QRectF):
        """Draw the page area in print colours (black linework on white)."""
        from items import set_print_mode
        from app_defaults import DISCLAIMER
        painter.fillRect(target, QColor('#ffffff'))
        band = max(22.0, min(48.0, target.height() * 0.045))
        draw = QRectF(target.left(), target.top(), target.width(),
                      max(1.0, target.height() - band))
        set_print_mode(True)
        try:
            self._canvas.scene().render(
                painter, draw, self._page_source_rect())
        finally:
            set_print_mode(False)
        painter.setPen(QColor('#222222'))
        font = QFont('Segoe UI')
        font.setPointSizeF(max(7.0, min(11.0, band * 0.32)))
        painter.setFont(font)
        note = QRectF(target.left() + 8, target.bottom() - band,
                      max(1.0, target.width() - 16), band)
        painter.drawText(
            note,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            | Qt.TextFlag.TextWordWrap,
            DISCLAIMER)

    def _configure_printer(self, printer):
        c = self._canvas
        printer.setPageSize(
            QPageSize(QSizeF(c._paper_phys_w * 25.4, c._paper_phys_h * 25.4),
                      QPageSize.Unit.Millimeter))
        printer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
        printer.setPageOrientation(
            QPageLayout.Orientation.Landscape
            if c._paper_phys_w > c._paper_phys_h
            else QPageLayout.Orientation.Portrait)

    def _paint_printer(self, printer):
        painter = QPainter(printer)
        try:
            self._render_page(painter, QRectF(painter.viewport()))
        finally:
            painter.end()

    def _act_print(self):
        """Print the current page (to-scale, black on white)."""
        if not self._store_ok():
            return
        from PySide6.QtPrintSupport import QPrinter, QPrintDialog
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        self._configure_printer(printer)
        dlg = QPrintDialog(printer, self)
        dlg.setWindowTitle('Print Drawing')
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._paint_printer(printer)

    def _act_print_preview(self):
        if not self._store_ok():
            return
        from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        self._configure_printer(printer)
        preview = QPrintPreviewDialog(printer, self)
        preview.setWindowTitle('Print Preview')
        preview.paintRequested.connect(self._paint_printer)
        preview.exec()

    def _act_export_pdf(self):
        """Render the drawing page to a PDF file (black linework on white)."""
        if not self._store_ok():
            return
        path = choose_file_path(
            self, 'Export PDF', 'PDF Files (*.pdf);;All Files (*)', save=True)
        if not path:
            return
        if not path.lower().endswith('.pdf'):
            path += '.pdf'

        canvas  = self._canvas
        pw_in   = canvas._paper_phys_w
        ph_in   = canvas._paper_phys_h

        writer = QPdfWriter(path)
        writer.setResolution(150)
        writer.setPageSize(
            QPageSize(QSizeF(pw_in * 25.4, ph_in * 25.4),
                      QPageSize.Unit.Millimeter))
        writer.setPageMargins(QMarginsF(0, 0, 0, 0),
                              QPageLayout.Unit.Millimeter)

        painter = QPainter(writer)
        try:
            self._render_page(painter, QRectF(painter.viewport()))
        finally:
            painter.end()

        QMessageBox.information(self, 'PDF Export', f'Saved:\n{path}')

    def changeEvent(self, event):
        super().changeEvent(event)
        try:
            from PySide6.QtCore import QEvent
            if event.type() == QEvent.Type.WindowStateChange:
                self._park_tucked_3d_for_minimize()
        except Exception:
            pass

    def _park_tucked_3d_for_minimize(self):
        """Keep the tucked swapchain, but do not leave a zero-opacity tool
        window on the desktop while main is minimized."""
        dlg = getattr(self, '_viewer3d_dialog', None)
        if dlg is None or not getattr(dlg, '_denncad_prewarm', False):
            return
        if self.isMinimized():
            try:
                dlg._denncad_pos_before_min = (int(dlg.x()), int(dlg.y()))
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._park_tucked_3d_for_minimize')
                dlg._denncad_pos_before_min = None
            try:
                # hide() can drop a QQuickWidget swapchain; park off-screen.
                dlg.move(-32000, -32000)
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._park_tucked_3d_for_minimize')
                pass
            return
        pos = getattr(dlg, '_denncad_pos_before_min', None)
        if pos:
            try:
                dlg.move(pos[0], pos[1])
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._park_tucked_3d_for_minimize')
                pass
            dlg._denncad_pos_before_min = None
        else:
            try:
                _place_3d_inside_main(self, dlg)
            except Exception:
                _crash_log.note_swallowed('mainwindow.MainWindow._park_tucked_3d_for_minimize')
                pass
        try:
            _pin_window_beneath(self, dlg)
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._park_tucked_3d_for_minimize')
            pass

    def closeEvent(self, event):
        # Skip the prompt for never-shown windows (headless tests).
        if getattr(self, '_denncad_exiting', False):
            event.accept()
            return
        if self.isVisible() and not self._confirm_save_discard_cancel('closing'):
            event.ignore()
            return
        self._denncad_exiting = True
        self._save_house_toolbar_pos()
        self._save_window_geometry()
        self._drop_3d_on_exit()
        event.accept()
        # A posted QCloseEvent (Wren's window-X test) is not QWidget.close():
        # accepting the event does not hide us or leave exec(). Hide, retire
        # the kept 3D dialog (already dropped), and quit so X tears down
        # on its own. Offscreen pytest shares one QApplication, so skip quit.
        try:
            self.hide()
        except Exception:
            pass
        if os.environ.get('QT_QPA_PLATFORM', '').strip().lower() != 'offscreen':
            try:
                from PySide6.QtWidgets import QApplication
                app = QApplication.instance()
                if app is not None and not app.closingDown():
                    app.quit()
            except Exception:
                pass

    def _schedule_stealth_reprime(self):
        """After a drawing swap, drop the warmup ready signal and load the house."""
        dlg = getattr(self, '_viewer3d_dialog', None)
        if dlg is None:
            return
        try:
            dlg._denncad_primed_key = None
        except Exception:
            pass
        QTimer.singleShot(0, self._prime_stealth_3d)

    def _drop_3d_on_exit(self):
        """Delete the 3D window now, not at interpreter teardown: Quick 3D
        writes its material shader cache only when its view is destroyed, and
        the next launch opens 3D without compiling those shaders again.

        The dxbc-compile thread is stopped and joined before that delete,
        and again after it, because destroying the view can write the
        material cache and would otherwise start a new worker during Qt
        teardown.
        """
        try:
            import d3d_shader_cache as _dsc
            _dsc.stop_background_compile(join=True, timeout=3.0, shutdown=True)
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._drop_3d_on_exit')
            pass
        dlg = getattr(self, '_viewer3d_dialog', None)
        if dlg is not None:
            try:
                self._retire_3d_dialog()
                import shiboken6
                if shiboken6.isValid(dlg):
                    shiboken6.delete(dlg)
            except Exception:
                logging.getLogger('denncad.3d').exception('3D window cleanup on exit')
        try:
            import d3d_shader_cache as _dsc
            _dsc.stop_background_compile(join=True, timeout=3.0, shutdown=True)
        except Exception:
            _crash_log.note_swallowed('mainwindow.MainWindow._drop_3d_on_exit')
            pass

    def _sync_title(self):
        # CP-UI-076: file name in the title; the full path is the window's
        # file path (shown by the OS on hover) and goes to Open Recent.
        p = self._canvas.project_path
        title = f'DennCad  -  {Path(p).name if p else "Untitled"}'
        if self._document_is_dirty():
            title += ' *'
        self.setWindowTitle(title)
        self.setWindowFilePath(str(p) if p else '')
        if p:
            self._remember_recent(str(p))

    _RECENT_KEY = 'recent_files'
    _RECENT_MAX = 8

    def _recent_paths(self) -> list:
        from PySide6.QtCore import QSettings
        raw = QSettings().value(self._RECENT_KEY, []) or []
        if isinstance(raw, str):
            s = raw.strip().strip('"')
            if s and not os.path.isfile(s) and ', ' in s:
                raw = [part.strip().strip('"') for part in s.split(', ')]
            else:
                raw = [s] if s else []
        out = []
        for x in raw:
            p = str(x or '').strip().strip('"')
            if p:
                out.append(os.path.normpath(p))
        return out

    def _remember_recent(self, path: str):
        from PySide6.QtCore import QSettings
        try:
            path = str(Path(path).resolve())
        except OSError:
            path = str(path)
        cur = self._recent_paths()
        if cur and os.path.normcase(cur[0]) == os.path.normcase(path):
            return
        cur = [path] + [x for x in cur if os.path.normcase(x) != os.path.normcase(path)]
        QSettings().setValue(self._RECENT_KEY, cur[:self._RECENT_MAX])

    def _fill_recent_menu(self):
        menu = self._recent_menu
        menu.clear()
        paths = [p for p in self._recent_paths() if os.path.isfile(p)]
        if not paths:
            a = menu.addAction('(no recent projects)')
            a.setEnabled(False)
            return
        self._recent_menu_actions = []
        for i, p in enumerate(paths, 1):
            a = menu.addAction(f'&{i}  {_qt_amp(Path(p).name)}')
            a.setData(p)
            a.setToolTip(p)
            a.setStatusTip(p)
            self._recent_menu_actions.append(a)
        menu.addSeparator()
        menu.addAction('&Clear list', self._clear_recent)

    def _clear_recent(self):
        from PySide6.QtCore import QSettings
        QSettings().setValue(self._RECENT_KEY, [])

    def _act_shortcuts(self):
        """Help > Keyboard shortcuts (CP-UI-056)."""
        tools = '\n'.join(f'  {key}   {label.split(" ", 1)[-1]}' for _t, label, key in _TOOLS)
        text = (
            'Tools\n' + tools + '\n  H   Pan\n\n'
            'Editing\n'
            '  Arrow keys   nudge by the snap step (1 in with Shift or snap off)\n'
            '  Del          delete the selection (locked items stay)\n'
            '  R / Shift+R  rotate a door, window or fixture; on a wall, flip the swing\n'
            '  Esc          cancel the line or box being drawn\n'
            '  Shift (Wall) keep the wall level or plumb\n'
            '  Ctrl+Z / Ctrl+Y   undo / redo\n'
            '  Ctrl+C, Ctrl+X, Ctrl+V, Ctrl+D   copy, cut, paste, duplicate\n'
            '  Ctrl+G / Ctrl+Shift+G   group / ungroup\n\n'
            'View\n'
            '  Drag on empty space (Select)   box-select\n'
            '  Middle-drag or Space+drag      pan\n'
            '  Mouse wheel                    zoom\n'
            '  Ctrl+0   fit all      F3 (or Ctrl+3)   3D view\n\n'
            'File\n'
            '  Ctrl+N new, Ctrl+O open, Ctrl+S save, Ctrl+P print, '
            'Ctrl+Shift+P export PDF, Ctrl+E estimate')
        box = QMessageBox(self)
        box.setWindowTitle('Keyboard shortcuts')
        box.setText(text)
        box.setFont(QFont('Consolas', 9))
        box.exec()

    # ── Auto-fill posts dialog ────────────────────────────────────────────────

    def _auto_posts_region(self):
        """(x, y, w, h) in feet from the selected room/deck/joists, else None."""
        from items import RoomItem, JoistFillItem
        sel = [i for i in self._canvas.scene().selectedItems()
               if isinstance(i, (RoomItem, JoistFillItem))]
        if not sel:
            return None
        def _rect(it):
            if isinstance(it, RoomItem):
                return it.mapRectToScene(it.rect())
            return QRectF(it.pos().x(), it.pos().y(), float(it.w), float(it.h))
        r = _rect(sel[0])
        for it in sel[1:]:
            r = r.united(_rect(it))
        if r.width() < 12 or r.height() < 12:
            return None
        return (round(r.x() / 12.0, 2), round(r.y() / 12.0, 2),
                round(r.width() / 12.0, 2), round(r.height() / 12.0, 2))

    def _act_auto_posts(self):
        """Tools > Auto-fill Posts (CP-UI-020: plain labels, start from the
        selection, post size, skip spots that already have a post)."""
        dlg = QDialog(self)
        dlg.setWindowTitle('Auto-fill Posts')
        dlg.setMinimumWidth(340)
        lay = QFormLayout(dlg)

        def _dsb(val, lo=-9999, hi=9999, suf=' ft', dec=1):
            sb = QDoubleSpinBox()
            sb.setRange(lo, hi); sb.setValue(val)
            sb.setSuffix(suf);   sb.setDecimals(dec)
            return sb

        region = self._auto_posts_region()
        x0, y0, w0, h0 = region or (0.0, 0.0, 20.0, 20.0)
        ox = _dsb(x0, dec=2);  oy = _dsb(y0, dec=2)
        rw = _dsb(w0, 1, dec=2); rh = _dsb(h0, 1, dec=2)
        saved = getattr(self._canvas, '_auto_posts', None) or {}   # saved with the drawing
        sx = _dsb(saved.get('spacing_x_ft', 8), 1);  sy = _dsb(saved.get('spacing_y_ft', 8), 1)
        size = QComboBox()
        for inches, label in ((3.5, '4x4'), (5.5, '6x6'), (7.5, '8x8')):
            size.addItem(label, inches)
        cur = float(saved.get('post_size_in')
                    or getattr(self._canvas, '_post_size', 3.5) or 3.5)
        size.setCurrentIndex(max(0, size.findData(cur)))
        skip = QCheckBox('Skip spots that already have a post')
        skip.setChecked(bool(saved.get('skip_existing', True)))
        src = QLabel('Area from the selected room.' if region else
                     'Tip: select a room or deck first to fill just that area.')
        src.setWordWrap(True)
        lay.addRow(src)
        lay.addRow('Left edge (X):', ox)
        lay.addRow('Top edge (Y):', oy)
        lay.addRow('Width:', rw)
        lay.addRow('Depth:', rh)
        lay.addRow('Post spacing across:', sx)
        lay.addRow('Post spacing down:', sy)
        lay.addRow('Post size:', size)
        lay.addRow(skip)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        lay.addRow(btns)
        # CP-UI-021: Tab goes down the form in reading order.
        chain = [ox, oy, rw, rh, sx, sy, size, skip]
        for a, b in zip(chain, chain[1:]):
            QWidget.setTabOrder(a, b)

        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._canvas._auto_posts = {
                'spacing_x_ft': float(sx.value()), 'spacing_y_ft': float(sy.value()),
                'post_size_in': float(size.currentData() or cur),
                'skip_existing': bool(skip.isChecked())}
            self._canvas.place_post_grid(
                ox.value() * 12, oy.value() * 12,
                rw.value() * 12, rh.value() * 12,
                sx.value() * 12, sy.value() * 12,
                float(size.currentData() or cur),
                skip_existing=skip.isChecked(),
            )


