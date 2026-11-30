"""Renderer contract for DennCad's 3D views (CQ-14 Phase 0, RENDERER_PLAN.md section 3.2).

Every GPU renderer (Quick 3D today, DennGL next) and, for the subset in
CLASSIC_MEMBERS, the Classic Viewer3DWidget, exposes these members with these
signatures, because mainwindow, viewer3d.Viewer3DDialog, edit3d and the gate
harness (cp_ps6_checks/live_ps6.py) call them. Changing this file needs a
CQ-reviewed change plus tests/test_render_api_contract.py.

Conventions (QB review, 1:23 PM CT; supersedes RENDERER_PLAN.md's "Z-up" wording):
* FRAME: scene3d.camera_params() and MeshSpec.verts keep today's Quick (QML)
  frame, Y up, unchanged: model (x, y, z) -> (x, z, -y) via scene3d.to_quick,
  inches. DennGL renders in that same frame, so picks stay 253/253.
  edit3d.from_quick maps back to plan X, plan Y, Z up.
* The camera of record is the dict ``view._cam`` with the fixture's keys:
  az, el, center, scale, dist, panx, pany, explode, proj ('persp'/'ortho'),
  fov. Projection is scene3d.camera_params(cam, w, h); picks (scene3d.cpu_pick),
  rays (ray_at) and drawing must all use it.
* ray_at(x, y) returns (origin, direction) in that same Quick frame.
* ``view._scene`` is a scene3d.Scene once a model is shown.
* Tiers for missing_members(): 'quick' (GPU_MEMBERS; Quick is exempt from the
  look/stage and NEW_MEMBERS until it is removed), 'classic' (CLASSIC_MEMBERS),
  'denngl' (DENNGL_MEMBERS = GPU + look/stage + NEW_MEMBERS).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

RENDERER_KINDS = ('denngl', 'quick', 'classic')
# view/denngl_tier values; 'auto' steps down until fps holds (plan section 4).
QUALITY_TIERS = ('ultra', 'high', 'medium', 'low', 'auto')

# Members used today by mainwindow / dialog / edit3d / harness on the GPU view.
MODEL_MEMBERS = ('set_model', 'set_story_items', 'begin_model_swap', 'recycle', 'release')
LOOK_MEMBERS = (
    'set_stage', 'set_mode', 'set_style', 'set_colors', 'set_siding', 'set_wall_color',
    'set_shutter_style', 'set_shutter_color', 'set_deck', 'set_roof_style',
    'set_preset_name', 'set_foundation_name', 'set_sky', 'set_hour', 'set_edges',
    'set_ghost', 'set_story', 'set_section', 'set_cutaway', 'set_framing',
    'set_fixtures', 'set_explode', 'set_roof_off', 'set_reflection', 'set_perspective',
)
CAMERA_MEMBERS = ('set_view', 'set_elevation', 'reset_view', 'framing',
                  'remember_scene', 'restore_scene', 'set_walk')
PICK_MEMBERS = ('pick_at', 'select_at', 'bind_edit_host')
IMAGE_MEMBERS = ('save_png', 'grab')
READY_MEMBERS = ('is_ready', 'warm_done', 'frame_count', '_request_frame')
SIGNALS = ('failed', 'picked', 'menu_requested')
# New in the contract; DennGL must have them, Quick gains them in Phase 1.
NEW_MEMBERS = ('ray_at', 'render_image', 'stats', 'set_quality')

GPU_MEMBERS = (MODEL_MEMBERS + CAMERA_MEMBERS + PICK_MEMBERS
               + IMAGE_MEMBERS + READY_MEMBERS + SIGNALS)
DENNGL_MEMBERS = GPU_MEMBERS + LOOK_MEMBERS + NEW_MEMBERS
CLASSIC_MEMBERS = (('set_model', 'set_story_items') + LOOK_MEMBERS + CAMERA_MEMBERS[:1]
                   + ('set_elevation', 'reset_view', 'remember_scene', 'restore_scene',
                      'set_walk', 'save_png', 'grab', 'menu_requested'))


@runtime_checkable
class Renderer3D(Protocol):
    """Structural type of a 3D view. Signals (failed(str), picked(dict),
    menu_requested(QPoint)) are Qt class attributes and listed in SIGNALS."""

    _cam: dict
    _scene: Any

    # model
    def set_model(self, faces, reset=True, items=None): ...
    def set_story_items(self, items): ...
    def begin_model_swap(self): ...
    def recycle(self): ...
    def release(self): ...

    # look / stage (one setter per dialog menu entry; see LOOK_MEMBERS)
    def set_stage(self, stage): ...
    def set_style(self, style): ...
    def set_sky(self, name): ...
    def set_hour(self, hour): ...

    # camera
    def set_view(self, az, el): ...
    def set_elevation(self, name): ...
    def reset_view(self): ...
    def framing(self): ...
    def set_walk(self, on): ...

    # pick / edit
    def pick_at(self, x, y, emit=True) -> dict:
        """{'hit': bool, 'uid': int, 'part': str, 'material': str,
        'pos': (x, y, z) model inches, 'plane'?: roof plane id (uid is then -1)}."""
    def select_at(self, x, y): ...
    def bind_edit_host(self, host): ...

    # image
    def save_png(self, path, supersample=2): ...

    # readiness / perf
    def is_ready(self) -> bool: ...
    def warm_done(self) -> bool: ...
    def frame_count(self) -> int: ...


class DennGLRenderer(Renderer3D, Protocol):
    """Extra members DennGL adds (NEW_MEMBERS)."""

    def ray_at(self, x, y) -> tuple:
        """(origin, direction) for widget point (x, y) in the Quick (QML) Y-up
        frame of scene3d.camera_params / MeshSpec.verts (model (x, y, z) ->
        (x, z, -y), units inches), from camera_params(self._cam, w, h); the
        same ray as pick_at. edit3d converts it back with from_quick()."""
    def render_image(self, w, h): ...
    def stats(self) -> dict:
        """{'fps', 'frame_ms', 'pass_ms': {name: ms}, 'tris', 'draws', 'tier'}."""
    def set_quality(self, tier): ...


@dataclass
class Frame:
    """Everything a DennGL pass may read for one frame (CQ fills, CP passes read).

    Matrices are 4x4 float32 numpy arrays, column-major for GL upload, in the
    Quick (QML) Y-up frame of scene3d.camera_params / MeshSpec.verts, inches. ``targets`` names FBOs/textures from gpu.py by role
    ('hdr', 'depth', 'normal', 'shadow0'...). ``visible`` holds mesh indices
    after frustum culling; ``scatter`` the scatter chunks to draw.
    ``targets['still']`` is True for render_image / Save Image frames (no TAA history).
    """
    width: int
    height: int
    dpr: float
    view: Any = None
    proj: Any = None
    view_proj: Any = None
    eye: tuple = (0.0, 0.0, 0.0)
    ortho: bool = False
    sun_dir: tuple = (0.0, 0.0, 1.0)
    sun_color: tuple = (1.0, 1.0, 1.0)
    hour: float = 14.0
    sky: str = ''
    tier: str = 'high'
    time_s: float = 0.0
    jitter: tuple = (0.0, 0.0)
    stage: str = 'exterior'
    visible: list = field(default_factory=list)
    scatter: list = field(default_factory=list)
    targets: dict = field(default_factory=dict)
    scene: Any = None
    # CQ-14 Phase 2 (CP request, optional; passes fall back to their own state when None):
    edges: Any = None              # edges toggle: bool or strength 0..1 (viewer3d set_edges)
    prev_view_proj: Any = None     # previous frame's view_proj, same layout as view_proj
    dt: Any = None                 # seconds since the previous frame (float)
    frame_index: Any = None        # frames drawn by this view so far (int)


class RenderPass(Protocol):
    """One DennGL pass (CP owns implementations in denngl_passes/)."""

    name: str
    budget_ms: float

    def setup(self, gpu) -> None: ...
    def resize(self, w: int, h: int) -> None: ...
    def run(self, frame: Frame) -> None: ...
    def release(self) -> None: ...


TIERS = {'quick': GPU_MEMBERS, 'gpu': GPU_MEMBERS, 'classic': CLASSIC_MEMBERS,
         'denngl': DENNGL_MEMBERS}

__all__ = ['RENDERER_KINDS', 'QUALITY_TIERS', 'GPU_MEMBERS', 'CLASSIC_MEMBERS',
           'NEW_MEMBERS', 'DENNGL_MEMBERS', 'LOOK_MEMBERS', 'TIERS', 'Renderer3D',
           'DennGLRenderer', 'Frame', 'RenderPass', 'missing_members']


def missing_members(cls, tier='denngl') -> list:
    """Members of contract ``tier`` ('quick', 'classic', 'denngl', or an explicit
    tuple of names) that ``cls`` (class or instance) does not expose."""
    names = TIERS[tier] if isinstance(tier, str) else tuple(tier)
    return [n for n in names if not hasattr(cls, n)]
