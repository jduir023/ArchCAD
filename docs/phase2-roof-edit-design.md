# Phase 2 design: editing roof pitch and overhang from 3D

Status: slice 1 built and verified in the launched app: write-back core, roof pick, right-click "Roof properties..." dialog. Drag handles are not built.
Branch `cq-3d-phase1c`. Drawing and takeoff formulas are unchanged.

## What a roof is in this app
There are no roof items on the 2D drawing. Pitch and eave overhang are Roof-page estimator settings:

| Setting | Widget (mainwindow.py) | Saved in the .acad as | Read by |
|---|---|---|---|
| Pitch | `_est_pitch`, a combo of 3/12, 4/12, 5/12, 6/12, 8/12, 12/12 | `roof_pitch` (int) | estimator, and the 3D model via the `pitch` argument of `build_model` |
| Eave overhang | `_est_rafter_overhang`, a spin box of 12 to 96 in, plus the preset combo `_est_overhang_preset` | `rafter_overhang_ft` via `put_rafter_overhang` / `rafter_overhang_from_acad` | estimator, and 3D as `eave_in` |

Drawn roof outlines (elevation roofs, hip rects) may carry their own `pitch` and `overhang_in`. Those are items, so they already follow the normal item edit and are out of scope for slice 1.

## Write-back rule
A 3D roof edit must change exactly what the Roof page changes, so the estimate follows the drawing as it already does and no formula changes.

1. The 3D side only asks: `MainWindow._est_set_roof_edit(pitch=<rise/12>, overhang_in=<in>)`.
2. That method sets `_est_pitch` and `_est_rafter_overhang`. The widget handlers already used by the Roof page fire. They resync the overhang preset, call `_est_on_drawing_changed`, and rebuild 3D through `_sync_open_3d`. No new refresh path.
3. It pushes ONE `_PropCmd('Edit roof', apply, revert)` on the canvas undo stack, so a pitch plus overhang change is one undo step. The apply runs before the push. `_PropCmd` skips its first redo, the same pattern as the wainscot edit.
4. Guards: a pitch not in the combo is refused, which returns False and leaves no undo step. Overhang is clamped to the spin box limits. A no-op change returns False and leaves no step.
5. Undo and redo call the same setter, so the Roof page, the saved file and 3D stay in step.

## The 3D side (built)
- Pick: roof meshes already carry `part` = `roof` (or `ridge`), so `ROOF_PICK_PARTS` in viewer3d.py is enough; no new pick proxy. With Edit in 3D ON a click on the roof sets `_3d_roof_selected` and shows the Roof pitch and overhang in the status bar. With it OFF nothing changes.
- Gate: only when Edit in 3D is ON (`_edit3d_on`), and Quick or DennGL only (Classic stays view-only).
- UI: right-click on a roof face shows "Roof properties..." with a pitch combo (the same six values) and an overhang spin box. OK calls `_est_set_roof_edit` once.
- Pole barns: the Roof page hides the pitch and overhang rows for them (`_est_pitch_row` is hidden), so the menu item is not offered.
- Drag handles (pitch by dragging the ridge, overhang by dragging the eave) would call the same method on release, never on every mouse move, so a drag is one undo step.

## Tests
`tests/test_cq_3d_phase1c.py::test_roof_edit_writes_roof_page_with_one_undo_step` covers one undo step, redo, no-op, invalid pitch and clamping, on stand-in widgets. Still to add once the pick exists: a pick on a roof face with Edit off gives no menu item, and with Edit on writes back and rebuilds 3D.
