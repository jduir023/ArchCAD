"""Build-stage visibility for QB yard passes.

Queries viewer3d's existing stage API (_STAGE_RANK, _stage_allows, BUILD_STAGES)
so foliage and yard fixtures follow the same rule as Classic 3D fixtures:
furnished (finished) only.  Ground / grass / lawn use the ground span and stay
on in every stage.  Lot decals (drive stains) use a rank threshold: hidden in
framing and sheathing, visible from exterior onward.  This module does not
edit viewer3d.py (CQ owns framing).

The pass layer receives a FrameView (CP adapt() of render_api.Frame).  FrameView
does not copy Frame.stage, so stage_key also reads targets['build_stage'] and
gpu.view._stage (the viewer3d widget / headless view).
"""
from __future__ import annotations

FINISHED = 'furnished'  # last BUILD_STAGES key: the finished house


def _known(s):
    if s is None:
        return None
    s = str(s)
    if not s:
        return None
    import viewer3d as v3
    return s if s in v3._STAGE_RANK else None


def stage_key(frame_or_stage=None, gpu=None) -> str:
    """Build-stage key: a stage string, Frame.stage, FrameView targets, or gpu.view._stage.
    Missing / unknown -> furnished (the finished default).

    When gpu.view._stage is present it wins over targets['build_stage']: FrameView
    can carry a stale furnished default from a previous adapt, which would leak
    lot-edge treeline cards (and other yard items) into framing.
    """
    if isinstance(frame_or_stage, str):
        return _known(frame_or_stage) or FINISHED
    s = None
    if gpu is not None:
        view = getattr(gpu, 'view', None)
        s = _known(getattr(view, '_stage', None))
        if s is None and view is not None and callable(getattr(view, '_filters', None)):
            try:
                s = _known((view._filters() or {}).get('stage'))
            except Exception:
                s = None
    if s is None and frame_or_stage is not None:
        s = _known(getattr(frame_or_stage, 'stage', None))
        if s is None:
            t = getattr(frame_or_stage, 'targets', None) or {}
            if isinstance(t, dict):
                s = _known(t.get('build_stage'))
    return s or FINISHED


def stage_rank(frame_or_stage=None, gpu=None) -> int:
    import viewer3d as v3
    return int(v3._STAGE_RANK.get(stage_key(frame_or_stage, gpu), 4))


def stage_at_least(min_key, frame_or_stage=None, gpu=None) -> bool:
    """True when the current stage's rank is at least min_key's rank.

    min_key is a BUILD_STAGES key (e.g. 'exterior').  Unknown min_key is False.
    """
    import viewer3d as v3
    lo = v3._STAGE_RANK.get(min_key)
    if lo is None:
        return False
    return stage_rank(frame_or_stage, gpu) >= int(lo)


def display_key(frame_or_stage=None, gpu=None) -> str:
    """Display mode: 'shaded' | 'clay' | 'lines' (Hidden lines).  Read from the widget / headless
    view (_style), else FrameView.display / targets['display']; missing -> shaded."""
    ok = ('shaded', 'clay', 'lines')
    view = getattr(gpu, 'view', None) if gpu is not None else None
    s = getattr(view, '_style', None)
    if s in ok:
        return s
    s = getattr(frame_or_stage, 'display', None)
    if s in ok:
        return s
    t = getattr(frame_or_stage, 'targets', None)
    if isinstance(t, dict) and t.get('display') in ok:
        return t['display']
    return 'shaded'


def stage_shows_yard(frame_or_stage=None, gpu=None) -> bool:
    """Trees, shrubs, yard props, pole, drop, AC, meter, wall extras.

    Same rule as viewer3d._stage_allows('tree', rank): fixtures, furnished only.
    """
    import viewer3d as v3
    if display_key(frame_or_stage, gpu) != 'shaded':     # Clay / Hidden lines: the building only
        return False
    return bool(v3._stage_allows('tree', stage_rank(frame_or_stage, gpu)))


def stage_shows_ground(frame_or_stage=None, gpu=None) -> bool:
    """Grass, lawn and ground: visible in every build stage."""
    import viewer3d as v3
    return bool(v3._stage_allows('ground', stage_rank(frame_or_stage, gpu)))


def stage_shows_decals(frame_or_stage=None, gpu=None) -> bool:
    """Drive stains / lot decals: hidden in framing and sheathing; on from exterior onward."""
    if display_key(frame_or_stage, gpu) != 'shaded':
        return False
    return stage_at_least('exterior', frame_or_stage, gpu)


def build_stages():
    """(('Framing', 'framing'), ...) from viewer3d.BUILD_STAGES."""
    import viewer3d as v3
    return tuple(v3.BUILD_STAGES)
