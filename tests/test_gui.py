"""Start the real GUI without a display. Skipped if PySide2 is not installed."""

import copy
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide2.QtWidgets")

import SBC_env as env  # noqa: E402
import SBC_GUI  # noqa: E402


@pytest.fixture(scope="module")
def window():
    SBC_GUI.App = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = SBC_GUI.MainWindow()
    yield window
    window.clientthread.stop()
    window.clientthread.wait()


def test_alarm_window_only_uses_known_instruments(window):
    for matrix, table in (
        (window.BORTDAlarmMatrix, env.TT_BO_DIC),
        (window.FPRTDAlarmMatrix, env.TT_FP_DIC),
        (window.PTAlarmMatrix, env.PT_DIC),
        (window.LEFTVariableMatrix, env.LEFT_REAL_DIC),
        (window.ADVariableMatrix, env.AD_DIC),
        (window.DinAlarmMatrix, env.DIN_DIC),
        (window.LOOPPIDAlarmMatrix, env.LOOPPID_OUT),
    ):
        assert {widget.Label.text() for widget in matrix} <= table.keys()


def test_display_shows_new_data(window):
    packet = copy.deepcopy(env.DIC_PACK)
    packet["Active"]["INI_CHECK"] = True
    packet["data"]["PT"]["value"]["PT4306"] = 12.3
    window.updatedisplay(packet)
    assert "12.30" in window.PT4306.Field.text()
