"""QB's DennGL vegetation / lot-dressing / atmosphere helpers (qb-rend-veg).

A package, not veg_*.py modules, so CP's plug-in loader (plugins.py globs
denngl_passes/veg_*.py and atmos_*.py) only sees the modules that export PASSES:
veg_plants.py, veg_lot.py, atmos_fog.py, atmos_bloom.py.  CPU only at import (no
moderngl, no Qt, no file writes)."""
