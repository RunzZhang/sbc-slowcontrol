"""Start the real GUI without a display. Skipped if PySide2 is not installed."""

import copy
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide2.QtWidgets")

from slowcontrol import gui  # noqa: E402
from slowcontrol import instruments as inst  # noqa: E402


@pytest.fixture(scope="module")
def window():
    gui.App = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = gui.MainWindow()
    yield window
    window.clientthread.stop()
    window.clientthread.wait()


def test_alarm_window_only_uses_known_instruments(window):
    for matrix, table in (
        (window.BORTDAlarmMatrix, inst.TT_BO_DIC),
        (window.FPRTDAlarmMatrix, inst.TT_FP_DIC),
        (window.PTAlarmMatrix, inst.PT_DIC),
        (window.LEFTVariableMatrix, inst.LEFT_REAL_DIC),
        (window.ADVariableMatrix, inst.AD_DIC),
        (window.DinAlarmMatrix, inst.DIN_DIC),
        (window.LOOPPIDAlarmMatrix, inst.LOOPPID_OUT),
    ):
        assert {widget.Label.text() for widget in matrix} <= table.keys()


def test_display_shows_new_data(window):
    packet = copy.deepcopy(inst.DIC_PACK)
    packet["Active"]["INI_CHECK"] = True
    packet["data"]["PT"]["value"]["PT4306"] = 12.3
    window.updatedisplay(packet)
    assert "12.30" in window.PT4306.Field.text()
