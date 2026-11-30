"""
auto_draw.py — AutoDrawEngine
Reads a CodeReport and draws missing structural elements onto the CADCanvas.

All auto-drawn items are wrapped in a single QUndoCommand so that one
Ctrl+Z removes them all.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QUndoCommand

if TYPE_CHECKING:
    from canvas import CADCanvas
    from estimator import CodeReport, EstimatorSettings


# ── Minimal undo command for a batch of new items ─────────────────────────────

class _AutoDrawCmd(QUndoCommand):
    """One undo step for the lines plus the bay flags that clear the code check.

    The lines are already in the scene when this is pushed, and the joist
    flags are already updated. The first redo is a no-op, matching _AddCmd.
    """

    def __init__(self, scene, items: list, states: list):
        super().__init__('Auto-Draw Missing Elements')
        self._scene = scene
        self._items = list(items)
        self._states = list(states)
        self._first = True

    def undo(self):
        for item in self._items:
            self._scene.removeItem(item)
        for jf, old_rows, _new_rows, old_beam, _new_beam in self._states:
            jf.blocking_rows = old_rows
            jf.beam_size = old_beam

    def redo(self):
        if self._first:
            self._first = False
            return
        for item in self._items:
            self._scene.addItem(item)
        for jf, _old_rows, new_rows, _old_beam, new_beam in self._states:
            jf.blocking_rows = new_rows
            jf.beam_size = new_beam


class AutoDrawEngine:
    """
    Reads the auto_fixable issues in a CodeReport and draws the missing
    structural elements directly on the given CADCanvas.

    Returns the number of items drawn.
    """

    # Tag stored in item data slot 0 to mark auto-generated items
    AUTO_TAG = 'auto_generated'

    def run(self, canvas: 'CADCanvas',
            code_report: 'CodeReport',
            settings: 'EstimatorSettings') -> int:
        """
        Draw all auto-fixable issues.  All drawn items are pushed as a
        single undo batch.  Returns item count.
        """
        fixable = [i for i in code_report.issues
                   if i.auto_fixable or getattr(i, 'auto_fix', False)]
        if not fixable:
            return 0

        scene = canvas.scene()
        # Same order the code check uses: top-level joist bays, stacking order.
        from items import JoistFillItem, GroupItem
        joist_items = [
            i for i in scene.items()
            if isinstance(i, JoistFillItem)
            and not isinstance(i.parentItem(), GroupItem)
            and not getattr(i, '_estimate_ignore', False)
        ]

        drawn_items: list = []
        # id(joist) -> [joist, old rows, new rows, old beam, new beam]
        touched: dict = {}

        def _state(jf):
            row = touched.get(id(jf))
            if row is None:
                row = [jf,
                       int(getattr(jf, 'blocking_rows', 0) or 0),
                       int(getattr(jf, 'blocking_rows', 0) or 0),
                       str(getattr(jf, 'beam_size', '') or ''),
                       str(getattr(jf, 'beam_size', '') or '')]
                touched[id(jf)] = row
            return row

        def _should_draw(issue) -> bool:
            # ERROR rows, or any row flagged auto_fix / auto_fixable (WARN blocking).
            return (issue.severity == 'ERROR'
                    or bool(getattr(issue, 'auto_fixable', False))
                    or bool(getattr(issue, 'auto_fix', False)))

        for issue in fixable:
            if issue.element == 'Blocking' and _should_draw(issue):
                new = self._draw_blocking(scene, joist_items, issue, _state)
                drawn_items.extend(new)

            elif issue.element == 'Beam' and _should_draw(issue):
                new = self._draw_beam(scene, joist_items, issue, _state)
                drawn_items.extend(new)

        if not drawn_items:
            return 0

        for item in drawn_items:
            item.setData(0, self.AUTO_TAG)

        # One undo step removes the lines and puts the bay flags back.
        canvas._undo_stack.push(
            _AutoDrawCmd(scene, drawn_items, list(touched.values())))
        return len(drawn_items)

    # ── Blocking ──────────────────────────────────────────────────────────────

    def _draw_blocking(self, scene, joist_items: list,
                       issue: 'CodeIssue', state_for) -> list:
        """Blocking runs across the joists, not along them.

        Direction 'h' draws joists along X, so the blocking is a vertical
        line. Direction 'v' is the opposite. The row count uses the short
        side, the same span the code check uses.
        """
        from items import LineItem
        from code_tables import blocking_rows_required

        bay_idx = self._parse_bay(issue.location)
        if bay_idx < 0 or bay_idx >= len(joist_items):
            return []

        jf = joist_items[bay_idx]
        origin = jf.scenePos()
        x0, y0 = origin.x(), origin.y()
        w, h = float(jf.w), float(jf.h)
        direction = getattr(jf, 'direction', 'h')
        span_in = min(w, h)
        rows_need = blocking_rows_required(span_in)
        row = state_for(jf)
        rows_have = row[1]
        rows_add = max(0, rows_need - rows_have)
        if rows_add <= 0:
            return []

        added = []
        for r in range(1, rows_add + 1):
            t = r / (rows_add + 1)
            if direction == 'h':
                x = x0 + w * t
                line_item = LineItem(x, y0, x, y0 + h, color='#8B4513')
            else:
                y = y0 + h * t
                line_item = LineItem(x0, y, x0 + w, y, color='#8B4513')
            line_item.setToolTip('Blocking - auto-draw (IRC R502.7)')
            scene.addItem(line_item)
            added.append(line_item)

        row[2] = rows_have + rows_add
        jf.blocking_rows = row[2]
        return added

    # ── Beam ──────────────────────────────────────────────────────────────────

    def _draw_beam(self, scene, joist_items: list,
                   issue: 'CodeIssue', state_for) -> list:
        """One beam across the joists at mid-span, and the spec stored on the bay.

        Horizontal joists (direction 'h') get a vertical beam. Vertical joists
        get a horizontal beam. Storing the required spec is what lets the next
        code check pass, so a second auto-draw does not stack another line.
        """
        from items import LineItem
        from PySide6.QtGui import QPen, QColor

        bay_idx = self._parse_bay(issue.location)
        if bay_idx < 0 or bay_idx >= len(joist_items):
            return []

        jf = joist_items[bay_idx]
        origin = jf.scenePos()
        x0, y0 = origin.x(), origin.y()
        w, h = float(jf.w), float(jf.h)
        direction = getattr(jf, 'direction', 'h')

        if direction == 'h':
            x = x0 + w / 2.0
            beam_item = LineItem(x, y0, x, y0 + h, color='#4040A0')
        else:
            y = y0 + h / 2.0
            beam_item = LineItem(x0, y, x0 + w, y, color='#4040A0')

        pen = QPen(QColor('#4040A0'), 4)
        pen.setCosmetic(True)
        beam_item.setPen(pen)
        beam_item.setToolTip(
            f'Beam - auto-draw: {issue.required} required (IRC R507.5)')
        scene.addItem(beam_item)

        row = state_for(jf)
        row[4] = str(issue.required)
        jf.beam_size = row[4]
        return [beam_item]

    # ── Utility ───────────────────────────────────────────────────────────────

    @staticmethod
    def _parse_bay(location: str) -> int:
        """Extract 0-based index from 'bay N' strings."""
        try:
            return int(location.split()[-1]) - 1
        except (ValueError, IndexError):
            return -1
