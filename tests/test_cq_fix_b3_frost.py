"""B3 10:29 (GC-check-B3 item 4): frost depth on ProjectSettings.

2024 IRC R403.1.4 / R403.1.4.1. Owner 2026-12-06: 24 in floor
(DEFAULT_FROST_DEPTH_IN on cq-fix-b3; integ: import at merge)."""
from project_settings import FILE_KEYS, ProjectSettings


def project_settings_path():
    import project_settings
    return project_settings.__file__


def test_frost_default_is_24_in_and_old_files_unchanged():
    assert ProjectSettings().frost_depth_in == 24.0
    ps, present, warns = ProjectSettings.from_estimator_block({'roof_pitch': 4})
    assert ps.frost_depth_in == 24.0 and 'frost_depth_in' not in present and not warns
    est = ProjectSettings().to_estimator_block({})
    assert 'frost_depth_in' not in est


def test_frost_round_trips_and_bad_values_fall_back():
    assert FILE_KEYS['frost_depth_in'] == 'frost_depth_in'
    # 30 is not the default, so it is written; 24 (the floor/default) is not.
    est = ProjectSettings(frost_depth_in=30.0).to_estimator_block({})
    assert est['frost_depth_in'] == 30.0
    ps, present, warns = ProjectSettings.from_estimator_block(est)
    assert ps.frost_depth_in == 30.0 and 'frost_depth_in' in present
    assert 'frost_depth_in' not in ProjectSettings(frost_depth_in=24.0).to_estimator_block({})
    for bad in (-1, 0, 120.5, 500, 'deep', True, None, float('nan')):
        ps, _, warns = ProjectSettings.from_estimator_block({'frost_depth_in': bad})
        assert ps.frost_depth_in == 24.0 and warns


def test_mainwindow_keeps_and_passes_frost_depth():
    import os
    import project_settings
    path = os.path.join(os.path.dirname(project_settings.__file__), 'mainwindow.py')
    src = open(path, encoding='utf-8').read()
    assert "frost_depth_in=float(getattr(self, '_est_frost_depth_in'" in src
    assert 'self._est_frost_depth_in = float(ps.frost_depth_in)' in src
    assert 'settings.frost_depth_in = float(ps.frost_depth_in)' in src


def test_frost_depth_set_only_when_the_file_has_it():
    """B3 GC 12:54: estimator warns until a frost depth is set for the job."""
    import os
    import project_settings
    path = os.path.join(os.path.dirname(project_settings.__file__), 'mainwindow.py')
    src = open(path, encoding='utf-8').read()
    assert "settings.frost_depth_set = bool(getattr(self, '_est_frost_saved', False))" in src
    assert 'proj_frost_saved = frost_depth_saved(est)' in src
    _, present, _ = project_settings.ProjectSettings.from_estimator_block({'frost_depth_in': 12})
    assert 'frost_depth_in' in present
    _, present, _ = project_settings.ProjectSettings.from_estimator_block({})
    assert 'frost_depth_in' not in present


def test_saved_frost_counts_only_when_sane():
    """B3 GC 14:27: > 0 and <= 120 in, a number; else ignored (warning stays)."""
    from project_settings import frost_depth_saved
    for ok in (1, 12, 24.0, '30', 120):
        assert frost_depth_saved({'frost_depth_in': ok}), ok
    for bad in (0, -5, 121, 500, 'deep', '', None, True, False, float('nan')):
        assert not frost_depth_saved({'frost_depth_in': bad}), bad
    assert not frost_depth_saved({}) and not frost_depth_saved(None)


def test_frost_default_is_the_shared_constant_not_a_literal():
    """Merge rule (owner): one 24 in floor, imported from irc2024_tables."""
    import code_tables
    from irc2024_tables import DEFAULT_FROST_DEPTH_IN
    assert ProjectSettings().frost_depth_in == float(DEFAULT_FROST_DEPTH_IN)
    assert code_tables.footing_depth_required() == int(DEFAULT_FROST_DEPTH_IN)
    src = open(project_settings_path(), encoding='utf-8').read()
    assert 'frost_depth_in: float = 24.0' not in src
