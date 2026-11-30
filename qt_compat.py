"""PySide6 compatibility shims for DennCad (CQ-13 PySide6 port).

Only what PySide6 6.11 truly needs. Import this module before any
QGraphicsItem code runs (items.py, canvas.py and main.py do).

QGraphicsItem.parentItem() / parentWidget() on a top-level item: PySide6
6.11.0 and 6.11.3 return None and also drop the scene's ownership of the
item, so the C++ item is deleted as soon as the last Python reference goes
away (a wall/opening pass that only asked ``parentItem() is None`` emptied
the plan). PyQt6 never did this. The safe versions answer None for a
top-level item without calling into the binding, and defer to the real
method when the item has a parent (that path keeps ownership).
"""
from __future__ import annotations

from PySide6.QtWidgets import QGraphicsItem
import shiboken6

__all__ = ['install']

_installed = False


def _is_top_level(item) -> bool:
    top = item.topLevelItem()
    if top is None:
        return True
    if top is item:
        return True
    try:
        return shiboken6.getCppPointer(top)[0] == shiboken6.getCppPointer(item)[0]
    except (RuntimeError, TypeError):
        return False


def install() -> None:
    global _installed
    if _installed:
        return
    orig_parent_item = QGraphicsItem.parentItem
    orig_parent_widget = QGraphicsItem.parentWidget

    def parentItem(self):
        if _is_top_level(self):
            return None
        return orig_parent_item(self)

    def parentWidget(self):
        if _is_top_level(self):
            return None
        return orig_parent_widget(self)

    parentItem.__doc__ = orig_parent_item.__doc__
    parentWidget.__doc__ = orig_parent_widget.__doc__
    QGraphicsItem.parentItem = parentItem
    QGraphicsItem.parentWidget = parentWidget
    _installed = True


install()