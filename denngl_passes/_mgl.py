"""Lazy moderngl import, so `import denngl_passes` (PASS_ORDER, tiers) works in the
app/test Python even where moderngl is not installed (it only lives in .venv-rend
until requirements.txt gains it on the integration branch)."""


class _LazyModernGL:
    _mod = None

    def __getattr__(self, name):
        if _LazyModernGL._mod is None:
            import moderngl as _m
            _LazyModernGL._mod = _m
        return getattr(_LazyModernGL._mod, name)


moderngl = _LazyModernGL()
