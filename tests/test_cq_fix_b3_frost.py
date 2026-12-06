"""B3 10:29 (GC-check-B3 item 4): frost depth on ProjectSettings.

2024 IRC R403.1.4 (12 in minimum) and R403.1.4.1 (below frost depth)."""
from project_settings import FILE_KEYS, ProjectSettings


def test_frost_default_is_12_in_and_old_files_unchanged():
    assert ProjectSettings().frost_depth_in == 12.0
    ps, present, warns = ProjectSettings.from_estimator_block({'roof_pitch': 4})
    assert ps.frost_depth_in == 12.0 and 'frost_depth_in' not in present and not warns
    est = ProjectSettings().to_estimator_block({})
    assert 'frost_depth_in' not in est


def test_frost_round_trips_and_bad_values_fall_back():
    assert FILE_KEYS['frost_depth_in'] == 'frost_depth_in'
    est = ProjectSettings(frost_depth_in=24.0).to_estimator_block({})
    assert est['frost_depth_in'] == 24.0
    ps, present, warns = ProjectSettings.from_estimator_block(est)
    assert ps.frost_depth_in == 24.0 and 'frost_depth_in' in present
    for bad in (-1, 500, 'deep', True, None):
        ps, _, warns = ProjectSettings.from_estimator_block({'frost_depth_in': bad})
        assert ps.frost_depth_in == 12.0 and warns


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
    assert "settings.frost_depth_set = 'frost_depth_in' in set(" in src
    assert "getattr(self, '_est_ps_in_file', None)" in src
    _, present, _ = project_settings.ProjectSettings.from_estimator_block({'frost_depth_in': 12})
    assert 'frost_depth_in' in present
    _, present, _ = project_settings.ProjectSettings.from_estimator_block({})
    assert 'frost_depth_in' not in present
