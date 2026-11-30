"""int-r5: common rafter size from takeoff; floor-system tooltip says cantilever."""
from tests._offscreen import app
from estimator import MaterialReport, MaterialEstimator, EstimatorSettings, CodeChecker
from code_tables import KY_DEFAULTS
from code_checks_irc import rafter_size_from_takeoff_lines, takeoff_rafter_size
import test_takeoff_accuracy as T


def test_int_r5_floor_system_tooltip_says_cantilever():
    qapp = app()
    from mainwindow import MainWindow
    w = MainWindow()
    qapp.processEvents()
    tip = w._est_floor_system.toolTip()
    assert "cantilever" in tip.lower(), tip
    assert "cantilever beam" not in tip.lower(), tip
    assert "girder" not in tip.lower(), tip
    w.close()
    qapp.processEvents()


def test_int_r5_takeoff_helper_skips_hip_and_jack_uses_common():
    take = MaterialReport()
    take.add("Roof Framing", "2x8 hip rafter × 24'", 4, "pcs")
    take.add("Roof Framing", "2x6 jack rafter × 16'", 20, "pcs")
    take.add("Roof Framing", "2x6 rafter × 18'", 22, "pcs")
    take.add("Roof Framing", "2x8 ridge board × 12'", 1, "pcs")
    # Even if a hip line is larger, the common size wins.
    assert rafter_size_from_takeoff_lines(take.lines) == "2x6"
    # use_note must not pull a hip back in.
    hip = MaterialReport()
    hip.add("Roof Framing", "2x10 hip rafter × 22'", 4, "pcs")
    hip.lines[-1].use_note = "hip rafter"
    hip.add("Roof Framing", "2x6 common rafter × 16'", 10, "pcs")
    hip.lines[-1].use_note = "rafter"
    # "2x6 common rafter" does not match "NNxNN rafter"; commons are
    # usually "2x6 rafter". Accept either the helper's regex hit or a
    # bare common line — add a bare common too.
    hip.add("Roof Framing", "2x6 rafter × 16'", 10, "pcs")
    hip.lines[-1].use_note = "rafter"
    assert rafter_size_from_takeoff_lines(hip.lines) == "2x6"


def test_int_r5_stick_hip_roof_code_check_uses_common_size():
    """Wren house as a stick hip: hips are 2x8, commons are 2x6 at 16\" o.c."""
    items = [dict(i) for i in T.WREN_HOUSE]
    settings = EstimatorSettings(
        include_roof=True, roof_framing="stick", rafter_spacing=16)
    report = MaterialEstimator().run(items, settings)
    hips = [ln for ln in report.lines if "hip rafter" in ln.description.lower()]
    commons = [ln for ln in report.lines
               if "rafter" in ln.description.lower()
               and "hip" not in ln.description.lower()
               and "jack" not in ln.description.lower()
               and "collar" not in ln.description.lower()]
    assert hips, "expected stick hip members"
    assert any("2x8" in ln.description for ln in hips), hips
    assert commons and all("2x6" in ln.description for ln in commons), commons
    assert rafter_size_from_takeoff_lines(report.lines) == "2x6"
    assert takeoff_rafter_size(items, settings) == "2x6"

    chk = CodeChecker().run(items, settings, KY_DEFAULTS.copy())
    size = [i for i in chk.issues if i.element == "Rafter"
            and i.check.startswith("Rafter size")]
    assert size, "expected rafter size rows"
    assert all("2x6" in i.provided and "takeoff" in i.provided for i in size), size
    assert not any("2x8" in i.provided for i in size), size
    assert not any("larger than required" in i.provided for i in size), size
