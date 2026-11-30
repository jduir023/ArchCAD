"""Lot dressing plug-in module (QB, qb-rend-veg).

CP's denngl_passes.plugins only imports veg_*.py / atmos_*.py, so the props and decal
passes (props_lot.py, decal_lot.py) are exported from here.  Both run in slot 'veg'
after veg_plants (orders 20 / 30) on targets['main_fbo'].
"""
from .props_lot import PropsLotPass
from .decal_lot import DecalLotPass

PASSES = [PropsLotPass, DecalLotPass]
