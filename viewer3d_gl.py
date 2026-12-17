"""
Depth-buffer view of the DennCad face list.

viewer3d.paint_faces still draws the picture when this machine cannot open
an OpenGL 4.1 context, and on the offscreen test platform. Save Image and
render_model_png stay on that painter. This module reads the same faces,
the same camera, and the same filters.

The visibility loop mirrors paint_faces. Clip planes stay uniforms so an
orbit does not rebuild the mesh. Walls are already cut around openings;
the depth buffer is what makes those holes read.
"""
from __future__ import annotations

import os
import traceback

import numpy as np
from shiboken6 import VoidPtr
from PySide6.QtCore import QRect
from PySide6.QtGui import (
    QColor, QGuiApplication, QImage, QOffscreenSurface, QOpenGLContext,
    QSurfaceFormat,
)
from PySide6.QtOpenGL import (
    QOpenGLBuffer, QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat,
    QOpenGLFunctions_4_1_Core, QOpenGLShader, QOpenGLShaderProgram,
    QOpenGLVertexArrayObject,
)

from viewer3d import FOLIAGE_MATS as _FOLIAGE_MATS  # Duplex walk bug 6
from viewer3d import (
    _FILL, _FIXTURES, _FRAMING, _INSIDE, _LIGHT, _ROOF_LID, _ROOF_MATS,
    _STAGE_RANK, _camera_matrix, _lifted, _normal, _palette, _section_planes,
    _siding_of, _stage_allows, _story_keeps, _sun_from_hour, SKY_LOOKS,
    interior_hidden, stage_mat,
)

_MAX_EDGE = 1600
_SHADOW = 2048
_COS20 = 0.93969262078  # creases tighter than about 20 degrees stay

# Vertex kind. Flat across a face so the fragment shader can branch on it.
K_PLAIN = 0.0
K_SIDING = 1.0
K_SHINGLE = 2.0
K_METAL = 3.0
K_DECK = 4.0
K_GLASS = 5.0
K_GROUND = 6.0
K_LOUVER = 8.0
K_REMAP = 11.0  # shutter / rail: keep the swatch, no course lines

_SKY_VS = """
#version 330 core
layout(location=0) in vec2 aPos;
void main() { gl_Position = vec4(aPos, 0.999, 1.0); }
"""

_SKY_FS = """
#version 330 core
uniform vec3 uTop;
uniform vec3 uBot;
uniform vec2 uSize;
out vec4 fragColor;
void main() {
    vec2 uv = gl_FragCoord.xy / max(uSize, vec2(1.0));
    vec3 col = mix(uBot, uTop, clamp(uv.y, 0.0, 1.0));
    float v = length(uv - vec2(0.50, 0.62));
    col += vec3(0.045) * clamp(1.0 - v * 1.35, 0.0, 1.0);
    fragColor = vec4(col, 1.0);
}
"""

_SHADOW_VS = """
#version 330 core
layout(location=0) in vec3 aPos;
uniform vec3 uShCenter;
uniform vec3 uShRight;
uniform vec3 uShUp;
uniform vec3 uShFwd;
uniform vec2 uShScale;
uniform vec2 uShRange;
out vec3 vWorld;
void main() {
    vWorld = aPos;
    vec3 rel = aPos - uShCenter;
    float lx = dot(rel, uShRight);
    float ly = dot(rel, uShUp);
    float lz = dot(rel, uShFwd);
    float d = (lz - uShRange.x) / max(uShRange.y - uShRange.x, 1.0);
    gl_Position = vec4(lx / uShScale.x, ly / uShScale.y, d * 2.0 - 1.0, 1.0);
}
"""

_SHADOW_FS = """
#version 330 core
in vec3 vWorld;
uniform int uClipN;
uniform vec4 uC0, uC1, uC2, uC3, uC4, uC5, uC6, uC7;
out vec4 fragColor;

void main() {
    vec3 p = vWorld;
    if (uClipN > 0 && dot(p, uC0.xyz) > uC0.w) discard;
    if (uClipN > 1 && dot(p, uC1.xyz) > uC1.w) discard;
    if (uClipN > 2 && dot(p, uC2.xyz) > uC2.w) discard;
    if (uClipN > 3 && dot(p, uC3.xyz) > uC3.w) discard;
    if (uClipN > 4 && dot(p, uC4.xyz) > uC4.w) discard;
    if (uClipN > 5 && dot(p, uC5.xyz) > uC5.w) discard;
    if (uClipN > 6 && dot(p, uC6.xyz) > uC6.w) discard;
    if (uClipN > 7 && dot(p, uC7.xyz) > uC7.w) discard;
    float z = gl_FragCoord.z;
    vec4 bit = vec4(1.0, 255.0, 65025.0, 16581375.0);
    vec4 enc = fract(z * bit);
    enc -= enc.yzww * vec4(1.0/255.0, 1.0/255.0, 1.0/255.0, 0.0);
    fragColor = enc;
}
"""

_MESH_VS = """
#version 330 core
layout(location=0) in vec3 aPos;
layout(location=1) in vec3 aNrm;
layout(location=2) in vec3 aCol;
layout(location=3) in float aAlong;
layout(location=4) in float aAcross;
layout(location=5) in float aKind;

uniform vec3 uR0, uR1, uR2;
uniform vec3 uCenter;
uniform vec2 uOrigin;
uniform vec2 uSize;
uniform float uFocal;
uniform float uDist;
uniform float uOrtho;
uniform vec2 uDepth;
uniform float uMirror;
uniform float uGroundZ;
uniform float uEdge;

out vec3 vWorld;
out vec3 vNrm;
out vec3 vCol;
out float vAlong;
out float vAcross;
out float vSrcZ;
flat out float vKind;

void main() {
    vec3 world = aPos;
    if (uMirror > 0.5) {
        world.z = 2.0 * uGroundZ - world.z - 0.8;
    }
    vec3 rel = world - uCenter;
    vec3 cv = vec3(dot(uR0, rel), dot(uR1, rel), dot(uR2, rel));
    // Horizontal forward, so a plumb edge keeps one screen x.
    float ce = uR2.z;
    float se = -uR1.z;
    float yawY = ce * cv.y + se * cv.z;
    float distSafe = max(uDist, 1.0);
    float denom = (uOrtho > 0.5) ? uDist : max(yawY + uDist, 1.0);
    // Keep clip w near 1. A raw depth of several thousand zeroes the
    // interpolated color on this driver.
    float wclip = (uOrtho > 0.5) ? 1.0 : denom / distSafe;
    vec2 s = vec2(uOrigin.x + uFocal * cv.x / denom,
                  uOrigin.y - uFocal * cv.z / denom);
    float ndx = s.x / uSize.x * 2.0 - 1.0;
    float ndy = 1.0 - s.y / uSize.y * 2.0;
    // Window depth has to be affine in the same distance clip w uses.
    // A tilted cv.y here bows across one roof quad and the gable wins.
    float clipZ;
    if (uOrtho > 0.5) {
        float zd = (cv.y - uDepth.x) / max(uDepth.y - uDepth.x, 1.0);
        clipZ = zd * 2.0 - 1.0;
    } else {
        float eye = denom;
        float zn = max(uDepth.x, 1.0);
        float zf = max(uDepth.y, zn + 1.0);
        clipZ = ((zf + zn) * eye - 2.0 * zn * zf) / ((zf - zn) * distSafe);
    }
    // A fixed nudge, not a slope offset. Shingles beat a coplanar rake.
    float bias = 0.0;
    if (aKind > 1.5 && aKind < 3.5) bias += 0.0016;
    if (uEdge > 0.5) bias += 0.0036;
    if (uMirror > 0.5) bias -= 0.004;
    clipZ -= bias * wclip;
    gl_Position = vec4(ndx * wclip, ndy * wclip, clipZ, wclip);
    vWorld = world;
    vNrm = aNrm;
    vCol = aCol;
    vAlong = aAlong;
    vAcross = aAcross;
    vSrcZ = aPos.z;
    vKind = aKind;
}
"""

_MESH_FS = """
#version 330 core
in vec3 vWorld;
in vec3 vNrm;
in vec3 vCol;
in float vAlong;
in float vAcross;
in float vSrcZ;
flat in float vKind;

uniform vec3 uLight;
uniform vec3 uFill;
uniform int uClipN;
uniform vec4 uC0, uC1, uC2, uC3, uC4, uC5, uC6, uC7;
uniform float uMirror;
uniform float uGroundZ;
uniform float uEdge;
uniform float uEdgeAlpha;
uniform vec3 uEdgeColor;
uniform float uForceAlpha;
uniform float uDoPattern;
uniform float uUseShadow;
uniform float uSid;
uniform float uExposure;
uniform float uHi;
uniform float uLo;
uniform float uJoint;
uniform float uSpacing;
uniform float uBatten;
uniform float uWidth;
uniform float uRise;
uniform float uBond;
uniform sampler2D uShadow;
uniform vec3 uShCenter;
uniform vec3 uShRight;
uniform vec3 uShUp;
uniform vec3 uShFwd;
uniform vec2 uShScale;
uniform vec2 uShRange;

out vec4 fragColor;

float unpackD(vec4 c) {
    return dot(c, vec4(1.0, 1.0/255.0, 1.0/65025.0, 1.0/16581375.0));
}

void clipAt(vec3 p) {
    if (uClipN > 0 && dot(p, uC0.xyz) > uC0.w) discard;
    if (uClipN > 1 && dot(p, uC1.xyz) > uC1.w) discard;
    if (uClipN > 2 && dot(p, uC2.xyz) > uC2.w) discard;
    if (uClipN > 3 && dot(p, uC3.xyz) > uC3.w) discard;
    if (uClipN > 4 && dot(p, uC4.xyz) > uC4.w) discard;
    if (uClipN > 5 && dot(p, uC5.xyz) > uC5.w) discard;
    if (uClipN > 6 && dot(p, uC6.xyz) > uC6.w) discard;
    if (uClipN > 7 && dot(p, uC7.xyz) > uC7.w) discard;
}

float lapCourse(vec3 w) {
    float t = fract(w.z / max(uExposure, 0.5));
    if (uJoint > 0.5) t = 1.0 - t;
    float body = mix(uLo, uHi, smoothstep(0.0, 0.28, t));
    float joint = smoothstep(0.055, 0.0, t);
    return mix(body, min(body, 0.62), joint);
}

float battenCourse(float along) {
    float sp = max(uSpacing, 1.0);
    float t = fract(along / sp);
    float bw = clamp(uBatten / sp, 0.02, 0.85);
    float strip = step(t, bw);
    float edge = smoothstep(0.025, 0.0, abs(t - bw));
    return mix(0.94, 1.08, strip) * mix(1.0, 0.70, edge);
}

float shakeCourse(vec3 w, float along) {
    float row = floor(w.z / max(uExposure, 1.0));
    float t = fract(w.z / max(uExposure, 1.0));
    float u = fract(along / 8.0 + mod(row, 2.0) * 0.5);
    float course = smoothstep(0.08, 0.0, t);
    float tab = smoothstep(0.05, 0.0, min(u, 1.0 - u));
    return 1.0 - 0.30 * clamp(course + tab, 0.0, 1.0);
}

float scallopCourse(vec3 w, float along) {
    float expv = max(uExposure, 1.0);
    float row = floor(w.z / expv);
    float t = fract(w.z / expv);
    float u = fract(along / max(uWidth, 1.0) + mod(row, 2.0) * 0.5);
    float arch = sin(u * 3.14159265);
    float belly = abs(t - (0.15 + 0.55 * (1.0 - arch) * uRise));
    float edge = smoothstep(0.07, 0.0, belly);
    float side = smoothstep(0.06, 0.0, min(u, 1.0 - u));
    return 1.0 - 0.32 * clamp(max(edge, side), 0.0, 1.0);
}

float brickCourse(vec3 w, float along) {
    float eh = max(uExposure, 1.0);
    float row = floor(w.z / eh);
    float t = fract(w.z / eh);
    float shift = mod(row, 2.0) * 0.5;
    float len = (uBond > 0.5) ? (11.0 + mod(row, 3.0) * 5.0) : 8.0;
    float u = fract(along / len + shift);
    float mortar = max(smoothstep(0.09, 0.0, t),
                       smoothstep(0.055, 0.0, min(u, 1.0 - u)));
    return mix(1.0, 0.58, mortar);
}

float shingleCourse(float along, float across) {
    float row = floor(across / 10.0);
    float t = fract(across / 10.0);
    float u = fract(along / 12.0 + mod(row, 2.0) * 0.5);
    float course = smoothstep(0.10, 0.0, t);
    float tab = smoothstep(0.045, 0.0, min(u, 1.0 - u));
    return 1.0 - 0.28 * clamp(course + tab * 0.9, 0.0, 1.0);
}

float metalCourse(float along) {
    float t = fract(along / 24.0);
    return 1.0 - 0.26 * smoothstep(0.045, 0.0, min(t, 1.0 - t));
}

float deckCourse(float along) {
    float t = fract(along / 5.5);
    float gap = smoothstep(0.08, 0.0, t);
    float grain = 0.95 + 0.05 * sin(along * 0.65);
    return grain * (1.0 - 0.30 * gap);
}

float louverCourse(vec3 w) {
    float t = fract(w.z / 2.25);
    return mix(0.62, 1.05, smoothstep(0.0, 0.45, t));
}

float courseFade(float inches, float coord) {
    // A course thinner than a pixel turns into speckle. Fade it back to the swatch.
    return smoothstep(0.55, 1.7, inches / max(fwidth(coord), 0.001));
}

float courses(vec3 w, float along, float across, float kind) {
    if (uDoPattern < 0.5) return 1.0;
    if (kind > 0.5 && kind < 1.5) {
        float c = 1.0;
        float fade = 1.0;
        if (uSid < 0.5) { c = lapCourse(w); fade = courseFade(uExposure, w.z); }
        else if (uSid < 1.5) { c = battenCourse(along); fade = courseFade(uSpacing, along); }
        else if (uSid < 2.5) { c = shakeCourse(w, along); fade = courseFade(uExposure, w.z); }
        else if (uSid < 3.5) { c = scallopCourse(w, along); fade = courseFade(uExposure, w.z); }
        else if (uSid < 4.5) { c = brickCourse(w, along); fade = courseFade(max(uExposure, 2.0), w.z); }
        return mix(1.0, c, fade);
    }
    if (kind > 1.5 && kind < 2.5) return mix(1.0, shingleCourse(along, across), courseFade(10.0, across));
    if (kind > 2.5 && kind < 3.5) return mix(1.0, metalCourse(along), courseFade(24.0, along));
    if (kind > 3.5 && kind < 4.5) return mix(1.0, deckCourse(along), courseFade(5.5, along));
    if (kind > 7.5 && kind < 8.5) return mix(1.0, louverCourse(w), courseFade(2.25, w.z));
    if (kind > 5.5 && kind < 6.5) {
        float lx = abs(fract(w.x / 120.0) - 0.5);
        float ly = abs(fract(w.y / 120.0) - 0.5);
        float line = max(smoothstep(0.47, 0.50, lx), smoothstep(0.47, 0.50, ly));
        return mix(1.0, mix(1.0, 0.72, line), courseFade(120.0, w.x));
    }
    return 1.0;
}

float shadowVis(vec3 p, vec3 nrm) {
    vec3 q = p + nrm * 3.0;
    vec3 rel = q - uShCenter;
    float lx = dot(rel, uShRight);
    float ly = dot(rel, uShUp);
    float lz = dot(rel, uShFwd);
    float u = lx / uShScale.x * 0.5 + 0.5;
    float v = ly / uShScale.y * 0.5 + 0.5;
    if (u < 0.001 || u > 0.999 || v < 0.001 || v > 0.999) return 1.0;
    float d = (lz - uShRange.x) / max(uShRange.y - uShRange.x, 1.0);
    vec2 texel = vec2(1.0 / 2048.0) * 1.35;
    float vis = 0.0;
    for (int j = -1; j <= 1; j++) {
        for (int i = -1; i <= 1; i++) {
            vec2 o = texel * vec2(float(i), float(j));
            vis += (d - 0.0042 > unpackD(texture(uShadow, vec2(u, v) + o))) ? 0.58 : 1.0;
        }
    }
    return vis / 9.0;
}

void main() {
    vec3 world = vWorld;
    if (uMirror > 0.5 && world.z > uGroundZ - 0.15) discard;
    clipAt(world);
    if (uEdge > 0.5) {
        fragColor = vec4(uEdgeColor, uEdgeAlpha);
        return;
    }
    vec3 n = normalize(vNrm);
    float ndl = abs(dot(n, uLight));
    float nfl = max(dot(n, uFill), 0.0);
    float sun = ndl;
    if (uUseShadow > 0.5 && uMirror < 0.5) sun *= shadowVis(world, n);
    float hemi = clamp(n.z * 0.5 + 0.5, 0.0, 1.0);
    float shade = 0.16 + 0.52 * sun + 0.10 * nfl + 0.24 * hemi;
    if (vKind == 1.0) {
        float t = clamp((shade - 0.16) / 0.86, 0.0, 1.0);
        shade = 0.58 + 0.42 * t;
    } else if (vKind == 8.0 || vKind == 11.0) {
        float t = clamp((shade - 0.16) / 0.86, 0.0, 1.0);
        shade = 0.70 + 0.30 * t;
    }
    vec3 rgb = vCol * shade * courses(world, vAlong, vAcross, vKind);
    if (uDoPattern > 0.5 && vKind > 0.5 && vKind < 4.6) {
        float grit = fract(sin(dot(floor(world.xy * 0.03 + world.z * 0.01), vec2(127.1, 311.7))) * 43758.5453);
        rgb *= mix(0.965, 1.035, grit);
    }
    float alpha = 1.0;
    if (vKind > 4.5 && vKind < 5.5) alpha = 0.45;
    if (uMirror > 0.5) {
        float lift = clamp((vSrcZ - uGroundZ) / 120.0, 0.0, 1.0);
        rgb *= 0.35;
        alpha = mix(0.14, 0.0, lift);
    }
    if (uForceAlpha >= 0.0) alpha = uForceAlpha;
    fragColor = vec4(rgb, alpha);
}
"""


def _offscreen():
    app = QGuiApplication.instance()
    if app is None:
        return True
    if app.platformName() == 'offscreen':
        return True
    return os.environ.get('QT_QPA_PLATFORM', '').lower().startswith('offscreen')


def _hex(value):
    c = QColor(str(value or ''))
    if not c.isValid():
        c = QColor('#888888')
    return (float(c.redF()), float(c.greenF()), float(c.blueF()))


def _pixel_size(w, h, dpr):
    w = max(2, int(w))
    h = max(2, int(h))
    try:
        dpr = float(dpr)
    except (TypeError, ValueError):
        dpr = 1.0
    if dpr < 1.0:
        dpr = 1.0
    pw = max(2, int(round(w * dpr)))
    ph = max(2, int(round(h * dpr)))
    long_edge = max(pw, ph)
    if long_edge > _MAX_EDGE:
        scale = _MAX_EDGE / float(long_edge)
        pw = max(2, int(round(pw * scale)))
        ph = max(2, int(round(ph * scale)))
    return pw, ph


def _axes(verts, normal, mat):
    n = np.asarray(normal, float)
    if mat == 'deck':
        best = None
        best_l = -1.0
        count = len(verts)
        for i in range(count):
            a = np.asarray(verts[i], float)
            b = np.asarray(verts[(i + 1) % count], float)
            delta = b - a
            length = float(np.linalg.norm(delta))
            if length > best_l:
                best_l = length
                best = delta
        if best is None or best_l < 1e-4:
            return np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])
        long = best / best_l
        seam = np.cross(n, long)
        seam_l = float(np.linalg.norm(seam))
        if seam_l < 1e-6:
            seam = np.array([1.0, 0.0, 0.0])
        else:
            seam = seam / seam_l
        return seam, long
    horizontal = np.array([n[0], n[1], 0.0])
    span = float(np.linalg.norm(horizontal))
    if span < 1e-4:
        return np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])
    along = np.array([-n[1], n[0], 0.0]) / span
    up = np.array([0.0, 0.0, 1.0])
    slope = up - n * float(np.dot(n, up))
    slope_l = float(np.linalg.norm(slope))
    if slope_l < 1e-6:
        slope = up
    else:
        slope = slope / slope_l
    return along, slope


def _kind_for(mat, detail, pattern, style):
    if mat == 'glass':
        return K_GLASS
    if mat == 'ground':
        return K_GROUND
    if style == 'lines':
        return K_PLAIN
    if not pattern:
        if mat in ('wall_ext', 'gable', 'shutter', 'rail'):
            return K_REMAP
        return K_PLAIN
    if mat in ('wall_ext', 'gable'):
        return K_SIDING
    if mat == 'shutter' and detail == 'louver':
        return K_LOUVER
    if mat in ('shutter', 'rail'):
        return K_REMAP
    if mat == 'roof':
        return K_METAL if detail == 'metal' else K_SHINGLE
    if mat == 'deck':
        return K_DECK
    return K_PLAIN


def _face_color(mat, rgb, colors, style, stage, mode):
    if style == 'lines':
        if mat == 'ground':
            return _hex('#dedad2')
        return _hex('#f4f1ea')
    if style == 'clay' and mat != 'glass':
        return _hex('#d9d3c7')
    if rgb:
        return _hex(rgb)
    if mode == 'interior' and mat == 'ceiling':
        return _hex('#f7f4ee')
    if stage in ('sheathing', 'seq_sheath') and mat in ('wall_ext', 'gable', 'roof'):
        return _hex('#d8b56a')
    if stage in ('seq_openings', 'seq_roofing') and mat in ('wall_ext', 'gable'):
        return _hex('#e8e6e0')
    if stage == 'seq_openings' and mat == 'roof':
        return _hex('#d8b56a')
    if stage in ('sheathing', 'exterior', 'drywall', 'seq_sheath', 'seq_openings', 'seq_roofing',
                 'seq_exterior', 'seq_drywall') and mat == 'floor':
        return _hex('#c9a66b')
    return _hex(colors.get(mat, '#888888'))


def _qkey(a, b):
    ka = (int(round(a[0] * 20.0)), int(round(a[1] * 20.0)), int(round(a[2] * 20.0)))
    kb = (int(round(b[0] * 20.0)), int(round(b[1] * 20.0)), int(round(b[2] * 20.0)))
    if ka == kb:
        return None
    return (ka, kb) if ka < kb else (kb, ka)


def _sky_colors(colors, style, sky_name):
    if style == 'lines' and sky_name not in SKY_LOOKS:
        return _hex('#f7f5f0'), _hex('#e7e2d8')
    if sky_name in SKY_LOOKS:
        top, bot = SKY_LOOKS[sky_name]
        return _hex(top), _hex(bot)
    return (_hex(colors.get('sky_top', '#16202c')),
            _hex(colors.get('sky_bot', '#33475a')))


def _siding_uniforms(colors):
    style = _siding_of(colors)
    kind = style.get('kind') or 'lap'
    sid = {'lap': 0.0, 'batten': 1.0, 'shake': 2.0, 'scallop': 3.0,
           'masonry': 4.0, 'smooth': 5.0}.get(kind, 0.0)
    bond = 1.0 if style.get('bond') == 'stone' else 0.0
    joint = 1.0 if style.get('joint') == 'top' else 0.0
    return {
        'uSid': sid,
        'uExposure': float(style.get('exposure', 4.0) or 4.0),
        'uHi': float(style.get('hi', 1.0) or 1.0),
        'uLo': float(style.get('lo', 0.8) or 0.8),
        'uJoint': joint,
        'uSpacing': float(style.get('spacing', 12.0) or 12.0),
        'uBatten': float(style.get('batten', 2.5) or 2.5),
        'uWidth': float(style.get('width', 8.0) or 8.0),
        'uRise': float(style.get('rise', 0.6) or 0.6),
        'uBond': bond,
    }


class _Gpu:
    def __init__(self):
        self.ctx = None
        self.surface = None
        self.gl = None
        self.failed = False
        self.reason = ''
        self.mesh_prog = None
        self.sky_prog = None
        self.shadow_prog = None
        self.sky_buf = None
        self.vao = None
        self.vbo = None
        self.mesh_key = None
        self.blocks = {}
        self.edge_range = (0, 0)
        self.pos = np.zeros((0, 3), np.float32)
        self.ground_z = 0.0
        self.shadow = None
        self.shadow_key = None
        self.msaa = None
        self.resolve = None
        self.size = (0, 0)
        self._locs = {}

    def _fail(self, text):
        self.failed = True
        self.reason = text
        return None

    def _ensure(self):
        if self.failed:
            return False
        if self.gl is not None:
            return True
        fmt = QSurfaceFormat()
        fmt.setVersion(4, 1)
        fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
        fmt.setDepthBufferSize(24)
        ctx = QOpenGLContext()
        ctx.setFormat(fmt)
        if not ctx.create():
            return self._fail('context') is None and False
        surface = QOffscreenSurface()
        surface.setFormat(ctx.format())
        surface.create()
        if not surface.isValid() or not ctx.makeCurrent(surface):
            return self._fail('surface') is None and False
        gl = QOpenGLFunctions_4_1_Core()
        if not gl.initializeOpenGLFunctions():
            ctx.doneCurrent()
            return self._fail('functions') is None and False
        if not self._link(gl):
            ctx.doneCurrent()
            return False
        self.ctx = ctx
        self.surface = surface
        self.gl = gl
        return True

    def _link(self, gl):
        self.sky_prog = self._program(_SKY_VS, _SKY_FS)
        self.shadow_prog = self._program(_SHADOW_VS, _SHADOW_FS)
        self.mesh_prog = self._program(_MESH_VS, _MESH_FS)
        if self.sky_prog is None or self.shadow_prog is None or self.mesh_prog is None:
            return False
        self.sky_vao = QOpenGLVertexArrayObject()
        self.sky_buf = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        if not self.sky_vao.create() or not self.sky_buf.create():
            return self._fail('sky buffer') is None and False
        tri = np.array([-1, -1, 3, -1, -1, 3], np.float32)
        self.sky_vao.bind()
        self.sky_buf.bind()
        raw = tri.tobytes()
        self.sky_buf.allocate(raw, len(raw))
        gl.glEnableVertexAttribArray(0)
        # PySide6 takes the buffer offset as a void* (VoidPtr), not an int.
        gl.glVertexAttribPointer(0, 2, 0x1406, False, 8, VoidPtr(0))
        self.sky_vao.release()
        self.sky_buf.release()
        return True

    def _program(self, vs, fs):
        prog = QOpenGLShaderProgram()
        ok_vs = prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, vs)
        ok_fs = prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, fs)
        ok = prog.link()
        if not (ok_vs and ok_fs and ok):
            self.reason = prog.log() or 'shader'
            self.failed = True
            return None
        return prog

    def _loc(self, prog, name):
        key = (id(prog), name)
        hit = self._locs.get(key)
        if hit is None:
            hit = prog.uniformLocation(name)
            self._locs[key] = hit
        return hit

    def _f(self, prog, name, value):
        loc = self._loc(prog, name)
        if loc >= 0:
            self.gl.glUniform1f(loc, float(value))

    def _i(self, prog, name, value):
        loc = self._loc(prog, name)
        if loc >= 0:
            self.gl.glUniform1i(loc, int(value))

    def _v2(self, prog, name, x, y):
        loc = self._loc(prog, name)
        if loc >= 0:
            self.gl.glUniform2f(loc, float(x), float(y))

    def _v3(self, prog, name, xyz):
        loc = self._loc(prog, name)
        if loc >= 0:
            self.gl.glUniform3f(loc, float(xyz[0]), float(xyz[1]), float(xyz[2]))

    def _clips(self, prog, planes):
        self._i(prog, 'uClipN', len(planes))
        names = ('uC0', 'uC1', 'uC2', 'uC3', 'uC4', 'uC5', 'uC6', 'uC7')
        for i, name in enumerate(names):
            if i < len(planes):
                origin, normal = planes[i]
                normal = np.asarray(normal, float)
                origin = np.asarray(origin, float)
                limit = float(np.dot(origin, normal))
                loc = self._loc(prog, name)
                if loc >= 0:
                    self.gl.glUniform4f(
                        loc, float(normal[0]), float(normal[1]),
                        float(normal[2]), limit)
            else:
                loc = self._loc(prog, name)
                if loc >= 0:
                    self.gl.glUniform4f(loc, 0.0, 0.0, 0.0, 0.0)

    def _planes(self, faces, cam, filters, mode):
        """Section box plus the cutaway plane. Same keep-half as paint_faces."""
        filters = filters or {}
        explode = float(cam.get('explode', 0) or 0)
        planes = []
        section = filters.get('section') or None
        if section:
            planes.extend(_section_planes(faces, section, explode))
        if filters.get('cutaway') and mode == 'exterior':
            R = _camera_matrix(cam['az'], cam['el'])
            center = np.asarray(cam['center'], float)
            view_right = R.T @ np.array([1.0, 0.0, 0.0])
            planes.append((center, view_right))
        return planes[:8]

    def _collect(self, faces, cam, colors, mode, filters):
        """Match the painter's visibility, then fan-triangulate what remains."""
        colors = _palette(colors)
        filters = filters or {}
        explode = float(cam.get('explode', 0) or 0)
        show_framing = filters.get('framing', True)
        show_fixtures = filters.get('fixtures', True)
        cutaway = bool(filters.get('cutaway'))
        stage = filters.get('stage') or 'furnished'
        rank = _STAGE_RANK.get(stage, 4)
        style = filters.get('style') or 'shaded'
        if style not in ('shaded', 'clay', 'lines'):
            style = 'shaded'
        ghost = float(filters.get('ghost') or 0.0)
        story = int(filters.get('story') or 0)
        pattern = style == 'shaded' and stage not in ('sheathing', 'seq_sheath', 'seq_openings', 'seq_roofing') and ghost <= 0.0
        R = _camera_matrix(cam['az'], cam['el'])
        center = np.asarray(cam['center'], float)
        view_world = R.T @ np.array([0.0, 1.0, 0.0])
        top_lift = 1
        if story:
            lifts = [int(fc.get('lift', 1)) for fc in faces
                     if fc.get('m') not in _ROOF_MATS and fc.get('m') != 'ground']
            top_lift = max(lifts) if lifts else 1

        pack = []
        buckets = {'ground': [], 'opaque': [], 'ghost': [], 'glass': []}
        edges = {}
        ground_z = []
        interior_skip = (interior_hidden(faces, center, view_world)
                         if mode == 'interior' else None)

        for fc in faces:
            mat = fc['m']
            if not _stage_allows(stage_mat(fc), rank, filters.get('framing_ghost'), filters.get('subfloor', True)):
                continue
            if not show_framing and mat in _FRAMING:
                continue
            if not show_fixtures and mat in _FIXTURES:
                continue
            if filters.get('roof_off') and mat in _ROOF_LID:
                continue
            if filters.get('foliage') is False and mat in _FOLIAGE_MATS:
                continue                    # Duplex walk bug 6: Foliage off hides plan trees
            lift = fc.get('lift', 1)
            if not _story_keeps(mat, lift, story, top_lift):
                continue
            verts = [_lifted(p, lift, explode) for p in fc['v']]
            if len(verts) < 3:
                continue
            cen = np.mean(np.asarray(verts, float), axis=0)
            if (mode == 'exterior' and not cutaway and explode < 1.0
                    and mat in _INSIDE and rank != 0):
                continue
            if interior_skip is not None and id(fc) in interior_skip:
                continue
            if style == 'lines' and mat == 'glass':
                continue
            n = _normal(verts)
            # Ridge cap in the roof's own material (owner rule), not trim paint.
            cmat = ('roof' if mat == 'ridge' and not fc.get('rgb')
                    and (fc.get('detail') or '') in ('metal', 'shingles', 'shingle') else mat)
            col = _face_color(cmat, fc.get('rgb'), colors, style, stage, mode)
            kind = _kind_for(mat, fc.get('detail'), pattern, style)
            along, across = _axes(verts, n, mat)
            base = len(pack)
            nrm = (float(n[0]), float(n[1]), float(n[2]))
            for p in verts:
                pa = float(np.dot(p, along))
                pc = float(np.dot(p, across))
                pack.append((
                    float(p[0]), float(p[1]), float(p[2]),
                    nrm[0], nrm[1], nrm[2],
                    col[0], col[1], col[2],
                    pa, pc, kind,
                ))
            count = len(verts)
            target = 'opaque'
            if mat == 'ground':
                target = 'ground'
                ground_z.extend(float(p[2]) for p in verts)
            elif mat == 'glass':
                target = 'glass'
            elif ghost > 0.0 and mat in ('wall_ext', 'wall_int', 'trim'):
                target = 'ghost'
            tri = buckets[target]
            for i in range(1, count - 1):
                tri.extend((base, base + i, base + i + 1))
            if mat != 'glass':
                for i in range(count):
                    a = verts[i]
                    b = verts[(i + 1) % count]
                    key = _qkey(a, b)
                    if key is None:
                        continue
                    rec = edges.get(key)
                    if rec is None:
                        edges[key] = {'n': [nrm], 'a': a, 'b': b}
                    else:
                        rec['n'].append(nrm)

        line = []
        for rec in edges.values():
            normals = rec['n']
            keep = len(normals) == 1
            if not keep:
                found = False
                pairs = len(normals)
                for i in range(pairs):
                    ni = normals[i]
                    for j in range(i + 1, pairs):
                        nj = normals[j]
                        dot = ni[0] * nj[0] + ni[1] * nj[1] + ni[2] * nj[2]
                        if dot < _COS20:
                            found = True
                            break
                    if found:
                        break
                keep = found
            if not keep:
                continue
            a, b = rec['a'], rec['b']
            for p in (a, b):
                line.append((
                    float(p[0]), float(p[1]), float(p[2]),
                    0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, K_PLAIN,
                ))
        return pack, buckets, line, ground_z, colors, style, pattern, ghost

    def _upload(self, pack, buckets, line, ground_z):
        gl = self.gl
        if self.vao is not None:
            self.vao.destroy()
            self.vbo.destroy()
            self.vao = None
        if not pack and not line:
            self.blocks = {}
            self.edge_range = (0, 0)
            self.pos = np.zeros((0, 3), np.float32)
            self.ground_z = 0.0
            return
        verts = pack + line
        arr = np.asarray(verts, np.float32)
        blocks = {}
        for name in ('ground', 'opaque', 'ghost', 'glass'):
            block = buckets.get(name) or []
            blocks[name] = np.ascontiguousarray(block, np.uint32) if block else None
        # No element buffer on the VAO. This Qt binding treats the draw
        # pointer as client indices, and a bound buffer would read it as an offset.
        self.blocks = blocks
        self.edge_range = (len(pack), len(line))
        self.vao = QOpenGLVertexArrayObject()
        self.vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        if not self.vao.create() or not self.vbo.create():
            raise RuntimeError('buffer')
        self.vao.bind()
        self.vbo.bind()
        raw = arr.tobytes()
        self.vbo.allocate(raw, len(raw))
        stride = 12 * 4
        offsets = (0, 12, 24, 36, 40, 44)
        sizes = (3, 3, 3, 1, 1, 1)
        for loc, size, offset in zip(range(6), sizes, offsets):
            gl.glEnableVertexAttribArray(loc)
            gl.glVertexAttribPointer(loc, size, 0x1406, False, stride, VoidPtr(offset))
        self.vao.release()
        self.pos = np.ascontiguousarray(arr[:, 0:3])
        self.ground_z = float(np.median(ground_z)) if ground_z else 0.0

    def _color_target(self, pw, ph):
        if self.size == (pw, ph) and self.resolve is not None and self.resolve.isValid():
            return
        fmt = QOpenGLFramebufferObjectFormat()
        fmt.setAttachment(QOpenGLFramebufferObject.Attachment.Depth)
        fmt.setSamples(4)
        msaa = QOpenGLFramebufferObject(pw, ph, fmt)
        plain = QOpenGLFramebufferObjectFormat()
        plain.setAttachment(QOpenGLFramebufferObject.Attachment.Depth)
        resolve = QOpenGLFramebufferObject(pw, ph, plain)
        if not resolve.isValid():
            raise RuntimeError('framebuffer')
        self.msaa = msaa if msaa.isValid() else None
        self.resolve = resolve
        self.size = (pw, ph)

    def _shadow_target(self):
        if self.shadow is not None and self.shadow.isValid():
            return
        fmt = QOpenGLFramebufferObjectFormat()
        fmt.setAttachment(QOpenGLFramebufferObject.Attachment.Depth)
        buf = QOpenGLFramebufferObject(_SHADOW, _SHADOW, fmt)
        if not buf.isValid():
            self.shadow = None
            return
        gl = self.gl
        gl.glBindTexture(0x0DE1, int(buf.texture()))
        gl.glTexParameteri(0x0DE1, 0x2801, 0x2600)
        gl.glTexParameteri(0x0DE1, 0x2800, 0x2600)
        gl.glTexParameteri(0x0DE1, 0x2802, 0x812F)
        gl.glTexParameteri(0x0DE1, 0x2803, 0x812F)
        gl.glBindTexture(0x0DE1, 0)
        self.shadow = buf

    def _light_frame(self, light):
        forward = -np.asarray(light, float)
        forward = forward / (np.linalg.norm(forward) or 1.0)
        up = np.array([0.0, 0.0, 1.0])
        if abs(float(np.dot(forward, up))) > 0.92:
            up = np.array([0.0, 1.0, 0.0])
        right = np.cross(forward, up)
        right = right / (np.linalg.norm(right) or 1.0)
        up = np.cross(right, forward)
        up = up / (np.linalg.norm(up) or 1.0)
        rel = self.pos - np.mean(self.pos, axis=0)
        center = np.mean(self.pos, axis=0)
        lx = rel @ right
        ly = rel @ up
        lz = (self.pos - center) @ forward
        sx = max(float(np.max(np.abs(lx))), 1.0) * 1.12
        sy = max(float(np.max(np.abs(ly))), 1.0) * 1.12
        z0 = float(np.min(lz)) - 40.0
        z1 = float(np.max(lz)) + 40.0
        if z1 - z0 < 1.0:
            z1 = z0 + 1.0
        return center, right, up, forward, sx, sy, z0, z1

    def _set_camera(self, prog, cam, pw, ph, mirror):
        fov = float(cam.get('fov', 1.0) or 1.0)
        if fov < 0.35:
            fov = 0.35
        elif fov > 3.0:
            fov = 3.0
        dist = float(cam.get('dist', 1000.0)) * fov
        if abs(dist) < 1e-6:
            dist = 1.0
        focal = float(cam.get('scale', 1.0)) * dist
        R = _camera_matrix(cam['az'], cam['el'])
        center = np.asarray(cam['center'], float)
        proj = cam.get('proj') or 'persp'
        self._v3(prog, 'uR0', R[0])
        self._v3(prog, 'uR1', R[1])
        self._v3(prog, 'uR2', R[2])
        self._v3(prog, 'uCenter', center)
        self._v2(prog, 'uOrigin', pw * 0.5 + float(cam.get('panx', 0) or 0),
                 ph * 0.5 + float(cam.get('pany', 0) or 0))
        self._v2(prog, 'uSize', pw, ph)
        self._f(prog, 'uFocal', focal)
        self._f(prog, 'uDist', dist)
        self._f(prog, 'uOrtho', 1.0 if proj == 'ortho' else 0.0)
        self._f(prog, 'uMirror', 1.0 if mirror else 0.0)
        self._f(prog, 'uGroundZ', self.ground_z)
        if len(self.pos):
            rel = self.pos - center
            if proj == 'ortho':
                depth = rel @ R[1]
                z0 = float(np.min(depth)) - 12.0
                z1 = float(np.max(depth)) + 12.0
            else:
                # Same horizontal distance the vertex shader divides by.
                ce = float(R[2, 2])
                se = -float(R[1, 2])
                yaw = ce * (rel @ R[1]) + se * (rel @ R[2])
                eye = np.maximum(yaw + dist, 1.0)
                lo = float(np.min(eye))
                hi = float(np.max(eye))
                z0 = max(1.0, lo * 0.96)
                z1 = hi * 1.08 + 24.0
        else:
            z0, z1 = 1.0, 2.0
        if z1 - z0 < 1.0:
            z1 = z0 + 1.0
        self._v2(prog, 'uDepth', z0, z1)

    def _set_light_uniforms(self, prog, frame):
        center, right, up, forward, sx, sy, z0, z1 = frame
        self._v3(prog, 'uShCenter', center)
        self._v3(prog, 'uShRight', right)
        self._v3(prog, 'uShUp', up)
        self._v3(prog, 'uShFwd', forward)
        self._v2(prog, 'uShScale', sx, sy)
        self._v2(prog, 'uShRange', z0, z1)

    def _draw_range(self, name, mode):
        if self.vao is None:
            return
        self.vao.bind()
        if name == 'edge':
            first, nvert = self.edge_range
            if nvert > 0:
                self.gl.glDrawArrays(0x0001, first, nvert)
        else:
            block = self.blocks.get(name)
            if block is not None and len(block) > 0:
                self.gl.glDrawElements(mode, int(len(block)), 0x1405, block)
        self.vao.release()

    def _draw_shadow(self, planes, light):
        if not len(self.pos) or self.shadow is None:
            return None
        frame = self._light_frame(light)
        prog = self.shadow_prog
        gl = self.gl
        self.shadow.bind()
        gl.glViewport(0, 0, _SHADOW, _SHADOW)
        gl.glEnable(0x0B71)
        gl.glDisable(0x0BE2)
        gl.glDisable(0x8037)
        gl.glDisable(0x0B44)
        gl.glDepthMask(True)
        gl.glClearColor(1.0, 1.0, 1.0, 1.0)
        gl.glClear(0x4000 | 0x0100)
        prog.bind()
        self._set_light_uniforms(prog, frame)
        self._clips(prog, planes)
        for name in ('ground', 'opaque', 'ghost'):
            self._draw_range(name, 0x0004)
        prog.release()
        self.shadow.release()
        return frame

    def render(self, faces, w, h, dpr, cam, colors, mode, reflect, filters):
        if not self._ensure():
            return None
        if not self.ctx.makeCurrent(self.surface):
            return None
        try:
            return self._render(faces, w, h, dpr, cam, colors, mode, reflect, filters)
        except Exception:
            self.reason = traceback.format_exc()
            self.failed = True
            return None
        finally:
            try:
                self.ctx.doneCurrent()
            except Exception:
                pass

    def _render(self, faces, w, h, dpr, cam, colors, mode, reflect, filters):
        filters = filters or {}
        pw, ph = _pixel_size(w, h, dpr)
        # The widget's scale is in logical pixels. Stretch it with the bitmap
        # so the framing matches the painter, then the widget scales it back.
        cam_px = dict(cam)
        cam_px['scale'] = float(cam.get('scale', 1.0)) * (pw / float(w))
        cam_px['panx'] = float(cam.get('panx', 0) or 0) * (pw / float(w))
        cam_px['pany'] = float(cam.get('pany', 0) or 0) * (ph / float(h))
        style = filters.get('style') or 'shaded'
        if style not in ('shaded', 'clay', 'lines'):
            style = 'shaded'
        ghost = float(filters.get('ghost') or 0.0)
        hour = filters.get('hour', None)
        light = _LIGHT if hour is None else _sun_from_hour(hour)
        pal_key = tuple(sorted(
            (str(k), str(v)) for k, v in (colors or {}).items()
            if isinstance(v, str)))
        az = round(float(cam.get('az', 0.0)), 2)
        el = round(float(cam.get('el', 0.0)), 2)
        mesh_key = (
            id(faces), len(faces), mode, filters.get('stage') or 'furnished',
            bool(filters.get('framing', True)), bool(filters.get('fixtures', True)),
            bool(filters.get('roof_off')), int(filters.get('story') or 0),
            filters.get('foliage') is not False,
            round(float(cam.get('explode', 0) or 0), 2), style,
            round(ghost, 3), pal_key,
            (az, el) if mode == 'interior' else None,
        )
        if mesh_key != self.mesh_key:
            pack, buckets, line, ground_z, _colors, _style, _pattern, _ghost = self._collect(
                faces, cam, colors, mode, filters)
            self._upload(pack, buckets, line, ground_z)
            self.mesh_key = mesh_key
            self.shadow_key = None
        planes = self._planes(faces, cam, filters, mode)
        clip_key = tuple(
            (round(float(np.asarray(o, float)[0]), 2),
             round(float(np.asarray(o, float)[1]), 2),
             round(float(np.asarray(o, float)[2]), 2),
             round(float(np.asarray(n, float)[0]), 3),
             round(float(np.asarray(n, float)[1]), 3),
             round(float(np.asarray(n, float)[2]), 3))
            for o, n in planes)
        light_key = (round(float(light[0]), 4), round(float(light[1]), 4),
                     round(float(light[2]), 4))
        shadow_key = (mesh_key, light_key, clip_key, style)
        use_shadow = style != 'lines' and len(self.pos) > 0
        frame = None
        if use_shadow:
            self._shadow_target()
            if self.shadow is not None and shadow_key != self.shadow_key:
                frame = self._draw_shadow(planes, light)
                self.shadow_key = shadow_key
                self._shadow_frame = frame
            else:
                frame = getattr(self, '_shadow_frame', None)
        self._color_target(pw, ph)
        target = self.msaa if self.msaa is not None else self.resolve
        gl = self.gl
        target.bind()
        gl.glViewport(0, 0, pw, ph)
        gl.glDisable(0x0B44)
        gl.glEnable(0x0B71)
        gl.glDepthFunc(0x0203)
        gl.glDepthMask(True)
        gl.glDisable(0x0BE2)
        gl.glClearColor(0.08, 0.10, 0.13, 1.0)
        gl.glClear(0x4000 | 0x0100)
        top, bot = _sky_colors(_palette(colors), style, filters.get('sky'))
        self.sky_prog.bind()
        self._v3(self.sky_prog, 'uTop', top)
        self._v3(self.sky_prog, 'uBot', bot)
        self._v2(self.sky_prog, 'uSize', pw, ph)
        gl.glDisable(0x0B71)
        self.sky_vao.bind()
        gl.glDrawArrays(0x0004, 0, 3)
        self.sky_vao.release()
        self.sky_prog.release()
        gl.glEnable(0x0B71)

        prog = self.mesh_prog
        prog.bind()
        sid = _siding_uniforms(colors)
        for name, value in sid.items():
            self._f(prog, name, value)
        self._v3(prog, 'uLight', light)
        self._v3(prog, 'uFill', _FILL)
        self._i(prog, 'uShadow', 0)
        self._f(prog, 'uDoPattern', 1.0 if style == 'shaded' else 0.0)
        self._f(prog, 'uEdge', 0.0)
        self._clips(prog, planes)
        if frame is not None and self.shadow is not None:
            self._set_light_uniforms(prog, frame)
            gl.glActiveTexture(0x84C0)
            gl.glBindTexture(0x0DE1, int(self.shadow.texture()))
            self._f(prog, 'uUseShadow', 1.0)
        else:
            self._f(prog, 'uUseShadow', 0.0)

        ground_block = self.blocks.get('ground')
        show_reflect = (bool(reflect) and style != 'lines' and mode == 'exterior'
                        and ground_block is not None and len(ground_block) > 0)
        gl.glDepthMask(True)
        gl.glDisable(0x0BE2)
        gl.glDisable(0x8037)
        self._set_camera(prog, cam_px, pw, ph, False)
        self._f(prog, 'uForceAlpha', -1.0)
        self._clips(prog, [])
        self._draw_range('ground', 0x0004)
        self._clips(prog, planes)
        if show_reflect:
            # Only where the pad is already in front of the mirrored mesh,
            # so the reflection stays on the ground instead of hanging past it.
            gl.glEnable(0x0BE2)
            gl.glBlendFunc(0x0302, 0x0303)
            gl.glDepthFunc(0x0204)
            gl.glDepthMask(False)
            self._set_camera(prog, cam_px, pw, ph, True)
            self._f(prog, 'uForceAlpha', -1.0)
            self._f(prog, 'uUseShadow', 0.0)
            for name in ('opaque', 'ghost'):
                self._draw_range(name, 0x0004)
            gl.glDepthMask(True)
            gl.glDepthFunc(0x0203)
            gl.glDisable(0x0BE2)
            if frame is not None:
                self._f(prog, 'uUseShadow', 1.0)
            self._set_camera(prog, cam_px, pw, ph, False)
        self._f(prog, 'uForceAlpha', -1.0)
        self._draw_range('opaque', 0x0004)
        ghost_block = self.blocks.get('ghost')
        if ghost_block is not None and len(ghost_block) > 0:
            gl.glEnable(0x0BE2)
            gl.glBlendFunc(0x0302, 0x0303)
            gl.glDepthMask(False)
            alpha = 1.0 - 0.70 * min(1.0, max(0.0, ghost))
            self._f(prog, 'uForceAlpha', alpha)
            self._draw_range('ghost', 0x0004)
            gl.glDepthMask(True)
            gl.glDisable(0x0BE2)
        glass_block = self.blocks.get('glass')
        if glass_block is not None and len(glass_block) > 0:
            gl.glEnable(0x0BE2)
            gl.glBlendFunc(0x0302, 0x0303)
            gl.glDepthMask(False)
            self._f(prog, 'uForceAlpha', -1.0)
            self._f(prog, 'uUseShadow', 0.0)
            self._draw_range('glass', 0x0004)
            gl.glDepthMask(True)
            gl.glDisable(0x0BE2)
        strong = bool(filters.get('edges')) or style == 'lines'
        if self.edge_range[1] > 0 and strong:
            gl.glEnable(0x0BE2)
            gl.glBlendFunc(0x0302, 0x0303)
            gl.glDepthMask(False)
            self._f(prog, 'uEdge', 1.0)
            self._f(prog, 'uEdgeAlpha', 0.85)
            if style == 'lines':
                self._v3(prog, 'uEdgeColor', (0.12, 0.13, 0.15))
            else:
                self._v3(prog, 'uEdgeColor', (0.08, 0.09, 0.11))
            self._draw_range('edge', 0x0001)
            gl.glDepthMask(True)
            gl.glDisable(0x0BE2)
        prog.release()
        gl.glBindTexture(0x0DE1, 0)
        target.release()
        if target is self.msaa:
            QOpenGLFramebufferObject.blitFramebuffer(
                self.resolve, QRect(0, 0, pw, ph),
                self.msaa, QRect(0, 0, pw, ph),
                0x4000, 0x2600)
        image = QImage(self.resolve.toImage())
        return image


_GPU = None


def last_reason():
    if _GPU is None:
        return ''
    return _GPU.reason or ''


def render_image(faces, w, h, dpr, cam, colors,
                 mode='exterior', reflect=False, filters=None):
    """QImage of the depth-buffer view, or None when the painter should draw."""
    global _GPU
    if _offscreen():
        return None
    if not faces or w < 2 or h < 2:
        return None
    if _GPU is None:
        _GPU = _Gpu()
    if _GPU.failed:
        return None
    image = _GPU.render(faces, w, h, dpr, cam, colors, mode, reflect, filters)
    if image is None or image.isNull():
        return None
    return image
