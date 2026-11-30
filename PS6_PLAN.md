# PS6_PLAN — DennCad PySide6 port (sales copy), CQ-13

Owner OK 10:11 AM CT 2026-11-30 (relayed by Wren). Base: master `1f42fcc`.
Branches (one owner per file, no cross-edits): CQ `cq-ps6-core` (F:\ArchCAD-wt-ps6core),
CP `cp-ps6-3d`, QB `qb-ps6-tests`.

## Pin
- Installed PyQt6 6.11.0, `QT_VERSION_STR` = 6.11.0.
- requirements.txt: `PySide6==6.11.0` (same Qt 6.11.0, so the Quick 3D shader-cache
  key does not change); PyQt6 dropped. numpy unchanged. Owner: CQ.
- Venv per worktree: `.venv-ps6` (git-ignored), `pip install PySide6==6.11.0 "numpy>=2.0"`.

## Conventions (all three branches)
- `pyqtSignal`->`Signal`, `pyqtSlot`->`Slot`, `pyqtProperty`->`Property` (from PySide6.QtCore).
- No `sip` (use `shiboken6.isValid` / `.delete()` only where sip was used).
- `exec()` only (no `exec_`). Keep fully qualified enums (`Qt.AlignmentFlag.AlignLeft`).
- `QAction`, `QShortcut`, `QUndoCommand`, `QUndoStack` come from `PySide6.QtGui`.
- `qt_compat.py` only if truly needed (CQ owns it; tell CQ before adding anything).

## File ownership (every tracked file that names PyQt6 / pyqt* / sip; refs count)

### CQ — cq-ps6-core (non-3D, non-test)
| refs | file |
|---|---|
| 4 | main.py |
| 29 | mainwindow.py |
| 12 | canvas.py |
| 3 | items.py |
| 2 | auto_draw.py |
| 4 | fixture_panel.py |
| 3 | fixtures.py |
| 2 | fixtures_render.py |
| 3 | rulers.py |
| 2 | settings_dialog.py |
| 5 | store_license.py |
| 1 | _garage_build.py (helper script) |
| 1 | requirements.txt |
| new | qt_compat.py (only if needed) |

### CP — cp-ps6-3d (3D, QML, GPU backends, shader cache)
| refs | file |
|---|---|
| 36 | viewer3d_quick.py (+ viewer3d_quick.qml, no PyQt6 text but CP-owned) |
| 17 | viewer3d.py |
| 3 | viewer3d_gl.py |
| 3 | edit3d.py |
| 7 | d3d_shader_cache.py |

### QB — qb-ps6-tests (tests, harness, packaging lists)
| refs | file |
|---|---|
| 1 | conftest.py (comment mentions sip) |
| 37 | smoke_test.py |
| 1 | tests/_offscreen.py |
| 3 | test_cq_3d3.py |
| 13 | test_cq_3d4.py |
| 6 | test_edit3d.py |
| 1 | test_qb_port1_takeoff.py |
| 2 | tests/test_3d1_quick_scene.py |
| 1 | tests/test_3d2_quick.py |
| 1 | tests/test_code_checks_irc.py |
| 2 | tests/test_cp_3d_roof_hw.py |
| 4 | tests/test_cq_r10_declutter.py |
| 2 | tests/test_cq_r11_hooks.py |
| 2 | tests/test_cq_r13.py |
| 2 | tests/test_cq_r15.py |
| 2 | tests/test_cq_r3_followups.py |
| 1 | tests/test_cq_r4.py |
| 1 | tests/test_cq_r6.py |
| 1 | tests/test_cq_r8.py |
| 1 | tests/test_cq_r9.py |
| 3 | tests/test_cq_r9_cased.py |
| 1 | tests/test_fail10_file_new.py |
| 1 | tests/test_fail2_post.py |
| 1 | tests/test_fail3_joist.py |
| 1 | tests/test_fail4_dimension.py |
| 2 | tests/test_fail5_results_scroll.py |
| 2 | tests/test_fail9_open_dialog.py |
| 2 | tests/test_port1_door_styles.py |
| 3 | tests/test_port1_followups.py |
| 1 | tests/test_port1_hosted_openings.py |
| 3 | tests/test_port1_undo_regress.py |
| 1 | tests/test_port1_wall_finish.py |
| 3 | tests/test_port1b_polish.py |
| 5 | packaging/build_msi.ps1 (list-only; line 114 pip pin "PyQt6==6.11.0", 174 import check) |
| 2 | packaging/build_msix.ps1 (list-only; 125-126 icon snippet imports PyQt6) |

Notes
- No PyInstaller .spec is tracked in the repo (packaging is embeddable CPython + pip in build_msi.ps1). QB: confirm.
- The packaging pip pin (build_msi.ps1:114) and import checks (174; msix 125-126) are code, not
  list entries; owner must OK editing them beyond "list-only". No packaging runs in any case.
- Other tests that only import app modules need no edit.
- Merge order proposal: CQ core first (app launches with 3D fallback), then CP 3D, then QB tests.

## CQ status (cq-ps6-core)
- Core ported (799ec43); qt_compat.py shim (7085686): PySide6 6.11.0/6.11.3 drop scene ownership when
  QGraphicsItem.parentItem()/parentWidget() is called on a top-level item (plan items deleted on GC).
  qt_compat is imported by items.py, canvas.py, main.py. CP/QB: do not call the raw methods before
  items is imported; any module may `import qt_compat`.
- QB: qt_compat.py is in the MSI/MSIX allow-lists (done in qb-ps6-tests c132769).
- QB: PySide6 test differences (rulers render targetOffset, QImage.bits() memoryview, smoke
  teardown) are handled in qb-ps6-tests 69a8b15.
- CP: d3d_shader_cache is ported (cp-ps6-3d 8c10592), so main.py/MainWindow now really run
  isolate_qt_caches and assert_cache_location_isolated (the try/except guards stay as a safety
  net), and the 3D View (Quick + Classic) works under PySide6.
- cq-ps6-int: test harnesses (conftest.py, smoke_test.py) call tests/_iso_settings.install(), which
  sends QSettings (org/app form included) to an INI under the redirected APPDATA instead of
  HKCU\\Software\\DennTech. The real app is unchanged.
