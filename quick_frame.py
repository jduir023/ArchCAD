"""Plan (model) <-> Quick / DennGL world frame: the one place the mapping lives.

Plan / model: X east, Y down the 2D sheet (south), Z up, inches. That frame is
left-handed (X right, Y down on screen), so the right-handed Quick / DennGL world
(Y up) takes plan Y as +Z:  (x, y, z) -> (x, z, y).  Before cq-walk9 the map was
(x, z, -y), which kept the plan's left-handedness and drew every plan mirrored
north-south in 3D (owner pt942u items 2 and 4).

The map is a reflection, so a face wound counter-clockwise in plan space is
clockwise in the world: scene3d._emit / framing_mat.emit_face write their index
order reversed (FLIP_WINDING), and shaders that build meshes in plan space read
facing through ZUP_FRONT_FACING (common.glsl) instead of gl_FrontFacing.
GLSL twins: common.glsl world_to_zup / zup_to_world.
"""
import numpy as np

QZ = 1.0                # world Z = QZ * plan Y
FLIP_WINDING = True     # plan -> world is a reflection


def to_quick(p):
    """Plan (x, y, z) -> world (x, z_up, QZ * y). Also maps directions / normals."""
    return (float(p[0]), float(p[2]), QZ * float(p[1]))


def from_quick(q):
    """World (x, y_up, z) -> plan (x, QZ * z, y_up)."""
    return (float(q[0]), QZ * float(q[2]), float(q[1]))


def plan_y(world_z):
    return QZ * float(world_z)


def world_z(plan_y_):
    return QZ * float(plan_y_)


def plan_rect(lo, hi, pad=0.0):
    """World AABB (lo, hi) -> plan rect (x0, y0, x1, y1), grown by pad."""
    a, b = plan_y(lo[2]), plan_y(hi[2])
    return (float(lo[0]) - pad, min(a, b) - pad, float(hi[0]) + pad, max(a, b) + pad)


def plan_to_world_np(p):
    p = np.asarray(p, 'f8')
    return np.stack([p[..., 0], p[..., 2], QZ * p[..., 1]], axis=-1)


def world_to_plan_np(q):
    q = np.asarray(q, 'f8')
    return np.stack([q[..., 0], QZ * q[..., 2], q[..., 1]], axis=-1)


def plan_y_np(world_z_arr):
    return QZ * np.asarray(world_z_arr)


def tri_order(a, b, c):
    """Index triple in world winding for a plan-space CCW (a, b, c)."""
    return (a, c, b) if FLIP_WINDING else (a, b, c)
