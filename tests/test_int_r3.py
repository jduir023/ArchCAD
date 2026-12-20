"""int-r3: job header uses the real footprint; rafter provided is takeoff size."""
from tests._offscreen import app
from pathlib import Path

WREN = Path(r"E:\Moved-from-C\C\Users\Jduir\wren-walk\denncad-20261127\wren-test-house-20261127.acad")
if not WREN.is_file():
    WREN = Path(__file__).resolve().parents[1] / "test_data" / "wren-test-house-20261127.acad"


def test_int_r3_job_header_uses_real_footprint():
    qapp = app()
    from mainwindow import MainWindow
    from estimator import describe_footprint, MaterialReport
    from items import RoomItem

    assert WREN.is_file(), WREN
    w = MainWindow()
    qapp.processEvents()
    assert w._canvas.open_project(str(WREN))
    qapp.processEvents()
    w._est_bldg_type.setCurrentText("House - Two Story")
    qapp.processEvents()
    w._est_refresh_job_blurb()
    qapp.processEvents()
    text = w._est_job_text or w._est_job.text()
    assert "28x40 two-story house + 24x24 garage" in text, text
    assert "52x66" not in text, text

    # Same string from the helper on the plan rooms.
    rooms = [it.to_dict() for it in w._canvas.scene().items()
             if isinstance(it, RoomItem)]
    fp = describe_footprint(rooms, "two-story house")
    assert fp == "28x40 two-story house + 24x24 garage", fp

    w.close()
    qapp.processEvents()
    print("test_int_r3_job_header_uses_real_footprint: PASS")


def test_int_r3_rafter_provided_is_takeoff_size_not_box():
    """QB sizes each roof; the check uses the governing takeoff member, not the 52' box."""
    qapp = app()
    from tests.test_code_checks_irc import _room, _roof, _run
    from code_checks_irc import rafter_size_from_takeoff_lines, takeoff_rafter_size
    from estimator import MaterialEstimator, EstimatorSettings, MaterialReport

    # Helper: when both 2x8 and 2x6 are on the list, the governing size is 2x8.
    take = MaterialReport()
    take.add("Roof Framing", "2x6 rafter × 16'", 10, "pcs")
    take.add("Roof Framing", "2x8 rafter × 16'", 20, "pcs")
    assert rafter_size_from_takeoff_lines(take.lines) == "2x8"

    items = [_room(-180, -144, 336, 480, "Main"), _room(156, -144, 288, 288, "Garage"),
             _roof(-168, -132, 324, 456), _roof(168, -132, 264, 276)]
    settings = EstimatorSettings(include_roof=True, roof_framing="stick", rafter_spacing=24)
    assert takeoff_rafter_size(items, settings) == "2x8"

    report = _run(items, include_roof=True, roof_framing="stick", rafter_spacing=24)
    size = [i for i in report.issues if i.element == "Rafter"
            and i.check.startswith("Rafter size")]
    assert len(size) == 2, size
    assert all("takeoff" in i.provided for i in size), size
    assert not any("2x12+" in i.provided or i.required == "2x12+" for i in size), size
    assert not any(i.severity == "ERROR" for i in size), size
    # 13.5 ft run needs 2x8, which the takeoff ordered; 11 ft run is 2x6 required.
    assert size[0].required == "2x8" and "2x8" in size[0].provided
    assert size[1].required == "2x6"
    assert "2x6" in size[1].provided or "2x8" in size[1].provided
    print("test_int_r3_rafter_provided_is_takeoff_size_not_box: PASS")


if __name__ == "__main__":
    test_int_r3_job_header_uses_real_footprint()
    test_int_r3_rafter_provided_is_takeoff_size_not_box()
