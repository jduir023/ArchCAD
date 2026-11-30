# RENDERER_PLAN: DennGL, a license-free photoreal 3D renderer (CQ-14)

Branch `cq-rend-plan` (worktree `F:\ArchCAD-wt-rend`) off master `f310803` (PySide6 6.11.0).
Owner approval: 1:06 PM CT, 2026-11-30. Owner target (1:08 PM CT): a **10/10 photoreal look**
(not 8.4), with grass made of real blades. fps >= 55 on both machines' GPUs still holds, so the
look ships in quality tiers. This is a plan only. No code, no new deps installed.

Inputs:
- Code Prince's research Page "DennCad 3D Editing and 10/10 View" and his vault report
  `ai-vault/Code-Prince/projects/denncad-3d-editing-research/report-20261130.md`.
  There's no shader prototype yet.
- The current code at f310803: `viewer3d_quick.py`/`.qml` (2,923 + 356 lines),
  `viewer3d.py` (`build_model` at :4420, `Viewer3DWidget` at :5835, `Viewer3DDialog._make_view` at :6887),
  `viewer3d_gl.py` Classic (1,265 lines; QOpenGL* via PySide6, VoidPtr offsets fixed in cp-ps6-3d),
  `edit3d.py` (`Drag3DController`, `plan_point_on_z`), and `d3d_shader_cache.py`.
- Gate harness to reuse: `cp_ps6_checks/live_ps6.py` (picks 253, fps, drag/undo, gl, fallback),
  now on master.

---

## 1. Approach

**Recommended: `DennGLWidget(QOpenGLWidget)` with moderngl (MIT) on a GL 3.3 core profile,
using 4.x features (compute, ARB_bindless off) only behind capability checks.**

- `QOpenGLWidget` (QtOpenGLWidgets, LGPLv3, in PySide6-Essentials) owns the context and the
  window surface. moderngl attaches with `moderngl.create_context()` inside `initializeGL` and
  `ctx.detect_framebuffer(self.defaultFramebufferObject())` in `paintGL`. It draws straight into the
  widget, so Classic's per-frame `toImage()` readback goes away.
- GLSL is compiled at runtime by the driver. There's no `qsb` (a GPLv3 tool) and no QRhi shader
  baking. A GL program-binary cache (`glGetProgramBinary`) is optional. It lives under
  `DENNCAD_SHADER_CACHE_DIR` / the isolated CacheLocation, and the same
  `assert_cache_location_isolated()` rule applies.
- **QRhi / QRhiWidget is rejected for now.** The library is LGPLv3, but shaders must be baked to
  .qsb by Qt Shader Tools' `qsb` (GPLv3). PySide6 has no `QShaderBaker` binding, and QRhi has no
  compatibility promise across minors. We can revisit this only if Qt ships an LGPL runtime baker binding.
- **Zero-new-dependency fallback:** PySide6's own `QOpenGLFunctions_4_1_Core` / `QOpenGLExtraFunctions`,
  which is what `viewer3d_gl.py` already uses. The renderer core hides the GL layer behind `gpu.py`,
  so a moderngl problem (wheel, driver, packaging) can fall back to the PySide6 GL calls without
  touching shading code. This costs more boilerplate, but the license exposure is the same (LGPL Qt).
- **Plan B (not in this project):** wgpu-py (BSD-2) for native D3D12/Vulkan, if Windows GL drivers
  prove too weak on the second machine. Shaders would need a WGSL port.

### Vulkan / D3D11 question
- moderngl is desktop OpenGL only. ANGLE (GLES-over-D3D11) is **not used**:
  - PySide6's ANGLE path is a GLES 3.0 context, and moderngl targets desktop GL core.
  - Qt 6 dropped dynamic ANGLE on Windows.
- So DennGL runs on the GPU's native OpenGL ICD (NVIDIA/AMD/Intel all ship GL 4.6 on Windows).
- Today's "Vk vs D3D11" gates become:
  - **GL-hw:** DennGL on the hardware GL driver, on each machine.
  - **GL-tierLow:** forced Low tier on the same GPU (stands in for weak / RDP / iGPU drivers).
  - **Classic fallback:** forced GL init failure, then Classic `Viewer3DWidget` (painter or Classic GL).
- Quick 3D's Vk/D3D11 gates stay until Quick is deleted (Phase 6). The `d3d_shader_cache.py`
  pipeline cache is Quick-only and is retired with it.

### Classic fallback (kept)
`Viewer3DDialog._make_view` order becomes: DennGL, then (if `quick_available()` and the
`view/renderer_3d=quick` setting, until Phase 6) Quick, then Classic `Viewer3DWidget`. The
`failed(str)` -> `_quick_failed` swap pattern is reused as `_view_failed` for any GPU renderer.
`renderer_kind` values: `'denngl' | 'quick' | 'classic'`. The setting key stays `view/renderer_3d`,
with new value `denngl`. During Phases 1-5 the default stays `quick` until Wren passes Phase 4 gates.

---

## 2. Dependencies and licenses (closed-source sale)

Verified against PyPI JSON and the upstream LICENSE files at 1:10 PM CT, 2026-11-30. Not legal advice.

| Component | Version / pin | License | Closed-source sale | Notes |
|---|---|---|---|---|
| PySide6-Essentials + shiboken6 | 6.11.0 (current pin) | LGPL-3.0-only OR GPL-2/3 | **Yes, under LGPLv3** | QtCore/Gui/Widgets/OpenGL/OpenGLWidgets are all in Essentials. Dynamic linking only; notices, source offer and the EULA carve-out per CP's LGPL table (Phase 6 packaging work, owner call). |
| Qt OpenGL / OpenGL Widgets modules | 6.11 | LGPLv3 / GPLv2 / commercial | Yes | `QOpenGLWidget`, `QOpenGLContext`. |
| **moderngl** | 5.13.0 (cp314-cp314-win_amd64 wheel exists) | **MIT** (c) 2017-2026 Szabolcs Dombi, Einar Forselv | **Yes** | Needs the MIT notice. Requires `glcontext>=3.0`. |
| **glcontext** | 3.2.0 (cp314 win_amd64 wheel exists) | **MIT** (c) ModernGL contributors | **Yes** | Pulled in by moderngl. We use the Qt-made context (`create_context()` with no standalone). |
| numpy | 2.5.5 (already shipped) | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0; bundled OpenBLAS BSD; GCC runtime GPL-3+ **with Runtime Library Exception** | Yes | Already a dependency; add the notice. |
| PyOpenGL (optional, not planned) | 3.1.10 | BSD-style | Yes | Only if a raw GL call is missing from moderngl. Default: not added. |
| pyrr | 0.10.3 | BSD (pulls `multipledispatch`, BSD) | Yes | **Not added**: numpy covers the matrix math (`camera_params`, `_camera_matrix` already exist). |
| wgpu-py (plan B only) | 0.33.0 | BSD-2-Clause (+ cffi MIT, rendercanvas BSD) | Yes | Not added in this project. |
| CC0 textures: ambientCG, Poly Haven (PBR sets + HDRIs) | n/a | **CC0 1.0** | Yes | Shipped as files under `assets/pbr/`, `assets/hdri/`. Each asset is recorded in `assets/ASSETS.md` (source URL, ID, CC0). No attribution is needed, but we keep provenance. |
| **Qt Quick 3D, Quick Timeline, Shader Tools `qsb`** | (current Quick view) | **GPLv3 / commercial** | **No** | These are removed. Phase 6: delete `viewer3d_quick*`, then QB drops them from the allow-lists (list-only edits; any build run needs owner approval). |

Total new runtime deps: **moderngl + glcontext (both MIT)**. Everything else is already shipped,
or is data under CC0. Rule: the new deps go into a worktree venv (`.venv-rend`, ignored) only, never
the owner's global Python. `requirements.txt` gets `moderngl==5.13.0` and `glcontext==3.2.0` on
the integration branch, after Wren passes Phase 1.

---

## 3. Stable interface (freeze first, then 3 bots in parallel)

CQ lands the **contract commit** (Phase 0) before anyone writes renderer code. After that, each bot
only edits its own files. Changing the contract needs a CQ-reviewed PR touching `render_api.py`
and `scene3d.py` only, plus a contract-test update.

### 3.1 Scene / mesh data contract: `scene3d.py` (CQ owns; moved, not rewritten)
Move the pure-NumPy pieces out of `viewer3d_quick.py` unchanged, and re-export them from
`viewer3d_quick` so Quick keeps working:
- `STRIDE_F = 14`. Per-vertex float32: position 3, normal 3, uv 2 (inches / tile), tangent 3, binormal 3.
  ~~Model space: inches, Z up; DennGL renders in model space Z-up directly.~~ **Superseded, see Errata E1.**
- `MeshSpec(uid, part, material, verts[n,14] f32, index u32, bmin, bmax, faces, names, pick_only)`
- `Scene(meshes, materials{key: MaterialSpec}, center, radius, faces_in, faces_drawn, ground)`
- `MaterialSpec(key, base, roughness, metalness, opacity, albedo, normal, normal_strength, tile,
  blend, specular, clearcoat, roughness_map, transmission, ior, thickness, emissive)`. New
  **optional** fields are appended with defaults only: `ao_map`, `height_map`, `pbr_set` (CC0 set id),
  `grass` (bool). Old callers stay valid.
- `MaterialResolver`, `texture_maps`, `normal_from_height`, `texture_rgba`, `ground_fade_rgba`,
  `sky_rgba`, `build_scene(faces, cam, mode, filters, colors, ...)`, `visible_faces`, `cpu_pick`,
  `camera_params`, `sun_params`.
- Input stays `viewer3d.build_model(..., rich=True)` face dicts (carrying `_uid3d`, part, finish tags).
  `build_model` is **not** changed by the renderer work, so takeoffs, faces 51/51 and Classic stay
  byte-identical.
- New, renderer-neutral, CP-owned data (CP fills in later): `scene3d.ScatterSpec` for grass, e.g.
  `ScatterSpec(kind='grass', ground_poly, exclude_polys, density_per_ft2, seed)`. The scene builder
  emits it from the site extras. CQ adds an empty `Scene.scatter: list = []` field in the contract commit.

### 3.2 Renderer API: `render_api.py` (CQ owns): `class Renderer3D(Protocol)`
These match exactly what mainwindow, viewer3d's dialog, edit3d and the harness use from
`QuickViewer3DWidget` / `Viewer3DWidget` today (grepped at f310803):

| Group | Members (signature unchanged from today) | Used by |
|---|---|---|
| Model | `set_model(faces, reset=True, items=None)`, `set_story_items(items)`, `begin_model_swap()`, `recycle()`, `release()` | dialog, mainwindow `_apply_3d_drawing`, live_ps6 |
| Look / stage | `set_stage(stage)`, `set_mode`, `set_style`, `set_colors`, `set_siding`, `set_wall_color`, `set_shutter_style`, `set_shutter_color`, `set_deck`, `set_roof_style`, `set_preset_name`, `set_foundation_name`, `set_sky`, `set_hour`, `set_edges`, `set_ghost`, `set_story`, `set_section`, `set_cutaway`, `set_framing`, `set_fixtures`, `set_explode`, `set_roof_off`, `set_reflection`, `set_perspective`, **new** `set_quality(tier)` | dialog menu |
| Camera | `_cam` dict (az, el, center, dist, fov, ortho, pan) **stays the camera of record**; `set_view(az, el)`, `set_elevation(name)`, `reset_view()`, `framing()`, `remember_scene()`, `restore_scene(i)`, `set_walk(on)` | dialog, edit3d `plan_point_on_z`, harness |
| Pick / ray | `pick_at(x, y, emit=True) -> {hit, uid, part, material, pos, plane?}`, `select_at(x, y)`, **new** `ray_at(x, y) -> (origin, dir)` in model inches; signal `picked(dict)` | edit3d, mainwindow `_3d_item_for_pick`, live_ps6 picks |
| Edit hook | `bind_edit_host(host)`, `_edit_host`; mouse events go to `Drag3DController` first | mainwindow, edit3d |
| Image | `save_png(path, supersample=2)`, `grab()`, **new** `render_image(w, h) -> QImage` (offscreen FBO, same frame) | Save Image, tests, Wren screenshots |
| Readiness / perf | `is_ready()`, `warm_done()`, `frame_count()`, `_request_frame()`, `_scene` (a `scene3d.Scene`), `_uploaded_n`, **new** `stats() -> {fps, frame_ms, pass_ms{...}, tris, draws, tier}` (GL timer queries) | mainwindow warm-up, live_ps6 fps |
| Failure | signal `failed(str)` (GPU or context init failure, `sceneGraphError` equivalent), `menu_requested(QPoint)` | dialog fallback |

- `edit3d.plan_point_on_z` already falls back to `view` when `_quick` is absent, and uses
  `camera_params(view._cam, w, h)`. DennGL must use **the same `camera_params` projection**, so
  picks, rays and the drawing agree to the pixel (that's the 253-pick contract).
- `contract_test` (QB): `tests/test_render_api_contract.py` checks that `QuickViewer3DWidget`,
  `Viewer3DWidget` (subset) and `DennGLWidget` all expose the Protocol members.

### 3.3 Internal seams inside DennGL (so CP and CQ don't collide)
- `gpu.py` (CQ): context, buffers, textures, FBO pool, program cache, timer queries.
- `denngl_scene.py` (CQ): `Scene` to GPU (VBO/IBO per material bucket, instancing tables, AABB arrays).
- `denngl_passes/` (CP): one module per pass. Each is a class with `setup(gpu)`, `resize(w, h)`,
  `run(frame)`, `budget_ms`.
- `Frame` dataclass (CQ, in `render_api.py`): camera matrices, sun, tier, visible lists, and target FBOs.
  It is the only thing passes read.
- The `DennGLWidget.paintGL` pass order is a list in `denngl_passes/__init__.py` (CP), so CP can
  add or reorder passes without editing CQ's widget.

---

## 4. 10/10 photoreal checklist (owner, 1:08 PM CT): CP owns the look

| # | Feature | Implementation | High tier | Low tier |
|---|---|---|---|---|
| 1 | PBR with real textures | GGX metal-roughness, split-sum IBL. CC0 ambientCG / Poly Haven sets (albedo, normal, roughness, AO, height) at 1-2K, stored as KTX2/PNG array textures, mipmapped, 8-16x aniso, UV jitter / stochastic tiling against visible repeats. Procedural `texture_maps` stays as fallback. | 2K sets | 1K sets, no height |
| 2 | Detailed siding / roofing / brick normal maps | Per-finish sets (lap / board-and-batten / vinyl, architectural shingle / metal standing seam, brick running bond, stone, lumber). Parallax occlusion on brick/stone at High. | POM | normal only |
| 3 | Cascaded soft shadows | 3-4 cascade CSM, texel-snapped, PCF 5x5 or PCSS-lite, normal-offset bias, per-cascade caster cull | 4 x 2048 PCSS | 2 x 2048 PCF |
| 4 | SSAO | GTAO or HBAO at half res, bilateral blur, <= 2 ms | GTAO | SSAO 8 samples |
| 5 | HDR sky / IBL | Poly Haven CC0 HDRIs (clear / overcast / dusk) plus an analytic sky (Hosek-Wilkie or Preetham) tied to `set_hour`. Prefiltered specular cube + irradiance SH, baked on load and cached on disk (isolated). | HDRI + analytic sun | SH ambient only |
| 6 | ACES tone map | RGBA16F HDR target, ACES fitted (Narkowicz/Hill), auto exposure (luminance histogram), one sRGB encode | + bloom (small) | ACES only |
| 7 | Glass reflections | Screen-space reflections on glass/water/metal at High; box-projected reflection probes (one per building) as fallback; Fresnel, thin-glass transmission, sorted alpha | SSR + probe | probe only |
| 8 | Anti-aliasing | 4x MSAA scene + TAA resolve (jittered projection, neighbourhood clamp) at High; FXAA at Low; alpha-to-coverage for rails and grass tips | TAA (+MSAA on CAD edges) | FXAA |
| 9 | **Grass: real blades** | **GPU-instanced blade geometry.** One 7-vertex curved blade strip. Per-instance data (pos, yaw, height, width, bend, tint) is generated in NumPy from `ScatterSpec`: ground polygon minus footprints, drives, decks; Poisson-disk per chunk; deterministic seed. **Wind sway** in the vertex shader (time + gust noise, more bend at the tip). **LOD / density falloff by distance**: 10 ft chunks, CPU frustum + distance cull per chunk, instance count scales with distance (100% under 30 ft, 25% at 60 ft, then a textured grass-card ring, then the ground texture beyond). **Self-shadow / AO tint**: blade-root darkening by height, a CSM lookup, and a clumping AO term. Normals bent toward the sky for soft translucency. Optional GL 4.3 compute pass for GPU culling/LOD where available; the vertex-instancing path is the GL 3.3 baseline. | ~250-400k blades visible | ~40k blades + cards |
| 10 | CAD readability kept | Crease edges (>20 degrees) as a line pass plus a depth/normal silhouette; hidden-line, section box, explode, ortho, clay all intact; classic faces 51/51 | on | on |

**Quality tiers** (`set_quality('ultra'|'high'|'medium'|'low'|'auto')`, setting `view/denngl_tier`):
- `auto` starts at High.
- It measures 120 frames with GPU timer queries.
- It steps down while p50 frame time is over 16.7 ms, or p1 is over 22 ms, and steps up after 10 s of headroom.
- Tier changes are logged and shown in the HUD.
- The fps gate (>= 55) is measured at **the tier `auto` settles on**. Wren also records the High-tier fps for each machine.
- Each pass has a `budget_ms`. At 1080p on Alpha-Omega: shadows 2.0, opaque 4.0, grass 2.5, SSAO 2.0,
  SSR 1.5, TAA + tone map 1.0, edges 0.8.

---

## 5. Phases

| Phase | Work | Exit gates (Wren) |
|---|---|---|
| **0. Contract** (CQ, ~1-2 days) | `scene3d.py` move + re-exports, `render_api.py` (Protocol, `Frame`), empty `denngl_passes/__init__.py`, contract test skeleton, `.venv-rend` recipe, `view/renderer_3d=denngl` option hidden behind `DENNCAD_RENDERER=denngl` | pytest 995+ / smoke 314 x3 unchanged; takeoffs on 4 files byte-identical to f310803; Quick + Classic gates unchanged (picks 253 Vk/D3D11, fps >= 55) |
| **1. DennGL core** (CQ + QB; CP starts the PBR pass in parallel) | `DennGLWidget` (QOpenGLWidget + moderngl), scene upload (buckets, instancing tables, AABBs), camera parity via `camera_params`, flat-lit + Lambert pass, Save Image / `render_image`, `failed` + Classic fallback, readiness signals; QB: `pick_at`/`ray_at` on `cpu_pick`, harness `--renderer denngl` | picks 253/253 on DennGL (house 64, garage 64, finishes 61, polebarn 64); fps >= 55 at 5x stress (flat shading); forced-fail -> Classic; classic faces 51/51; registry and qsbc unchanged |
| **2. Look I** (CP) | PBR + CC0 texture arrays, HDR target + ACES, HDRI/analytic sky IBL, CSM soft shadows, MSAA/FXAA, edges | Golden images (SSIM >= 0.98 against the approved set) for 6 views x 3 scenes; fps >= 55 at auto tier on both machines; no shadow acne / shimmer on a 360-degree orbit capture |
| **3. Edit parity** (QB) | `Drag3DController` on DennGL (wall move, opening slide, Esc, one undo step), live preview at <= 1 frame latency, `plan_point_on_z` parity test against Quick | drag + undo garage on GL-hw and GL-tierLow (exact hashes as today); edit round-trip 5/5; Estimate unchanged by a no-op drag |
| **4. Look II** (CP) | SSAO/GTAO, SSR + reflection probes, TAA, POM, detailed siding/roof/brick sets, **grass blades** with wind, LOD and AO tint, auto exposure, bloom, tiers + `auto` | Owner rubric 10/10 review; golden-image set re-approved; fps >= 55 at auto tier on both machines (Wren records the High-tier fps); grass: no popping at LOD rings in the orbit capture, grass pass <= 2.5 ms High; 12-open soak on both (no growth > 10%) |
| **5. Default switch** (CQ) | `view/renderer_3d` default `denngl`, Quick kept as an opt-in for one release | All gates of 1-4 on the integration build; Wren full click-through PASS |
| **6. Remove Quick** (CQ + QB) | Delete `viewer3d_quick*`, QML, Quick pipeline cache code in `d3d_shader_cache.py`; QB list-only removal of Qt Quick 3D / Timeline / ShaderTools from the allow-lists; licence gate test (no GPL-only files) | Licence gate passes; all suites; no Quick imports (`git grep`); packaging build itself only after owner approval |

---

## 6. Three-way split and file ownership

| Owner | Owns (create / edit) | Must not touch |
|---|---|---|
| **CQ: core + upload + hookup** | `render_api.py`, `scene3d.py` (contract), `viewer3d_denngl.py` (`DennGLWidget`: context, paintGL loop, camera, input routing, signals, readiness, Save Image), `gpu.py`, `denngl_scene.py` (VBO/IBO/instancing/AABB), `viewer3d.py` `Viewer3DDialog._make_view` / `_view_failed` / menu entries, `mainwindow.py` renderer setting + warm-up hooks, `requirements.txt`, `PS6_PLAN`/`RENDERER_PLAN.md` | pass internals, shaders, assets, tests (except the contract test skeleton), packaging |
| **CP: shading, lighting, shadows, look, grass** | `denngl_passes/*` (pbr, shadow_csm, ssao, sky_ibl, tonemap, ssr_probes, taa_fxaa, edges, **grass**), `shaders/*.glsl`, `assets/pbr/**`, `assets/hdri/**`, `assets/ASSETS.md`, `scene3d.ScatterSpec` filling + the material-key -> PBR-set map (a new `pbr_materials.py`), tier tables, golden-image capture tool (`cp_ps6_checks/golden.py`) | `render_api.py` / `scene3d.py` dataclass fields (request via CQ), widget, dialog, mainwindow, tests dir |
| **QB: picking/edit parity, tests, harness, perf gates, packaging lists** | `pick3d.py` (if `cpu_pick` is split out), `edit3d.py` DennGL adaptations (with CQ review, since edit3d is shared), `tests/test_denngl_*.py`, `tests/test_render_api_contract.py`, `conftest.py`, `smoke_test.py` sections, `cp_ps6_checks/live_ps6.py --renderer denngl` (with CP's consent; CP authored it), perf/soak/fps scripts, `packaging/*.ps1` allow-list lines **list-only** (moderngl, glcontext, `assets/`, Quick removal), licence gate test | renderer core, passes, shaders, `build_model`, running any packaging build |

Rules for all three:
- One branch per bot off the contract commit: `cq-rend-core`, `cp-rend-look`, `qb-rend-parity`.
- CQ integrates on `cq-rend-int`, in the order core, then look, then parity, like cq-ps6-int.
- No edits outside your column without a note in `RENDERER_PLAN.md` "Requests".
- Every run follows the isolation rules:
  - USERPROFILE / HOME / LOCALAPPDATA / APPDATA / TEMP / TMP redirected.
  - CacheLocation asserted outside `%LOCALAPPDATA%\DennTech\DennCad` before any window.
  - QSettings to INI (`tests/_iso_settings.install()` or `_iso.isolate`).
  - Registry snapshot before and after, identical.
  - Official qsbc unchanged (2,244,668 B, SHA 79748276...).
  - Never PID 35932, never `E:\Joes_Denncad`, no packaging runs, no push to master (CQ merges only after a Wren PASS, owner rule t583u).
  - New deps only in a worktree `.venv-rend`.

---

## 7. Wren gates per phase (mirrors today's)

| Gate | Today (Quick) | DennGL equivalent |
|---|---|---|
| Picks | 253/253 Vk + D3D11 | 253/253 on GL-hw (each machine) and GL-tierLow; `ray_at` vs `plan_point_on_z` agreement < 0.5 px |
| fps | 5x house stress, median of 3 x `fps_qtimer`, >= 55 | Same harness and scene, >= 55 at the `auto` tier on **both machines**, plus the High-tier figure and per-pass ms from `stats()` |
| Drag + undo | garage wall + door, one undo step, restored | Same, on GL-hw and GL-tierLow; exact drag hashes |
| Soak | 12-open, 2 rounds x 6 scenes | Same, on both machines; private-memory growth reported; faulthandler empty; clean exit (no `os._exit` AV) |
| Faces | classic faces 51/51 vs baseline | Unchanged (`build_model` untouched) |
| Takeoffs | 4 files list/CSV/save hash identical to master | Same 4 files identical to f310803 (Garage 91b37670 / 6e914a77, wren-test-house 28e73791 / 21ceee9f, finishes 9a649447 / 50923db3, sample-house 823eb2b9 / 50056ee0) |
| Fallback | vkfail / d3dfail -> Classic; novulkan -> D3D11 | GL init fail / forced `failed` -> Classic; `DENNCAD_RENDERER=classic` honoured |
| Look (new) | n/a | Golden images SSIM >= 0.98; owner rubric 10/10 at Phase 4; grass LOD no-pop capture |
| Isolation | env + CacheLocation assert, qsbc | Same + QSettings INI + registry before/after identical + program-binary cache only under scratch |
| Suites | pytest 995 fwd/rev, smoke 314 x3 rc 0 | Same counts (+ new tests), PyQt6 never in sys.modules |

---

## 8. Risks and open questions
1. **Second machine's GPU is unknown** (OMEGA-MINI was offline at plan time). Its GL driver version
   and fps decide the default tier. Wren should capture `GL_RENDERER/VERSION` there first, in Phase 1.
2. **GL drivers on Windows** (Intel iGPU, RDP sessions get GDI GL 1.1): detect them, `failed()`, then Classic.
3. **Photoreal at 55 fps on 5x stress:**
   - Instancing and chunk culling come first.
   - The grass budget is fixed.
   - TAA reuse keeps SSAO/SSR at half res.
   - Tiers are mandatory.
4. **moderngl + QOpenGLWidget context sharing.** Contexts must be current only inside
   `initializeGL` / `paintGL` / `resizeGL`, or after `makeCurrent()`. Teardown must release GL objects
   before the widget dies, following the ordered close (3D dialog first, processEvents, gc), never `os._exit`.
5. **Asset size:** CC0 2K PBR sets plus 3 HDRIs add roughly 60-120 MB, less with KTX2/BasisU.
   The owner decides the budget. 1K sets are the fallback.
6. **Licence obligations for PySide6 (LGPL)** remain a packaging task: notices, source offer, EULA
   carve-out. That's owner and packaging work, not part of this renderer project.

## Errata (QB review, 1:23 PM CT, 2026-11-30; applied in Phase 0)
- **E1 Frame.** `scene3d.camera_params()` and `MeshSpec.verts` keep today's Quick (QML) frame,
  **Y up**, unchanged (model (x, y, z) -> (x, z, -y) via `to_quick`, inches). DennGL renders in that
  same frame, so picks stay 253/253. Every "Z-up" statement about DennGL/scene data above is
  superseded. `ray_at` returns (origin, direction) in the same frame. `edit3d.from_quick` maps back.
- **E2 cpu_pick** moved into `scene3d.py` unchanged; `viewer3d_quick` re-imports it.
- **E3 edit3d.plan_point_on_z** imports `camera_params` from `scene3d` (falls back to
  `viewer3d_quick`) and prefers `view.ray_at` when present; behaviour identical otherwise.
- **E4 render_api** exports `GPU_MEMBERS`, `CLASSIC_MEMBERS`, `NEW_MEMBERS`, `DENNGL_MEMBERS` and
  `missing_members(cls, tier)`. New members (`ray_at`, `set_quality`, `render_image`, `stats`) and
  the look/stage setters are required of DennGL only; Quick is exempt until it is removed.
- **E5** numpy follows the packaging pin **2.4.4** (not 2.5.5). The soak gate is **Wren's 7 rounds x 6
  scenes**, not 2x6. `_cam` keys follow the fixture: az, el, center, **scale**, dist, **panx, pany**,
  explode, **proj** ('persp'/'ortho'), fov (no `ortho`/`pan` keys).

## Requests
(none yet)
