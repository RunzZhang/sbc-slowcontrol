import pytest

from slowcontrol import instruments as inst
from slowcontrol.alarm_workers import SlackWorker
from slowcontrol.plc_worker import PLCWorker


@pytest.fixture
def worker(state, fake_hardware):
    worker = PLCWorker(state)
    data, active = worker.plc.packet["data"], worker.plc.packet["Active"]
    data["PT"]["low"]["PT1325"] = 10
    data["PT"]["high"]["PT1325"] = 20
    active["PT"]["PT1325"] = True
    return worker


@pytest.mark.parametrize("value, alarm", [(9, True), (10, True), (15, False), (20, True)])
def test_limits(worker, value, alarm):
    worker.plc.packet["data"]["PT"]["value"]["PT1325"] = value
    worker.check_alarms()
    assert worker.plc.packet["Alarm"]["PT"]["PT1325"] is alarm
    assert worker.plc.packet["MainAlarm"] is alarm


def test_inactive_instrument_never_alarms(worker):
    worker.plc.packet["Active"]["PT"]["PT1325"] = False
    worker.plc.packet["data"]["PT"]["value"]["PT1325"] = 1000
    worker.check_alarms()
    assert worker.plc.packet["MainAlarm"] is False


def test_message_is_sent_after_the_repeat_delay(worker, state):
    worker.plc.packet["data"]["PT"]["value"]["PT1325"] = 1000
    for _ in range(inst.PT_RATE["PT1325"]):
        worker.check_alarms()
    assert "PT1325" not in state.alarms
    worker.check_alarms()
    assert "CURRENT VALUE: 1000" in state.alarms["PT1325"]


def test_failed_cycle_drops_the_commands(worker, state):
    state.commands["bad"] = {"type": "valve"}  # no address or operation
    with pytest.raises(KeyError) as error:
        worker.cycle()
    worker.on_error(error.value)
    assert state.commands == {}
    assert "PLC updating Exception" in state.alarms


def test_slack_reports_an_alarm_that_already_cleared(state, monkeypatch):
    sent = []
    worker = SlackWorker(state)
    monkeypatch.setattr(worker, "_post", sent.append)
    state.raise_alarm("PT1325", "too high")
    worker.cycle()
    state.clear_alarm("PT1325")
    for _ in range(inst.MAINALARM_RATE):
        worker.cycle()
    assert sent == ["\ntoo high"]
