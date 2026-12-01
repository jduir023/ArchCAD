"""Build-stage visibility for QB yard passes.

Queries viewer3d's existing stage API (_STAGE_RANK, _stage_allows, BUILD_STAGES)
so foliage and yard fixtures follow the same rule as Classic 3D fixtures:
furnished (finished) only.  Ground / grass / lawn use the ground span and stay
on in every stage.  This module does not edit viewer3d.py (CQ owns framing).
"""
from __future__ import annotations

FINISHED = 'furnished'  # last BUILD_STAGES key: the finished house


def stage_key(frame_or_stage=None) -> str:
    """Build-stage key on a Frame (or a stage string). Missing -> furnished."""
    if frame_or_stage is None:
        return FINISHED
    if isinstance(frame_or_stage, str):
        s = frame_or_stage
    else:
        s = getattr(frame_or_stage, 'stage', None)
        s = '' if s is None else str(s)
    return s or FINISHED


def stage_rank(frame_or_stage=None) -> int:
    import viewer3d as v3
    return int(v3._STAGE_RANK.get(stage_key(frame_or_stage), 4))


def stage_shows_yard(frame_or_stage=None) -> bool:
    """Trees, shrubs, yard props, pole, drop, AC, meter, wall extras.

    Same rule as viewer3d._stage_allows('tree', rank): fixtures, furnished only.
    """
    import viewer3d as v3
    return bool(v3._stage_allows('tree', stage_rank(frame_or_stage)))


def stage_shows_ground(frame_or_stage=None) -> bool:
    """Grass, lawn and ground: visible in every build stage."""
    import viewer3d as v3
    return bool(v3._stage_allows('ground', stage_rank(frame_or_stage)))


def build_stages():
    """(('Framing', 'framing'), ...) from viewer3d.BUILD_STAGES."""
    import viewer3d as v3
    return tuple(v3.BUILD_STAGES)
