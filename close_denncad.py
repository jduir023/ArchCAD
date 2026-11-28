# Close a running DennCad session (Wren walk helper).
# Matches the hyphenated main-window title: "DennCad  -  Untitled"
# (or "DennCad  -  <path>"). The 3D window title is still "DennCad 3D".
import ctypes
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
WM_CLOSE = 0x0010
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

# Two spaces, ASCII hyphen, as set by mainwindow.setWindowTitle.
MAIN_TITLE_PREFIX = "DennCad  -"


def title_of(h):
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(h, buf, 512)
    return buf.value


def is_main_title(t: str) -> bool:
    return t.startswith(MAIN_TITLE_PREFIX)


found = {}


def top(h, l):
    if user32.IsWindowVisible(h):
        t = title_of(h)
        if t == "DennCad 3D" or is_main_title(t) or t == "Properties":
            found[t] = h
    return True


user32.EnumWindows(WNDENUMPROC(top), 0)
print("before", {k: int(v) for k, v in found.items()})
# close 3D first
for name, h in list(found.items()):
    if name == "DennCad 3D":
        print("WM_CLOSE 3D", h, user32.PostMessageW(h, WM_CLOSE, 0, 0))
time.sleep(0.5)
found2 = {}


def top2(h, l):
    if user32.IsWindowVisible(h):
        t = title_of(h)
        if "DennCad" in t or t == "Properties":
            found2[t] = h
    return True


user32.EnumWindows(WNDENUMPROC(top2), 0)
print("after 3D close", {k: int(v) for k, v in found2.items()})
# close main DennCad
for name, h in list(found2.items()):
    if is_main_title(name):
        print("WM_CLOSE main", h, user32.PostMessageW(h, WM_CLOSE, 0, 0))
