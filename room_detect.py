"""Automatic room detection from walls, including L-shapes.

Port of Premier Plan Studio rooms.js detectPlanRooms (rooms.js:3). The USB
app works in feet; this module works in inches so it can sit on DennCad
geometry (WallItem, CADCanvas). Thickness is also inches.

Returns:
  rooms     — clear inside polygons, area (sq in), and side lengths
  exterior  — joined outside wall runs with outward normals
  free      — wall segments that do not bound a room (open stubs)

Existing RoomItem rectangles in DennCad are left alone. Detected rooms are
a new, derived view. Integration should not delete user-drawn rooms.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Optional, Sequence

# JS used eps=1e-5 feet (~0.00012 in) and dropped faces under 0.05 sq ft.
# Inch coordinates and 1" snap need a slightly looser snap key.
DEFAULT_EPS_IN = 0.05          # 1/20 inch
MIN_LOOP_AREA_SQIN = 7.2       # 0.05 sq ft
MIN_CLEAR_AREA_SQIN = 1.44     # 0.01 sq ft
PROBE_EXTRA_IN = 0.012         # 0.001 ft


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _hypot(a, b=None):
    if b is None:
        return math.hypot(a[0], a[1])
    return math.hypot(a[0] - b[0], a[1] - b[1])


@dataclass
class WallSeg:
    id: str
    a: tuple[float, float]
    b: tuple[float, float]
    t: float  # thickness, inches
    story: int = 1


@dataclass
class RoomSide:
    a: tuple[float, float]
    b: tuple[float, float]
    t: float
    inner_a: tuple[float, float]
    inner_b: tuple[float, float]

    @property
    def inner_length_in(self) -> float:
        return _hypot(self.inner_a, self.inner_b)

    @property
    def centerline_length_in(self) -> float:
        return _hypot(self.a, self.b)


@dataclass
class DetectedRoom:
    points: list[tuple[float, float]]  # clear inside polygon, CCW
    area_sqin: float
    sides: list[RoomSide]
    story: int = 1

    @property
    def area_sqft(self) -> float:
        return self.area_sqin / 144.0

    @property
    def inner_lengths_in(self) -> list[float]:
        return [s.inner_length_in for s in self.sides]


@dataclass
class ExteriorRun:
    wall_id: str
    a: tuple[float, float]
    b: tuple[float, float]
    t: float
    outward: tuple[float, float]

    @property
    def length_in(self) -> float:
        return _hypot(self.a, self.b)


@dataclass
class Detection:
    rooms: list[DetectedRoom] = field(default_factory=list)
    exterior: list[ExteriorRun] = field(default_factory=list)
    free: list[dict] = field(default_factory=list)


def _key(p, eps):
    return (round(p[0] / eps), round(p[1] / eps))


def detect_plan_rooms(
    walls: Sequence[WallSeg],
    eps: float = DEFAULT_EPS_IN,
    min_loop_area: float = MIN_LOOP_AREA_SQIN,
    min_clear_area: float = MIN_CLEAR_AREA_SQIN,
) -> Detection:
    """Detect rooms from a list of wall segments on one story.

    Call once per story, or use detect_by_story().
    """
    if not walls:
        return Detection()

    cuts = [[0.0, 1.0] for _ in walls]
    for i, a in enumerate(walls):
        for j in range(i + 1, len(walls)):
            b = walls[j]
            u = _sub(a.b, a.a)
            v = _sub(b.b, b.a)
            q = _sub(b.a, a.a)
            d = _cross(u, v)
            if abs(d) > eps:
                t = _cross(q, v) / d
                s = _cross(q, u) / d
                if -eps <= t <= 1 + eps and -eps <= s <= 1 + eps:
                    cuts[i].append(max(0.0, min(1.0, t)))
                    cuts[j].append(max(0.0, min(1.0, s)))
            elif abs(_cross(q, u)) < eps:
                uu = _dot(u, u) or 1.0
                vv = _dot(v, v) or 1.0
                for p in (b.a, b.b):
                    t = _dot(_sub(p, a.a), u) / uu
                    if 0 < t < 1:
                        cuts[i].append(t)
                for p in (a.a, a.b):
                    t = _dot(_sub(p, b.a), v) / vv
                    if 0 < t < 1:
                        cuts[j].append(t)

    nodes = []  # {x,y,out}
    lookup = {}
    edges = []
    unique = {}

    def node(p):
        k = _key(p, eps)
        if k not in lookup:
            lookup[k] = len(nodes)
            nodes.append({"x": p[0], "y": p[1], "out": []})
        return lookup[k]

    for i, w in enumerate(walls):
        ts = sorted(set(cuts[i]))
        for k in range(1, len(ts)):
            if ts[k] - ts[k - 1] < eps / max(1.0, _hypot(w.a, w.b)):
                # skip degenerate slices; compare in parameter space too
                if ts[k] - ts[k - 1] < 1e-12:
                    continue
            if _hypot(
                (w.a[0] + (w.b[0] - w.a[0]) * ts[k], w.a[1] + (w.b[1] - w.a[1]) * ts[k]),
                (w.a[0] + (w.b[0] - w.a[0]) * ts[k - 1], w.a[1] + (w.b[1] - w.a[1]) * ts[k - 1]),
            ) < eps:
                continue

            def point(t, w=w):
                return (w.a[0] + (w.b[0] - w.a[0]) * t, w.a[1] + (w.b[1] - w.a[1]) * t)

            ia = node(point(ts[k - 1]))
            ib = node(point(ts[k]))
            key = tuple(sorted((ia, ib)))
            if key in unique:
                edges[unique[key]]["t"] = max(edges[unique[key]]["t"], w.t)
                continue
            unique[key] = len(edges)
            edges.append({"a": ia, "b": ib, "t": w.t, "wallId": w.id, "active": True, "rooms": 0, "interior": None})

    # Open wall stubs cannot bound rooms.
    changed = True
    while changed:
        changed = False
        degree = [0] * len(nodes)
        for e in edges:
            if e["active"]:
                degree[e["a"]] += 1
                degree[e["b"]] += 1
        for e in edges:
            if e["active"] and (degree[e["a"]] < 2 or degree[e["b"]] < 2):
                e["active"] = False
                changed = True

    halves = []
    for i, e in enumerate(edges):
        if not e["active"]:
            continue
        n = len(halves)
        halves.append({"a": e["a"], "b": e["b"], "edge": i, "twin": n + 1})
        halves.append({"a": e["b"], "b": e["a"], "edge": i, "twin": n})
        nodes[e["a"]]["out"].append(n)
        nodes[e["b"]]["out"].append(n + 1)

    for n in nodes:
        nx, ny = n["x"], n["y"]
        n["out"].sort(
            key=lambda h: math.atan2(nodes[halves[h]["b"]]["y"] - ny, nodes[halves[h]["b"]]["x"] - nx)
        )

    visited = set()
    rooms: list[DetectedRoom] = []
    for i in range(len(halves)):
        if i in visited:
            continue
        loop = []
        h = i
        while h not in visited:
            visited.add(h)
            loop.append(h)
            e = halves[h]
            out = nodes[e["b"]]["out"]
            if not out:
                h = -1
                break
            idx = out.index(e["twin"])
            h = out[(idx + len(out) - 1) % len(out)]
        if h != i or len(loop) < 3:
            continue

        sides = []
        for k in loop:
            hh = halves[k]
            sides.append({
                "a": (nodes[hh["a"]]["x"], nodes[hh["a"]]["y"]),
                "b": (nodes[hh["b"]]["x"], nodes[hh["b"]]["y"]),
                "t": edges[hh["edge"]]["t"],
                "edge": hh["edge"],
            })
        area = sum(_cross(s["a"], s["b"]) for s in sides) / 2.0
        if area < min_loop_area:
            continue
        for s in sides:
            edges[s["edge"]]["rooms"] += 1
            edges[s["edge"]]["interior"] = {"a": s["a"], "b": s["b"]}

        # Merge collinear portions so T junctions do not fragment dimensions.
        merged = True
        while merged and len(sides) > 3:
            merged = False
            for k in range(len(sides)):
                p = sides[k]
                q = sides[(k + 1) % len(sides)]
                if abs(_cross(_sub(p["b"], p["a"]), _sub(q["b"], q["a"]))) < eps and abs(p["t"] - q["t"]) < eps:
                    joined = dict(p)
                    joined["b"] = q["b"]
                    if k == len(sides) - 1:
                        sides[0] = joined
                        sides.pop()
                    else:
                        sides[k : k + 2] = [joined]
                    merged = True
                    break

        shifted = []
        for e in sides:
            u = _sub(e["b"], e["a"])
            L = math.hypot(*u) or 1.0
            # inward is a left-hand normal for a CCW loop: (-uy, ux)
            shifted.append({
                "a": (e["a"][0] - u[1] / L * e["t"] / 2.0, e["a"][1] + u[0] / L * e["t"] / 2.0),
                "u": u,
            })
        inside = []
        nside = len(shifted)
        ok_pts = True
        for k in range(nside):
            line = shifted[k]
            prev = shifted[(k + nside - 1) % nside]
            d = _cross(prev["u"], line["u"])
            if abs(d) < eps:
                inside.append(line["a"])
                continue
            t = _cross(_sub(line["a"], prev["a"]), line["u"]) / d
            inside.append((prev["a"][0] + t * prev["u"][0], prev["a"][1] + t * prev["u"][1]))
        for p in inside:
            if not (math.isfinite(p[0]) and math.isfinite(p[1])):
                ok_pts = False
                break
        if not ok_pts:
            continue
        clear_area = sum(_cross(inside[k], inside[(k + 1) % len(inside)]) for k in range(len(inside))) / 2.0
        if clear_area > min_clear_area:
            room_sides = [
                RoomSide(
                    a=sides[k]["a"],
                    b=sides[k]["b"],
                    t=sides[k]["t"],
                    inner_a=inside[k],
                    inner_b=inside[(k + 1) % len(inside)],
                )
                for k in range(len(sides))
            ]
            rooms.append(DetectedRoom(points=inside, area_sqin=clear_area, sides=room_sides))

    exterior = []
    for e in edges:
        if e["rooms"] != 1 or not e["interior"]:
            continue
        s = e["interior"]
        L = _hypot(s["b"], s["a"]) or 1.0
        exterior.append({
            **e,
            "a": (nodes[e["a"]]["x"], nodes[e["a"]]["y"]),
            "b": (nodes[e["b"]]["x"], nodes[e["b"]]["y"]),
            "outward": ((s["b"][1] - s["a"][1]) / L, -(s["b"][0] - s["a"][0]) / L),
        })

    def contains(points, p):
        inside = False
        j = len(points) - 1
        for i, a in enumerate(points):
            b = points[j]
            if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / ((b[1] - a[1]) or 1e-18) + a[0]:
                inside = not inside
            j = i
        return inside

    exposed = []
    for e in exterior:
        probe = (
            (e["a"][0] + e["b"][0]) / 2 + e["outward"][0] * (e["t"] / 2 + PROBE_EXTRA_IN),
            (e["a"][1] + e["b"][1]) / 2 + e["outward"][1] * (e["t"] / 2 + PROBE_EXTRA_IN),
        )
        if not any(contains(r.points, probe) for r in rooms):
            exposed.append(e)

    joined: list[ExteriorRun] = []
    for e in exposed:
        match = None
        for q in joined:
            if (
                q.wall_id == e["wallId"]
                and math.hypot(q.outward[0] - e["outward"][0], q.outward[1] - e["outward"][1]) < 0.15
                and (
                    _hypot(q.b, e["a"]) < eps * 8
                    or _hypot(e["b"], q.a) < eps * 8
                )
            ):
                match = q
                break
        if match:
            if _hypot(match.b, e["a"]) < eps * 8:
                match.b = e["b"]
            else:
                match.a = e["a"]
        else:
            joined.append(ExteriorRun(
                wall_id=e["wallId"],
                a=e["a"],
                b=e["b"],
                t=e["t"],
                outward=e["outward"],
            ))

    free = []
    for e in edges:
        if e["rooms"] == 0:
            free.append({
                "wall_id": e["wallId"],
                "a": (nodes[e["a"]]["x"], nodes[e["a"]]["y"]),
                "b": (nodes[e["b"]]["x"], nodes[e["b"]]["y"]),
                "t": e["t"],
            })
    return Detection(rooms=rooms, exterior=joined, free=free)


def detect_by_story(walls: Sequence[WallSeg], **kwargs) -> dict[int, Detection]:
    stories: dict[int, list[WallSeg]] = {}
    for w in walls:
        # Story 0 is the basement and stays 0 (no `or 1`).
        stories.setdefault(1 if w.story is None else int(w.story), []).append(w)
    out = {}
    for story, group in stories.items():
        det = detect_plan_rooms(group, **kwargs)
        for r in det.rooms:
            r.story = story
        out[story] = det
    return out


def walls_from_acad_items(items: Iterable[dict], default_thickness: float = 4.0, default_height_in: float = 96.0) -> list[WallSeg]:
    from wall_finish import effective_thickness, finish_from_wall_dict
    from wall_hosting import story_of

    segs = []
    for d in items:
        if d.get("type") != "wall":
            continue
        finish = finish_from_wall_dict(d, default_height_in=default_height_in)
        segs.append(WallSeg(
            id=str(d.get("id", "")),
            a=(float(d["x1"]), float(d["y1"])),
            b=(float(d["x2"]), float(d["y2"])),
            t=effective_thickness(d.get("wall_type", "interior"), finish),
            story=story_of(d),
        ))
    return segs


def format_ft_in(inches: float) -> str:
    """Match DennCad's feet-inch feel, e.g. 12'-6\"."""
    sign = "-" if inches < 0 else ""
    total = int(round(abs(inches)))
    return f"{sign}{total // 12}'-{total % 12:02d}\""
